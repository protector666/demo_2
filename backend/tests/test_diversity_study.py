import copy
import hashlib
import io
import json
import threading
import time
import zipfile

import numpy as np
import pytest
from sqlalchemy import select

from app import ablation_study, diversity_study, evaluation, matched_study, recommendation, storage
from research.bpr import BPRMatrixFactorization
from research.run_bpr import DEFAULT_CONFIGS
from research.run_diversity import execute_diversity
from test_ablation_study import synthetic_records


def fixture_results(client):
    engine = client.app.state.engine
    plan, old_records = synthetic_records(client)
    parent = ablation_study.assemble_study(engine, plan, old_records, set())
    ablation_study.save_study(engine, parent)
    dataset = recommendation.snapshot_dataset(engine, storage.get_dataset(engine, 'shortvideo'))
    frame = storage.read_behaviors(engine, 'shortvideo')
    controls, results, payloads = {}, [], {}
    for seed in diversity_study.SEEDS:
        model = BPRMatrixFactorization(plan.train, plan.catalog, evaluation.relevant(plan.train),
            factors=16, regularization=.002, seed=seed)
        for _ in range(10):
            model.train_epoch()
        valid = evaluation.evaluate_rankings(plan, model, split='valid')
        test = evaluation.evaluate_rankings(plan, model, split='test')
        training = {'training_positive_pairs': len(model.pairs), 'selection': {
            'search_configs': list(DEFAULT_CONFIGS), 'epoch_checkpoints': [10,30], 'test_used_for_selection': False,
            'selected': {'factors':16, 'regularization':.002, 'epochs':10, 'seed':seed}}}
        result = recommendation.construct_result(plan, dataset, 'bpr', seed, time.perf_counter(), valid, test, training_config=training)
        archive = io.BytesIO()
        np.savez_compressed(archive, users=np.asarray(model.users), items=np.asarray(model.catalog), **model.state())
        result['_model_artifacts'] = {'model.npz': archive.getvalue()}
        controls[seed] = recommendation.persist_result(engine, result)
        package = ablation_study.evidence(engine, controls[seed])
        path = ablation_study.experiment_artifacts.artifact_directory(controls[seed]['id'])/'model.npz'
        reranked = execute_diversity(frame, dataset, package, path, seed,
            base_artifact_sha256=controls[seed]['config']['artifact']['sha256'])
        results.append(reranked)
        payloads.update({f'seed{seed}-{name}': data for name, data in reranked['_artifacts'].items()})
        payloads[f'seed{seed}-evaluation.json'] = json.dumps(reranked['_evaluation']).encode()
    return plan, dataset, frame, controls, results, payloads, parent


def test_diversity_manifest_bundle_types_and_cached_compute(client, monkeypatch):
    engine = client.app.state.engine
    plan, dataset, frame, controls, results, payloads, parent = fixture_results(client)
    assert {seed: row['id'] for seed, row in diversity_study.baselines_for(engine, plan).items()} == {seed: row['id'] for seed, row in controls.items()}
    manifest = diversity_study.assemble(plan, controls, results, diversity_study.fingerprint(controls))
    diversity_study.save(engine, manifest, payloads)
    response = client.get(f"/api/diversity-studies/{manifest['id']}")
    assert response.status_code == 200
    assert len(client.get('/api/diversity-studies').json()) == 1
    assert [row['id'] for row in client.get('/api/studies').json()] == [parent['id']]
    assert client.get('/api/matched-studies').json() == []
    assert client.get(f"/api/studies/{manifest['id']}").status_code == 409
    assert client.get(f"/api/matched-studies/{manifest['id']}").status_code == 409
    assert client.get(f"/api/diversity-studies/{parent['id']}").status_code == 409
    # The later diversity schema must not leak into matched parent discovery.
    assert matched_study.parent_for(engine, plan)[0]['id'] == parent['id']
    assert [run['seed'] for run in manifest['runs']] == [42,7,2026]
    assert all(run['paired']['seed'] == run['paired']['training_seed'] == run['seed'] and run['paired']['bootstrap_seed'] == 1729 for run in manifest['runs'])
    assert all(run['selected_lambda'] == 0 for run in manifest['runs'])  # all metadata is unknown in this fixture
    before = {row['id']: (ablation_study.experiment_artifacts.artifact_directory(row['id'])/'artifact.json').read_bytes() for row in controls.values()}
    monkeypatch.setattr('research.run_diversity.execute_diversity', lambda *a, **kw: pytest.fail('cached study must not recompute'))
    assert diversity_study.run_study(engine, frame, dataset)['id'] == manifest['id']
    assert all((ablation_study.experiment_artifacts.artifact_directory(key)/'artifact.json').read_bytes() == data for key,data in before.items())
    bundle = client.get(f"/api/diversity-studies/{manifest['id']}/bundle")
    with zipfile.ZipFile(io.BytesIO(bundle.content)) as archive:
        checksums = json.loads(archive.read('checksums.json'))
        assert len(checksums) == 16
        for name, sha in checksums.items():
            assert hashlib.sha256(archive.read(name)).hexdigest() == sha
    path = ablation_study.directory(manifest['id'])/'seed42-pool.npz'
    path.write_bytes(path.read_bytes()+b'x')
    assert client.get(f"/api/diversity-studies/{manifest['id']}").status_code == 409


@pytest.mark.parametrize('change', ['curve_flag','chosen_lambda','test_scope','test_summary','paired_seed','grid_missing'])
def test_diversity_refuses_inconsistent_selection_or_public_evidence(client, change):
    plan, _, _, controls, results, _, _ = fixture_results(client)
    altered = copy.deepcopy(results)
    row = altered[0]
    if change == 'curve_flag': row['validation_curve'][0]['feasible'] = False
    if change == 'chosen_lambda': row['selected_lambda'] = .5
    if change == 'test_scope': row['_evaluation']['test_grid'] = []
    if change == 'test_summary': row['reranked_test']['metrics'] = {**row['reranked_test']['metrics'], 'ndcg': .987}
    if change == 'paired_seed': row['paired']['seed'] = 42
    if change == 'grid_missing': row['validation_curve'].pop()
    with pytest.raises(ValueError):
        diversity_study.assemble(plan, controls, altered, diversity_study.fingerprint(controls))


def test_diversity_missing_baseline_fails_before_computation(client, monkeypatch):
    dataset = recommendation.snapshot_dataset(client.app.state.engine, storage.get_dataset(client.app.state.engine,'shortvideo'))
    frame = storage.read_behaviors(client.app.state.engine,'shortvideo')
    monkeypatch.setattr('research.run_diversity.execute_diversity', lambda *a,**kw: pytest.fail('must not compute without baselines'))
    with pytest.raises(ValueError, match='不会自动重训'):
        diversity_study.run_study(client.app.state.engine,frame,dataset)


def test_diversity_job_completed_alias_and_cancelled_before_publication(client, monkeypatch):
    monkeypatch.setattr(diversity_study, 'run_study', lambda *a, **kw: {'id':'c'*32})
    response = client.post('/api/diversity-study-jobs', json={})
    job_id = response.json()['id']
    client.app.state.experiment_jobs.futures[job_id].result(timeout=5)
    job = client.get(f'/api/diversity-study-jobs/{job_id}').json()
    assert job['status'] == 'completed' and job['study_id'] == 'c'*32 and job['experiment_id'] is None
    assert client.get(f'/api/study-jobs/{job_id}').status_code == 404
    assert client.get(f'/api/matched-study-jobs/{job_id}').status_code == 404
    entered, release = threading.Event(), threading.Event()
    def fake_study(*args, cancel_check=None, **kwargs):
        entered.set(); assert release.wait(3); cancel_check()
    monkeypatch.setattr(diversity_study, 'run_study', fake_study)
    assert client.post('/api/diversity-study-jobs',json={'top_k':5}).status_code == 422
    assert client.post('/api/diversity-study-jobs',json={'dataset_id':'vk_lsvd'}).status_code == 409
    job_id = client.post('/api/diversity-study-jobs',json={}).json()['id']
    try:
        assert entered.wait(3)
        client.post(f'/api/diversity-study-jobs/{job_id}/cancel')
        release.set();client.app.state.experiment_jobs.futures[job_id].result(timeout=5)
        job = client.get(f'/api/diversity-study-jobs/{job_id}').json()
        assert job['status'] == 'cancelled' and job['study_id'] is None and '原模型' in job['error']
    finally:
        release.set()
