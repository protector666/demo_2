import io
import hashlib
import json
import threading
import uuid
import zipfile

import pytest
from sqlalchemy import select

from app import experiment_artifacts, experiment_jobs, ingestion, pipeline, storage


def test_artifact_bundle_checks_content_and_rejects_tamper(tmp_path):
    experiment_id = uuid.uuid4().hex
    result = {'id': experiment_id, 'config': {'dataset_version': 'v'}, 'metrics': {'recall': .5},
              '_model_artifacts': {'model.npz': b'fixed test bytes'}}
    summary = experiment_artifacts.save_artifact(result, {'test': {'per_user': [{'user_id': 'u'}]}})
    package = experiment_artifacts.load_artifact(experiment_id, summary['sha256'])
    assert package['evaluation']['test']['per_user'][0]['user_id'] == 'u'
    assert '_model_artifacts' not in package['experiment']
    with zipfile.ZipFile(io.BytesIO(experiment_artifacts.bundle_bytes(experiment_id, summary['sha256']))) as archive:
        assert set(archive.namelist()) == {'artifact.json', 'model.npz', 'checksums.json'}
        assert archive.read('model.npz') == b'fixed test bytes'
    folder = experiment_artifacts.artifact_directory(experiment_id)
    (folder / 'model.npz').write_bytes(b'wrong test bytes')
    with pytest.raises(ValueError, match='指纹'):
        experiment_artifacts.load_artifact(experiment_id, summary['sha256'])
    with pytest.raises(ValueError):
        experiment_artifacts.artifact_directory('../escape')


def test_jobs_pin_snapshot_and_report_failure_without_fake_result(client, sample):
    entered, release = threading.Event(), threading.Event()
    observed = []

    def runner(engine, frame, dataset, config, cancel_check):
        entered.set()
        assert release.wait(3)
        cancel_check()
        observed.append((dataset['version'], len(frame)))
        raise ValueError('intentional training error')

    manager = experiment_jobs.ExperimentJobs(client.app.state.engine, runner=runner)
    try:
        original = storage.get_dataset(client.app.state.engine, 'shortvideo')
        job = manager.submit(original, 'popularity', 10, 42)
        assert entered.wait(3)
        changed = ingestion.import_frame(client.app.state.engine, sample.iloc[:20], 'shortvideo', 'changed')
        assert changed['version'] != original['version']
        release.set()
        manager.futures[job['id']].result(timeout=5)
        status = manager.get(job['id'])
        assert status['status'] == 'failed' and status['experiment_id'] is None
        assert status['error'] == 'intentional training error'
        assert observed == [(original['version'], 30)]
        assert status['dataset_version'] == original['version']
        assert 'dataset' not in status['config']
        with client.app.state.engine.connect() as conn:
            assert not conn.execute(select(storage.experiments.c.id)).all()
    finally:
        release.set()
        manager.close()


def test_job_budget_queued_and_running_cancellation(client):
    entered, release = threading.Event(), threading.Event()

    def runner(engine, frame, dataset, config, cancel_check):
        entered.set()
        assert release.wait(3)
        cancel_check()
        return {'id': uuid.uuid4().hex}

    manager = experiment_jobs.ExperimentJobs(client.app.state.engine, runner=runner)
    try:
        dataset = storage.get_dataset(client.app.state.engine, 'shortvideo')
        running = manager.submit(dataset, 'popularity', 10, 42)
        assert entered.wait(3)
        queued = manager.submit(dataset, 'popularity', 10, 7)
        third = manager.submit(dataset, 'popularity', 10, 8)
        with pytest.raises(ValueError, match='3个'):
            manager.submit(dataset, 'popularity', 10, 9)
        assert manager.cancel(queued['id'])['status'] == 'cancelled'
        manager.cancel(third['id'])
        assert manager.cancel(running['id'])['cancel_requested'] is True
        release.set()
        manager.futures[running['id']].result(timeout=5)
        assert manager.get(running['id'])['status'] == 'cancelled'
        assert manager.get(running['id'])['experiment_id'] is None
    finally:
        release.set()
        manager.close()


def test_api_artifact_compare_and_job_endpoints(client):
    first = client.post('/api/experiments', json={'algorithm': 'popularity', 'top_k': 1}).json()
    second = client.post('/api/experiments', json={'algorithm': 'itemknn', 'top_k': 1}).json()
    assert first['status'] == second['status'] == 'completed'
    evidence = client.get(f"/api/experiments/{first['id']}/artifact")
    assert evidence.status_code == 200
    assert hashlib.sha256(evidence.content).hexdigest() == first['config']['artifact']['sha256']
    assert evidence.json()['evaluation']['test']['per_user']
    assert client.get(f"/api/experiments/{first['id']}/bundle").content.startswith(b'PK')
    comparison = client.post('/api/experiments/compare', json={'experiment_ids': [first['id'], second['id']]})
    assert comparison.status_code == 200, comparison.text
    assert comparison.json()['paired_users'] == first['config']['evaluated_users']
    incompatible = client.post('/api/experiments', json={'algorithm': 'popularity', 'top_k': 2}).json()
    assert client.post('/api/experiments/compare', json={'experiment_ids': [first['id'], incompatible['id']]}).status_code == 422
    assert client.get('/api/experiment-jobs/nonexistent').status_code == 404
    assert client.post('/api/experiment-jobs', json={'dataset_id': 'vk_lsvd'}).status_code == 409
    path = experiment_artifacts.artifact_directory(first['id']) / 'artifact.json'
    path.write_bytes(path.read_bytes() + b' ')
    assert client.get(f"/api/experiments/{first['id']}/artifact").status_code == 409


def test_restart_marks_unfinished_jobs_failed_without_publishing_results(client):
    job_id = uuid.uuid4().hex
    with client.app.state.engine.begin() as conn:
        conn.execute(storage.experiment_jobs.insert().values(id=job_id, dataset_id='shortvideo',
            dataset_version='fixed-version', algorithm='bpr', status='running', config={}, logs=[],
            created_at=experiment_jobs.now(), cancel_requested=False))
    restarted = experiment_jobs.ExperimentJobs(client.app.state.engine)
    try:
        job = restarted.get(job_id)
        assert job['status'] == 'failed' and job['experiment_id'] is None
        assert job['finished_at'] and '重启' in job['error']
    finally:
        restarted.close()
