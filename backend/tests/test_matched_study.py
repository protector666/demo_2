import hashlib
import io
import json
import threading
import time
import uuid
import zipfile

import pytest

import numpy as np
from sqlalchemy import select

from app import ablation_study, experiment_artifacts, matched_study, recommendation, storage
from research.matched_labels import matched_training_labels
from research.run_bpr import DEFAULT_CONFIGS
from test_ablation_study import synthetic_records


def fixture_study(client):
    engine = client.app.state.engine
    plan, records = synthetic_records(client)
    parent = ablation_study.assemble_study(engine, plan, records, set())
    ablation_study.save_study(engine, parent)
    parent_sha = hashlib.sha256((ablation_study.directory(parent['id']) / 'study.json').read_bytes()).hexdigest()
    controls = {variant: {} for variant in matched_study.COMPARISONS}
    for variant in controls:
        for seed in matched_study.SEEDS:
            _, summary, _, selection = matched_training_labels(plan.train, f'matched_{variant}', seed)
            original = ablation_study.evidence(engine, records[variant][seed])
            training = {'matched': summary, 'training_positive_pairs': summary['selected_positive_pairs'],
                'selection': {'selected': {'factors': 16, 'regularization': .002, 'epochs': 10, 'seed': seed},
                    'search_configs': list(DEFAULT_CONFIGS), 'epoch_checkpoints': [10, 30], 'test_used_for_selection': False}}
            result = recommendation.construct_result(plan, {'id': 'shortvideo', 'version': parent['dataset_version']},
                'bpr', seed, time.perf_counter(), original['evaluation']['validation'], original['evaluation']['test'], training_config=training)
            result['config']['ablation_variant'] = result['config']['matched_variant'] = f'matched_{variant}'
            result['_model_artifacts'] = {'selection.npz': selection}
            controls[variant][seed] = recommendation.persist_result(engine, result)
    targets = {variant: records[variant] for variant in controls}
    return plan, parent, parent_sha, targets, controls


def replace_control(client, control, *, summary_change=None, selection_change=None):
    """Persist a separate test artifact, retaining the original immutable run."""
    package = ablation_study.evidence(client.app.state.engine, control)
    result = json.loads(json.dumps(package['experiment']))
    result['id'] = uuid.uuid4().hex
    result['config'].pop('artifact', None)
    result['_evaluation'] = package['evaluation']
    if summary_change:
        result['config']['training']['matched'].update(summary_change)
    folder = experiment_artifacts.artifact_directory(control['id'])
    result['_model_artifacts'] = {entry['name']: (folder / entry['name']).read_bytes()
                                  for entry in package['files']}
    if selection_change:
        with np.load(io.BytesIO(result['_model_artifacts']['selection.npz']), allow_pickle=False) as archive:
            fields = {key: archive[key].copy() for key in archive.files}
        selection_change(fields)
        changed = io.BytesIO()
        np.savez_compressed(changed, **fields)
        result['_model_artifacts']['selection.npz'] = changed.getvalue()
    return recommendation.persist_result(client.app.state.engine, result)


def test_matched_reuses_parent_preserves_targets_and_bundle(client):
    engine = client.app.state.engine
    plan, parent, sha, targets, controls = fixture_study(client)
    pinned, pinned_sha, target_records = matched_study.parent_for(engine, plan)
    assert pinned['id'] == parent['id'] and pinned_sha == sha
    before = {run['id']: (ablation_study.experiment_artifacts.artifact_directory(run['id']) / 'artifact.json').read_bytes()
        for arm in targets.values() for run in arm.values()}
    manifest = matched_study.assemble(engine, plan, parent, sha, target_records, controls)
    matched_study.save(engine, manifest)
    response = client.get(f"/api/matched-studies/{manifest['id']}")
    assert response.status_code == 200
    assert len(client.get('/api/matched-studies').json()) == 1
    assert [row['id'] for row in client.get('/api/studies').json()] == [parent['id']]
    assert client.get(f"/api/studies/{manifest['id']}").status_code == 409
    assert client.get(f"/api/matched-studies/{parent['id']}").status_code == 409
    for comparison in manifest['comparisons']:
        assert [run['seed'] for run in comparison['runs']] == [42, 7, 2026]
        for run in comparison['runs']:
            assert run['paired']['training_seed'] == run['seed'] == run['paired']['seed']
            assert run['paired']['bootstrap_seed'] == 1729
            assert run['support']['target_pairs'] == run['support']['control_pairs']
            assert run['paired']['metrics']['recall']['difference'] == 0
    bundle = client.get(f"/api/matched-studies/{manifest['id']}/bundle")
    with zipfile.ZipFile(io.BytesIO(bundle.content)) as archive:
        checksums = json.loads(archive.read('checksums.json'))
        assert len(checksums) == 20
        for name, digest in checksums.items():
            assert hashlib.sha256(archive.read(name)).hexdigest() == digest
    assert all((ablation_study.experiment_artifacts.artifact_directory(key) / 'artifact.json').read_bytes() == data for key, data in before.items())
    path = ablation_study.directory(manifest['id']) / 'study.json'
    path.write_bytes(response.content + b' ')
    assert client.get(f"/api/matched-studies/{manifest['id']}").status_code == 409


def test_matched_rejects_incompatible_sources_and_changed_support(client):
    plan, parent, sha, targets, controls = fixture_study(client)
    wrong = controls['duration'][42]
    package = ablation_study.evidence(client.app.state.engine, wrong)
    result = {**package['experiment'], 'id': 'f' * 32, '_evaluation': package['evaluation']}
    result['config'] = {**result['config'], 'training': {**result['config']['training'],
        'matched': {**result['config']['training']['matched'], 'train_pair_sha256': '0' * 64}}}
    result['config'].pop('artifact', None)
    controls['duration'][42] = recommendation.persist_result(client.app.state.engine, result)
    with pytest.raises(ValueError, match='匹配'):
        matched_study.assemble(client.app.state.engine, plan, parent, sha, targets, controls)


def test_matched_queue_alias_cancel_and_endpoint_separation(client, monkeypatch):
    entered, release = threading.Event(), threading.Event()
    def fake_study(engine, frame, dataset, top_k, cancel_check=None, progress=None):
        entered.set()
        assert release.wait(3)
        cancel_check()
        return {'id': 'b' * 32}
    monkeypatch.setattr(matched_study, 'run_study', fake_study)
    assert client.post('/api/matched-study-jobs', json={'top_k': 5}).status_code == 422
    assert client.post('/api/matched-study-jobs', json={'dataset_id': 'vk_lsvd'}).status_code == 409
    response = client.post('/api/matched-study-jobs', json={'top_k': 10})
    assert response.status_code == 202
    job_id = response.json()['id']
    try:
        assert entered.wait(3)
        assert client.get(f'/api/study-jobs/{job_id}').status_code == 404
        assert client.post(f'/api/matched-study-jobs/{job_id}/cancel').json()['cancel_requested'] is True
        release.set()
        client.app.state.experiment_jobs.futures[job_id].result(timeout=5)
        job = client.get(f'/api/matched-study-jobs/{job_id}').json()
        assert job['status'] == 'cancelled' and job['study_id'] is None and job['experiment_id'] is None
        assert '子实验保留' in job['error']
    finally:
        release.set()


def test_completed_matched_job_returns_study_alias_without_experiment_id(client, monkeypatch):
    study_id = 'c' * 32
    calls = []
    def completed_study(engine, frame, dataset, top_k, cancel_check=None, progress=None):
        calls.append((dataset['id'], dataset['version'], top_k))
        cancel_check()
        return {'id': study_id}
    monkeypatch.setattr(matched_study, 'run_study', completed_study)
    submitted = client.post('/api/matched-study-jobs', json={'top_k': 10})
    assert submitted.status_code == 202
    job_id = submitted.json()['id']
    client.app.state.experiment_jobs.futures[job_id].result(timeout=5)
    response = client.get(f'/api/matched-study-jobs/{job_id}')
    assert response.status_code == 200
    job = response.json()
    assert job['status'] == 'completed'
    assert job['study_id'] == study_id
    assert job['experiment_id'] is None
    assert calls == [('shortvideo', submitted.json()['dataset_version'], 10)]
    assert 'dataset' not in job['config']
    with client.app.state.engine.connect() as conn:
        stored = conn.execute(select(storage.experiment_jobs.c.experiment_id).where(
            storage.experiment_jobs.c.id == job_id)).scalar_one()
    assert stored == study_id
    assert client.get(f'/api/study-jobs/{job_id}').status_code == 404


def test_missing_parent_fails_before_any_model_compute(client, monkeypatch):
    from research import run_matched
    called = []
    def forbidden_compute(*args, **kwargs):
        called.append(True)
        raise AssertionError('missing parent must fail before training')
    monkeypatch.setattr(run_matched, 'execute_matched', forbidden_compute)
    engine = client.app.state.engine
    dataset = recommendation.snapshot_dataset(engine, storage.get_dataset(engine, 'shortvideo'))
    frame = storage.read_behaviors(engine, 'shortvideo')
    with pytest.raises(ValueError, match='需要先完成兼容'):
        matched_study.run_study(engine, frame, dataset)
    assert called == []
    with engine.connect() as conn:
        assert conn.execute(select(storage.experiments.c.id)).all() == []
        assert conn.execute(select(storage.studies.c.id)).all() == []


def test_rerun_reuses_all_compatible_controls_without_retraining(client, monkeypatch):
    from research import run_matched
    plan, parent, sha, targets, controls = fixture_study(client)
    engine = client.app.state.engine
    expected_ids = {record['id'] for runs in controls.values() for record in runs.values()}
    with engine.connect() as conn:
        before_ids = set(conn.execute(select(storage.experiments.c.id)).scalars())
    def forbidden_compute(*args, **kwargs):
        pytest.fail('all six compatible controls already exist; rerun must reuse them')
    monkeypatch.setattr(run_matched, 'execute_matched', forbidden_compute)
    dataset = recommendation.snapshot_dataset(engine, storage.get_dataset(engine, 'shortvideo'))
    progress = []
    manifest = matched_study.run_study(engine, storage.read_behaviors(engine, 'shortvideo'), dataset,
                                       progress=progress.append)
    assert manifest['parent_study'] == {'id': parent['id'], 'manifest_sha256': sha}
    actual_ids = {run['control_experiment_id'] for comparison in manifest['comparisons'] for run in comparison['runs']}
    assert actual_ids == expected_ids
    assert manifest['protocol_fingerprint'] == plan.fingerprint
    assert len([line for line in progress if '未重新训练' in line]) == 6
    with engine.connect() as conn:
        assert set(conn.execute(select(storage.experiments.c.id)).scalars()) == before_ids
    assert matched_study.load(engine, manifest['id'])['id'] == manifest['id']


@pytest.mark.parametrize('source_file', ['research/bpr.py', 'research/matched_labels.py'])
def test_changed_frozen_source_provenance_is_rejected(client, monkeypatch, source_file):
    plan, _, _, _, controls = fixture_study(client)
    control = controls['duration'][42]
    original_environment = experiment_artifacts.environment
    def incompatible_environment():
        evidence = original_environment()
        evidence['source_files'][source_file]['sha256'] = '0' * 64
        return evidence
    monkeypatch.setattr(experiment_artifacts, 'environment', incompatible_environment)
    incompatible = replace_control(client, control)
    with pytest.raises(ValueError, match='冻结训练或评估源码不兼容'):
        matched_study.checked_record(client.app.state.engine,
            {'experiment_id': incompatible['id'], 'artifact_sha256': incompatible['config']['artifact']['sha256']},
            plan, 'duration', 42, matched=True)


@pytest.mark.parametrize('field,value', [
    ('per_user_count_sha256', '0' * 64),
    ('mandatory_pair_sha256', '0' * 64),
    ('mandatory_positive_pairs', 999),
])
def test_changed_count_or_mandatory_summary_is_rejected(client, field, value):
    plan, parent, sha, targets, controls = fixture_study(client)
    controls['duration'][42] = replace_control(client, controls['duration'][42], summary_change={field: value})
    with pytest.raises(ValueError, match='匹配|反馈|计数|选择'):
        matched_study.assemble(client.app.state.engine, plan, parent, sha, targets, controls)


@pytest.mark.parametrize('field', ['selected_pair_counts', 'mandatory_pair_counts'])
def test_changed_selection_count_vector_is_rejected(client, field):
    plan, parent, sha, targets, controls = fixture_study(client)
    def change_vector(fields):
        fields[field][0] += 1
    controls['duration'][42] = replace_control(client, controls['duration'][42], selection_change=change_vector)
    with pytest.raises(ValueError, match='匹配|反馈|计数|选择'):
        matched_study.assemble(client.app.state.engine, plan, parent, sha, targets, controls)
