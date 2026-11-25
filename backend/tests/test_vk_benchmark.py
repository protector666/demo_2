"""Official week boundaries, train-only models, independent targets and evidence."""
import copy
import hashlib
import io
import json
import math
import threading
import zipfile

import pandas as pd
import pytest
from sqlalchemy import select, update

from app import event_schema, evaluation, experiment_jobs, pipeline, recommendation, storage
from app import vk_benchmark as benchmark, vk_evaluation as ev, vk_ingestion as ingestion, vk_rankers


@pytest.fixture
def vk_data():
    rows = []
    def add(user, item, week=0, watch=6):
        split = 'train' if week < 25 else 'validation' if week == 25 else 'test'
        row = {'dataset_id': 'vk_lsvd', 'user_id': user, 'video_id': item, 'category': '', 'watch_time': watch,
            'duration': 10., 'watch_ratio': watch/10, 'event_time': None, 'period': f'week_{week:02d}',
            'liked': False, 'commented': False, 'shared': False, 'title': '', 'tags': '',
            'known_fields': {'liked': True, 'commented': False, 'followed': False},
            'source_row_ids': [{'dataset': 'vk_lsvd', 'split': split, 'week': week,
                'file': f'{ingestion.PREFIX}/{split}/week_{week:02d}.parquet', 'row': len(rows), 'context': {}}]}
        rows.append(row)
    for user, items in [('u1', ['a', 'b']), ('u2', ['a', 'c']), ('u3', ['b', 'c']), ('u5', ['z'])]:
        for item in items: add(user, item, watch=0 if user == 'u5' else 6)
    for week in (25, 26):
        for user, item in [('u1', 'c'), ('u2', 'b'), ('u3', 'a'), ('u4', 'a'), ('u5', 'b'), ('u1', 'cold'), ('u1', 'a'), ('u1', 'c')]:
            add(user, item, week)
    dataset = {'id': 'vk_lsvd', 'version': 'v2-fixture', 'time_granularity': 'week', 'snapshot_sha256': 'a'*64,
        'capabilities': {'official_splits': True, 'precise_time': False, 'category': False, 'like': True},
        'quality': {'source_quality': {'status': 'official_files_verified', 'source_sha256': 'b'*64}}}
    return event_schema.defaults(pd.DataFrame(rows)), dataset


def test_official_splits_are_not_70_15_15_or_fake_times(vk_data):
    frame, dataset = vk_data
    plan = ev.prepare(frame, dataset)
    assert (len(plan.train), len(plan.valid), len(plan.test)) == (7, 8, 8)
    assert plan.train.event_time.isna().all() and plan.test.event_time.isna().all()
    assert plan.catalog == ('a', 'b', 'c', 'z')
    assert plan.users['test'] == ['u1', 'u2', 'u3']
    count = plan.protocol['counts']['test']
    assert {key: count[key] for key in ['positive_events', 'cold_user_events', 'new_user_events', 'insufficient_history_events', 'cold_item_events', 'seen_target_events', 'duplicate_target_events', 'target_events']} == dict(
        positive_events=8, cold_user_events=2, new_user_events=1, insufficient_history_events=1,
        cold_item_events=1, seen_target_events=1, duplicate_target_events=1, target_events=3)
    assert sum(count[key] for key in ['cold_user_events', 'cold_item_events', 'seen_target_events', 'duplicate_target_events', 'target_events']) == count['positive_events']
    assert 'target_times' not in ev.evaluate(plan, vk_rankers.Ranker(plan, 'popularity'), 'test')['per_user'][0]


@pytest.mark.parametrize('change', ['time', 'split', 'period', 'row', 'file', 'duplicate', 'namespace', 'schema', 'duration'])
def test_reject_invalid_source_coordinates_and_metadata(vk_data, change):
    frame, dataset = copy.deepcopy(vk_data)
    if change == 'time': frame.loc[0, 'event_time'] = 1
    elif change == 'period': frame.loc[0, 'period'] = 'week_25'
    elif change == 'schema': dataset['capabilities']['official_splits'] = False
    elif change == 'duration': frame.loc[0, 'duration'] = 0
    elif change == 'duplicate': frame.at[1, 'source_row_ids'] = frame.at[0, 'source_row_ids']
    else:
        frame.at[0, 'source_row_ids'][0][{'namespace': 'dataset'}.get(change, change)] = {
            'split': 'test', 'row': True, 'file': '../outside.parquet', 'namespace': 'shortvideo'}[change]
    with pytest.raises(ValueError): ev.prepare(frame, dataset)


def test_models_ignore_holdout_labels_and_source_row_order(vk_data):
    frame, dataset = vk_data
    plan = ev.prepare(frame, dataset)
    changed = frame.copy(deep=True)
    changed.loc[changed.period.eq('week_26'), 'watch_time'] = 255
    altered = ev.prepare(changed.sample(frac=1, random_state=9), dataset)
    for algorithm in ('popularity', 'itemknn'):
        first, second = vk_rankers.Ranker(plan, algorithm), vk_rankers.Ranker(altered, algorithm)
        assert first.popularity == second.popularity
        assert [first.rank(user) for user in plan.users['test']] == [second.rank(user) for user in plan.users['test']]
    changed.loc[changed.period.eq('week_25'), 'video_id'] = 'a'
    changed_plan = ev.prepare(changed, dataset)
    assert changed_plan.seen == plan.seen and changed_plan.positives == plan.positives


def test_binary_user_popularity_no_history_truncation(vk_data):
    frame, dataset = vk_data
    repeated = copy.deepcopy(frame.iloc[0].to_dict())
    repeated['source_row_ids'][0]['row'] = 999
    plan = ev.prepare(pd.concat([frame, pd.DataFrame([repeated])], ignore_index=True), dataset)
    model = vk_rankers.Ranker(plan, 'itemknn')
    assert model.popularity['a'] == 2  # repeat event does not add a new positive user
    assert model.nearest('a') == [('b', .5), ('c', .5)]
    assert vk_rankers.RECIPE['history_truncation'] is None
    assert model.rank('u1') == ['c', 'z']  # train-only negative item remains in catalog


def test_metric_denominators_and_invalid_rankings(vk_data):
    plan = ev.prepare(*vk_data)
    rows = [{'user_id': u, 'ranking': [*plan.targets['test'][u], 'z']} for u in plan.users['test']]
    scored = ev.score_rows(plan, 'test', rows)
    assert scored['metrics']['recall'] == scored['metrics']['ndcg'] == 1
    assert scored['metrics']['coverage'] == 1
    rows[0]['ranking'] = ['c']  # omitting available z is forbidden
    with pytest.raises(ValueError): ev.score_rows(plan, 'test', rows)
    rows[0]['ranking'] = ['c', 'a']
    with pytest.raises(ValueError): ev.score_rows(plan, 'test', rows)
    rows[0]['ranking'] = ['c', 'c']
    with pytest.raises(ValueError): ev.score_rows(plan, 'test', rows)


def test_multiple_targets_use_the_full_target_denominator(vk_data):
    frame, dataset = copy.deepcopy(vk_data)
    rows = frame.to_dict('records')
    for i in range(11):
        row = copy.deepcopy(rows[6])
        row.update(video_id=f'n{i}', watch_time=0)
        row['source_row_ids'][0]['row'] = 100+i
        rows.append(row)
    row = copy.deepcopy(rows[-12])
    row.update(user_id='u1', video_id='z', watch_time=6, period='week_26')
    row['source_row_ids'] = [{'dataset':'vk_lsvd','split':'test','week':26,
        'file':f'{ingestion.PREFIX}/test/week_26.parquet','row':999,'context':{}}]
    rows.append(row)
    plan = ev.prepare(pd.DataFrame(rows), dataset)
    chosen = [{'user_id':user,'ranking':[plan.targets['test'][user][0], *[f'n{i}' for i in range(9)]]} for user in plan.users['test']]
    value = ev.score_rows(plan, 'test', chosen)['per_user'][0]
    assert value['target_ids'] == ['c','z'] and value['target_count'] == 2
    assert value['recall'] == .5
    assert value['ndcg'] == pytest.approx(1/(1+1/math.log2(3)))


def publish(client, vk_data):
    frame, dataset = vk_data
    pipeline.publish_frame(client.app.state.engine, frame, 'vk_lsvd', 'official test fixture', dataset['quality'], dataset['capabilities'])
    return storage.get_dataset(client.app.state.engine, 'vk_lsvd')


def test_evidence_roundtrip_cache_tampering_and_bundle(client, vk_data, monkeypatch):
    dataset = publish(client, vk_data)
    engine = client.app.state.engine
    frame = storage.read_behaviors(engine, 'vk_lsvd')
    result = benchmark.run_study(engine, frame, dataset)
    assert result['selection']['neighbors'] == 20  # all exact ties choose lower N
    assert benchmark.load(engine, result['id']) == result
    listed = client.get('/api/vk-benchmarks').json()[0]
    assert listed['manifest_sha256'] == hashlib.sha256((benchmark.directory(result['id']) / 'study.json').read_bytes()).hexdigest()
    with zipfile.ZipFile(benchmark.bundle(engine, result['id'])) as archive:
        sums = json.loads(archive.read('checksums.json'))
        assert set(archive.namelist()) == set(sums) | {'checksums.json'}
        assert all(hashlib.sha256(archive.read(name)).hexdigest() == value for name, value in sums.items())
    monkeypatch.setattr(vk_rankers, 'Ranker', lambda *args, **kwargs: pytest.fail('cached study must not fit again'))
    assert benchmark.run_study(engine, frame, dataset)['id'] == result['id']
    assert client.get(f"/api/vk-benchmarks/{result['id']}/report").status_code == 200
    assert client.get(f"/api/vk-benchmarks/{result['id']}/bundle").status_code == 200
    assert client.get('/api/studies?dataset_id=vk_lsvd').json() == []
    with engine.begin() as conn:
        public = copy.deepcopy(result)
        public['selection']['neighbors'] = 100
        conn.execute(update(storage.studies).where(storage.studies.c.id == result['id']).values(summary=benchmark.summary(public)))
    assert client.get(f"/api/vk-benchmarks/{result['id']}").status_code == 409


def test_validation_grid_and_test_targets_cannot_be_rewritten(client, vk_data):
    dataset = publish(client, vk_data)
    engine = client.app.state.engine
    result = benchmark.run_study(engine, storage.read_behaviors(engine, 'vk_lsvd'), dataset)
    evidence = json.loads((benchmark.directory(result['id']) / 'evaluation.json').read_bytes())
    plan = ev.prepare(storage.read_behaviors(engine, 'vk_lsvd'), recommendation.snapshot_dataset(engine, dataset))
    wrong = copy.deepcopy(evidence);wrong['selection']['neighbors'] = 50
    with pytest.raises(ValueError, match='验证'): benchmark.validate_evidence(plan, wrong)
    wrong = copy.deepcopy(evidence);wrong['evaluations']['itemknn-test']['per_user'][0]['target_sources'] = {}
    with pytest.raises(ValueError, match='指标'): benchmark.validate_evidence(plan, wrong)
    wrong = copy.deepcopy(evidence);wrong['evaluations'].pop('itemknn-100-valid')
    with pytest.raises(ValueError, match='完整'): benchmark.validate_evidence(plan, wrong)


def test_cancelled_study_does_not_publish(client, vk_data):
    dataset = publish(client, vk_data)
    def cancel(): raise InterruptedError('cancel before fitting')
    with pytest.raises(InterruptedError):
        benchmark.run_study(client.app.state.engine, storage.read_behaviors(client.app.state.engine, 'vk_lsvd'), dataset, cancel_check=cancel)
    assert client.get('/api/vk-benchmarks').json() == []


def test_protocol_and_typed_queue_keep_old_gates(client, vk_data):
    assert client.get('/api/vk-evaluation-protocol').status_code == 409
    publish(client, vk_data)
    preview = client.get('/api/vk-evaluation-protocol').json()
    assert preview['runnable'] and preview['protocol']['schema'] == ev.SCHEMA
    assert client.post('/api/vk-benchmark-jobs', json={'dataset_id': 'shortvideo'}).status_code == 422
    assert client.post('/api/vk-benchmark-jobs', json={'top_k': 20}).status_code == 422
    assert client.post('/api/experiments', json={'dataset_id': 'vk_lsvd'}).status_code == 422
    assert client.get('/api/recommendations?dataset_id=vk_lsvd&user_id=u1').status_code == 422
    job = client.post('/api/vk-benchmark-jobs', json={}).json()
    client.app.state.experiment_jobs.futures[job['id']].result(timeout=10)
    status = client.get(f"/api/vk-benchmark-jobs/{job['id']}").json()
    assert status['status'] == 'completed' and status['study_id']
    assert status['experiment_id'] is None
    assert client.get(f"/api/study-jobs/{job['id']}").status_code == 404
