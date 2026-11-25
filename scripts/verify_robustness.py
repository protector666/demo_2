"""Independent, read-only subgroup audit: stdlib and NumPy; no app imports."""
import argparse
import csv
import hashlib
import html
import io
import json
import math
import re
import sqlite3
import statistics
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SEEDS = [42, 7, 2026]
BOOTSTRAP_SEED = 1729
METRICS = ('recall', 'ndcg')
SOURCE_BYTES = Path(__file__).read_bytes()


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def close(left, right):
    assert math.isclose(left, right, rel_tol=1e-12, abs_tol=1e-15), (left, right)


def same(left, right):
    if isinstance(right, dict):
        assert set(left) == set(right), (set(left), set(right))
        for key, value in right.items():
            same(left[key], value)
    elif isinstance(right, (list, tuple)):
        assert len(left) == len(right), (len(left), len(right))
        for a, b in zip(left, right):
            same(a, b)
    elif right is None or isinstance(right, (str, bool, int)):
        assert left == right, (left, right)
    else:
        close(left, right)


def interval(values, samples=2000):
    values = np.asarray(values, dtype=float)
    if not len(values):
        return None
    index = np.random.default_rng(BOOTSTRAP_SEED).integers(len(values), size=(samples, len(values)))
    return np.quantile(values[index].mean(axis=1), [.025, .975]).tolist()


def positive(row):
    return (float(row['watch_time']) > 3 or (json.loads(row['known_fields']).get('liked') is True
        and row['liked'].strip().lower() in {'true', '1', '1.0', 'yes'}))


def reconstruct(dataset_id, version, snapshot_sha):
    assert dataset_id in ('shortvideo', 'vk_lsvd') and re.fullmatch(r'[A-Za-z0-9_-]{1,80}', version)
    source = ROOT/'backend/data/versions'/dataset_id/version/'data.csv'
    assert hashlib.sha256(source.read_bytes()).hexdigest() == snapshot_sha
    with source.open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(stream))
    rows.sort(key=lambda row: (float(row['event_time']), row['user_id'], row['video_id']))
    times = sorted({float(row['event_time']) for row in rows})
    first = min(max(1, int(len(times)*.7)), len(times)-2)
    second = min(max(first+1, int(len(times)*.85)), len(times)-1)
    valid_start, test_start = times[first], times[second]
    train = [row for row in rows if float(row['event_time']) < valid_start]
    seen, positives = [defaultdict(set) for _ in range(2)]
    # Duration medians include all valid train events, not holdout observations.
    duration_values = defaultdict(list)
    activity = Counter()
    for row in train:
        user, item = row['user_id'], row['video_id']
        seen[user].add(item)
        activity[user] += 1
        if positive(row):
            positives[user].add(item)
        try:
            value = float(row['duration'])
        except (ValueError, TypeError):
            continue
        if math.isfinite(value) and value > 0:
            duration_values[item].append(value)
    catalog = tuple(sorted({row['video_id'] for row in train}))
    item_duration = {item: float(np.median(duration_values[item])) if duration_values[item] else None for item in catalog}
    targets = defaultdict(dict)
    for row in rows:
        user, item, time = row['user_id'], row['video_id'], float(row['event_time'])
        if (time >= test_start and positive(row) and len(positives[user]) >= 2
            and item in item_duration and item not in seen[user]):
            targets[user].setdefault(item, time)
    activity_quantiles = np.quantile([activity[user] for user in sorted(activity)],
        [0, .25, .5, .75, 1], method='linear').tolist()
    known = [value for value in item_duration.values() if value is not None]
    duration_quantiles = np.quantile(known, [0, .25, .5, .75, 1], method='linear').tolist() if known else None
    return {'rows': rows, 'train': train, 'catalog': catalog, 'seen': seen,
        'activity': activity, 'activity_quantiles': activity_quantiles,
        'item_duration': item_duration, 'duration_quantiles': duration_quantiles,
        'targets': {user: dict(sorted(values.items())) for user, values in sorted(targets.items())},
        'valid_start': valid_start, 'test_start': test_start}


def bucket(value, quantiles):
    return int(np.searchsorted(quantiles[1:-1], value, side='left'))+1


def memberships(gold):
    output = {key: {} for key in [*[f'activity_q{i}' for i in range(1,5)],
        'target_1', 'target_2_5', 'target_6_plus', *[f'duration_q{i}' for i in range(1,5)], 'duration_unknown']}
    for user, targets in gold['targets'].items():
        activity_group = f"activity_q{bucket(gold['activity'][user], gold['activity_quantiles'])}"
        count_group = 'target_1' if len(targets) == 1 else 'target_2_5' if len(targets) <= 5 else 'target_6_plus'
        output[activity_group][user] = targets
        output[count_group][user] = targets
        for item, time in targets.items():
            duration = gold['item_duration'][item]
            group = 'duration_unknown' if duration is None else f"duration_q{bucket(duration, gold['duration_quantiles'])}"
            output[group].setdefault(user, {})[item] = time
    return {group: {user: dict(sorted(targets.items())) for user, targets in sorted(users.items())}
        for group, users in output.items()}


def user_metrics(ranking, targets, top_k=10):
    targets = set(targets)
    hits = sum(item in targets for item in ranking)
    gain = math.fsum(1/math.log2(index+2) for index, item in enumerate(ranking) if item in targets)
    ideal = math.fsum(1/math.log2(index+2) for index in range(min(top_k, len(targets))))
    return {'hit_count': hits, 'recall': hits/len(targets), 'ndcg': gain/ideal}


def group_gold(members, baseline, reranked):
    rows = []
    for user, targets in members.items():
        left, right = baseline[user]['ranking'], reranked[user]['ranking']
        rows.append({'user_id':user, 'target_ids': sorted(targets), 'target_times':targets,
            'target_count':len(targets), 'baseline_ranking':left, 'reranked_ranking':right,
            'baseline':user_metrics(left, targets), 'reranked':user_metrics(right, targets)})
    accuracy = {}
    for role in ('baseline', 'reranked'):
        accuracy[role] = {metric: statistics.fmean(row[role][metric] for row in rows) if rows else None for metric in METRICS}
    paired = {}
    for metric in METRICS:
        values = [row['reranked'][metric]-row['baseline'][metric] for row in rows]
        ci = interval(values)
        paired[metric] = {'difference':statistics.fmean(values) if rows else None,
            'ci_lower':ci[0] if ci is not None else None, 'ci_upper':ci[1] if ci is not None else None,
            'interval_excludes_zero':ci[0] > 0 or ci[1] < 0 if ci is not None else None}
    return {'rows':rows, 'baseline':accuracy['baseline'], 'reranked':accuracy['reranked'],
        'paired':paired, 'n_users':len(rows), 'n_targets':sum(row['target_count'] for row in rows),
        'baseline_hits':sum(row['baseline']['hit_count'] for row in rows),
        'reranked_hits':sum(row['reranked']['hit_count'] for row in rows), 'target_user_sha256':digest(members)}


def checked_json(folder, name, sha=None, expected_bytes=None):
    assert re.fullmatch(r'[A-Za-z0-9_-]+\.json', name)
    data = (folder/name).read_bytes()
    if sha is not None:
        assert hashlib.sha256(data).hexdigest() == sha
    if expected_bytes is not None:
        assert len(data) == expected_bytes
    return json.loads(data), data


def source_hashes(manifest, differences):
    assembly = manifest['assembly_provenance']
    assert hashlib.sha256(assembly['source_text'].encode()).hexdigest() == assembly['source_sha256']
    archived = manifest.get('environment', {}).get('source_files', {})
    if assembly['source_file'] in archived:
        assert archived[assembly['source_file']]['sha256']==assembly['source_sha256']
    saved = {assembly['source_file']: {'text':assembly['source_text'], 'sha256':assembly['source_sha256']},
        **manifest.get('environment', {}).get('source_files', {})}
    for name, source in saved.items():
        assert not Path(name).is_absolute() and '..' not in Path(name).parts
        assert hashlib.sha256(source['text'].encode()).hexdigest() == source['sha256']
        current = ROOT/name
        if not current.is_file() or hashlib.sha256(current.read_bytes()).hexdigest() != source['sha256']:
            differences.add(name)


def verify_group(group, evidence, members, source_rows, fingerprint, top_k=10):
    assert evidence['id'] == group['id']
    assert group['n_users'] == len(members)
    assert group['n_targets'] == sum(map(len, members.values()))
    assert group['target_user_sha256'] == digest(members)
    assert group['low_support'] is (len(members) < 30)
    assert group['support_status'] == ('empty' if not members else 'small' if len(members) < 30 else 'adequate')
    assert [run['seed'] for run in group['runs']] == [run['seed'] for run in evidence['runs']] == SEEDS
    expected_runs = []
    for run, saved in zip(group['runs'], evidence['runs']):
        seed = run['seed']
        expected = group_gold(members, source_rows[seed]['baseline'], source_rows[seed]['reranked'])
        same(saved['per_user'], expected['rows'])
        assert run['protocol_fingerprint'] == fingerprint
        same(run['baseline'], expected['baseline'])
        same(run['reranked'], expected['reranked'])
        assert run['hit_counts'] == {'baseline':expected['baseline_hits'], 'reranked':expected['reranked_hits']}
        assert run['diagnostics']['no_observed_hits'] is (expected['baseline_hits']+expected['reranked_hits'] == 0 if members else None)
        for metric in METRICS:
            values = [row['reranked'][metric]-row['baseline'][metric] for row in expected['rows']]
            assert run['diagnostics']['constant_difference'][metric] is (all(value == values[0] for value in values) if members else None)
        paired = run['paired']
        assert paired['protocol_fingerprint'] == fingerprint and paired['split'] == 'test' and paired['top_k'] == top_k
        assert paired['training_seed'] == seed and paired['bootstrap_seed'] == BOOTSTRAP_SEED
        assert paired['bootstrap_samples'] == 2000 and paired['confidence_level'] == .95
        assert paired['paired_users'] == len(members) and paired['direction'] == 'reranked minus baseline'
        assert paired['status'] == ('evaluated' if members else 'empty')
        same(paired['metrics'], expected['paired'])
        expected_runs.append(expected)
    aggregate = {}
    for role in ('baseline', 'reranked', 'difference'):
        aggregate[role] = {}
        for metric in METRICS:
            values = [row['paired'][metric]['difference'] if role == 'difference' else row[role][metric] for row in expected_runs]
            aggregate[role][metric] = {'mean':statistics.fmean(values) if members else None,
                'std':statistics.stdev(values) if members else None}
    same(group['aggregate'], aggregate)
    return {'id':group['id'], 'users':len(members), 'targets':group['n_targets'],
        'intervals_checked':len(SEEDS)*len(METRICS) if members else 0,
        'zero_hit_seed_runs':sum(row['baseline_hits']+row['reranked_hits'] == 0 for row in expected_runs) if members else 0}


def verify_grouping(path, summary, gold):
    with np.load(path, allow_pickle=False) as archive:
        data = {name:archive[name] for name in archive.files}
    users, items = sorted(gold['activity']), list(gold['catalog'])
    assert list(map(str, data['users'])) == users and list(map(str, data['items'])) == items
    assert list(map(int, data['activity_counts'])) == [gold['activity'][user] for user in users]
    assert str(data['fit_partition']) == summary['fit_partition'] == 'train'
    assert int(data['fit_rows']) == summary['fit_rows'] == len(gold['train'])
    assert summary['heldout_metadata_used'] is False
    expected_duration = np.asarray([np.nan if gold['item_duration'][item] is None else gold['item_duration'][item] for item in items])
    assert np.array_equal(np.isnan(data['item_durations']), np.isnan(expected_duration))
    assert np.allclose(data['item_durations'], expected_duration, rtol=0, atol=1e-12, equal_nan=True)
    assert np.allclose(data['activity_quantiles'], gold['activity_quantiles'], rtol=0, atol=1e-15)
    expected_quantiles = gold['duration_quantiles'] or []
    assert np.allclose(data['duration_quantiles'], expected_quantiles, rtol=0, atol=1e-12)
    # Check the exact saved float values' digest and separately compare their
    # source medians. Stdlib and pandas decimal parsers can differ by a few ULPs.
    activity_rows = [[user, int(data['activity_counts'][index])] for index,user in enumerate(users)]
    duration_rows = [[item, None if np.isnan(data['item_durations'][index]) else float(data['item_durations'][index])]
        for index,item in enumerate(items)]
    hashes = {'activity_sha256':digest(activity_rows), 'duration_sha256':digest(duration_rows),
        'metadata_sha256':digest({'activity_rows':activity_rows, 'duration_rows':duration_rows,
            'activity_quantiles':data['activity_quantiles'].tolist(), 'duration_quantiles':data['duration_quantiles'].tolist()})}
    for key,value in hashes.items():
        assert str(data[key]) == summary[key] == value
    assert summary['activity']['fit_users'] == len(users)
    assert summary['duration']['catalog_items'] == len(items)
    assert summary['duration']['known_items'] == int(np.isfinite(expected_duration).sum())
    assert summary['duration']['unknown_items'] == int(np.isnan(expected_duration).sum())
    for key,expected in [('activity',gold['activity_quantiles']), ('duration',expected_quantiles)]:
        assert summary[key]['fit_partition'] == 'train'
        assert summary[key]['quantile_method'] == 'linear' and summary[key]['boundary_side'] == 'left'
        assert summary[key]['quantile_positions'] == [0,.25,.5,.75,1]
        assert np.allclose(summary[key]['quantiles'],expected,rtol=0,atol=1e-12)
        assert np.allclose(summary[key]['edges'],expected[1:4],rtol=0,atol=1e-12)
    delta = np.abs(data['item_durations']-expected_duration)
    return {'metadata_sha256':hashes['metadata_sha256'], 'train_users':len(users), 'catalog_items':len(items),
        'max_source_median_float_difference':float(np.nanmax(delta)) if np.isfinite(delta).any() else 0.,
        'file_hash_policy':'exact; float tolerance applies only to independent decimal-parser median comparisons'}


def verify_parent(manifest, database_rows, experiment_records, source_rows_expected, differences):
    pointer = manifest['source_study']
    parent_id = pointer['id']
    assert re.fullmatch('[a-f0-9]{32}',parent_id)
    parent_folder = ROOT/'backend/data/studies'/parent_id
    parent,payload = checked_json(parent_folder,'study.json',pointer['manifest_sha256'])
    assert database_rows[parent_id]['sha256'] == pointer['manifest_sha256']
    assert parent['schema'] == 'diversity-reranking-v1' and parent['status'] == 'completed'
    assert parent['id'] == parent_id and parent['recipe_fingerprint'] == pointer['recipe_fingerprint']
    for key in ('dataset_id','dataset_version','snapshot_sha256','protocol_fingerprint','top_k','seeds'):
        assert parent[key] == manifest[key]
    source_hashes(parent,differences)
    recipe_sources = ('research/diversity.py','research/run_diversity.py','research/bpr.py',
        'backend/app/evaluation.py','backend/app/diversity_study.py')
    assert parent['recipe_fingerprint']==digest({'recipe':parent['recipe'],
        'sources':{name:parent['environment']['source_files'][name]['sha256'] for name in recipe_sources},
        'baselines':{str(run['seed']):run['base_artifact_sha256'] for run in parent['runs']}})
    expected_files = {}
    for entry in parent['files']:
        assert re.fullmatch(r'[A-Za-z0-9_-]+\.(?:npz|json)',entry['name'])
        payload = (parent_folder/entry['name']).read_bytes()
        assert len(payload) == entry['bytes'] and hashlib.sha256(payload).hexdigest() == entry['sha256']
        expected_files[entry['name']] = entry
    assert [run['seed'] for run in parent['runs']] == SEEDS
    source_rows = {}
    catalog_set = set(source_rows_expected['catalog'])
    for run in parent['runs']:
        seed = run['seed']
        baseline_id = run['base_experiment_id']
        assert re.fullmatch('[a-f0-9]{32}',baseline_id)
        baseline_folder = ROOT/'backend/data/experiments'/baseline_id
        package,_ = checked_json(baseline_folder,'artifact.json',run['base_artifact_sha256'])
        config = experiment_records[baseline_id]
        assert config['artifact']['sha256']==run['base_artifact_sha256']
        assert package['experiment']['config']=={key:value for key,value in config.items() if key!='artifact'}
        assert package['experiment']['id']==baseline_id and package['experiment']['algorithm']=='bpr'
        assert config['seed']==seed and not config.get('ablation_variant')
        assert config['protocol_fingerprint']==manifest['protocol_fingerprint'] and config['snapshot_sha256']==manifest['snapshot_sha256']
        for entry in package['files']:
            assert re.fullmatch(r'[A-Za-z0-9_-]+\.npz',entry['name'])
            model = (baseline_folder/entry['name']).read_bytes()
            assert len(model)==entry['bytes'] and hashlib.sha256(model).hexdigest()==entry['sha256']
        for name,source in package['environment']['source_files'].items():
            assert hashlib.sha256(source['text'].encode()).hexdigest()==source['sha256']
            assert not Path(name).is_absolute() and '..' not in Path(name).parts
            if not (ROOT/name).is_file() or hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=source['sha256']:
                differences.add(name)
        evaluation,_ = checked_json(parent_folder,f'seed{seed}-evaluation.json',
            expected_files[f'seed{seed}-evaluation.json']['sha256'])
        source_rows[seed] = {}
        for role in ('baseline','reranked'):
            saved = evaluation[f'{role}_test']
            assert saved['protocol_fingerprint'] == manifest['protocol_fingerprint'] and saved['split'] == 'test'
            assert saved['top_k'] == manifest['top_k'] == 10
            assert [row['user_id'] for row in saved['per_user']] == sorted(source_rows_expected['targets'])
            source_rows[seed][role] = {row['user_id']:row for row in saved['per_user']}
            covered = set()
            for user,row in source_rows[seed][role].items():
                assert row['target_times'] == source_rows_expected['targets'][user]
                assert row['target_ids'] == sorted(source_rows_expected['targets'][user])
                assert row['target_count'] == len(row['target_ids'])
                ranking = row['ranking']
                assert len(set(ranking)) == len(ranking) == min(10,len(source_rows_expected['catalog'])-len(source_rows_expected['seen'][user]))
                assert set(ranking) <= catalog_set and not set(ranking)&source_rows_expected['seen'][user]
                same({name:row[name] for name in ('hit_count','recall','ndcg')},user_metrics(ranking,row['target_ids']))
                covered.update(ranking)
            for metric in METRICS:
                values = [row[metric] for row in saved['per_user']]
                close(saved['metrics'][metric],statistics.fmean(values))
                same(saved['metrics']['ci95'][metric],interval(values,1000))
            close(saved['metrics']['coverage'],len(covered)/len(source_rows_expected['catalog']))
            same(saved['metrics'],run[f'{role}_test']['metrics'])
    return parent,source_rows,expected_files


def verify_dimensions(manifest, evidence, gold, source_rows):
    members = memberships(gold)
    assert [row['id'] for row in manifest['dimensions']] == [row['id'] for row in evidence['dimensions']] == ['activity','target_count','duration']
    expected_ids = {'activity':[f'activity_q{i}' for i in range(1,5)],
        'target_count':['target_1','target_2_5','target_6_plus'],
        'duration':[*[f'duration_q{i}' for i in range(1,5)],'duration_unknown']}
    checked = []
    for dimension,saved_dimension in zip(manifest['dimensions'],evidence['dimensions']):
        name = dimension['id']
        assert dimension['unit'] == ('target_subset' if name=='duration' else 'user_cohort')
        assert dimension['user_overlap'] is (name=='duration')
        assert dimension['target_pairs_partition'] is True and dimension['diagnostic'] is True
        assert dimension['fit_partition'] == ('test_targets' if name=='target_count' else 'train')
        assert [group['id'] for group in dimension['groups']] == [group['id'] for group in saved_dimension['groups']] == expected_ids[name]
        assert sum(group['n_targets'] for group in dimension['groups']) == sum(map(len,gold['targets'].values()))
        if name != 'duration':
            assert sum(group['n_users'] for group in dimension['groups']) == len(gold['targets'])
        for group,saved in zip(dimension['groups'],saved_dimension['groups']):
            group_id = group['id']
            checked.append(verify_group(group,saved,members[group_id],source_rows,manifest['protocol_fingerprint']))
            definition = group['definition']
            if name=='target_count':
                expected = {'target_1':{'minimum':1,'maximum':1},'target_2_5':{'minimum':2,'maximum':5},
                    'target_6_plus':{'minimum':6,'maximum':None}}[group_id]
                same(definition,expected)
            elif group_id=='duration_unknown':
                assert definition == {'unknown':True}
            else:
                index = expected_ids[name].index(group_id)
                edges = gold['activity_quantiles'][1:4] if name=='activity' else (gold['duration_quantiles'] or [])[1:4]
                same(definition['lower'],edges[index-1] if index and edges else None)
                same(definition['upper'],edges[index] if index<3 and edges else None)
                assert definition['quartile']==index+1 and definition['lower_inclusive'] is False and definition['upper_inclusive'] is True
    overall = verify_group(manifest['overall'],evidence['overall'],gold['targets'],source_rows,manifest['protocol_fingerprint'])
    return checked,overall


def expected_csv_rows(manifest):
    common = {'study_id':manifest['id'], 'source_study_id':manifest['source_study']['id'],
        'source_manifest_sha256':manifest['source_study']['manifest_sha256'],
        'protocol_fingerprint':manifest['protocol_fingerprint'], 'recipe_fingerprint':manifest['recipe_fingerprint'],
        'value_unit':'ratio; differences are absolute ratios, multiply by100 for percentage points'}
    definitions,summary,runs = [],[],[]
    for dimension in manifest['dimensions']:
        for group in dimension['groups']:
            identity = {key:dimension[key] for key in ('unit','user_overlap','fit_partition')}
            identity.update({'dimension_id':dimension['id'],'dimension_label':dimension['label'],
                'group_id':group['id'],'group_label':group['label'],
                'definition_json':json.dumps(group['definition'],ensure_ascii=False,sort_keys=True,separators=(',',':')),
                'n_users':group['n_users'],'n_targets':group['n_targets'],'low_support':group['low_support'],
                'target_user_sha256':group['target_user_sha256'],**common})
            definitions.append(identity)
            for metric in METRICS:
                row = {**identity,'metric':metric}
                for role in ('baseline','reranked','difference'):
                    for field in ('mean','std'):
                        row[f'{role}_{field}'] = group['aggregate'][role][metric][field]
                summary.append(row)
                for run in group['runs']:
                    pair = run['paired']['metrics'][metric]
                    runs.append({**identity,'metric':metric,'seed':run['seed'],
                        'baseline':run['baseline'][metric],'reranked':run['reranked'][metric],
                        **{key:pair[key] for key in ('difference','ci_lower','ci_upper','interval_excludes_zero')},
                        'baseline_hit_count':run['hit_counts']['baseline'],'reranked_hit_count':run['hit_counts']['reranked'],
                        'no_observed_hits':run['diagnostics']['no_observed_hits'],
                        'degenerate_interval':None if pair['ci_lower'] is None else pair['ci_lower']==pair['ci_upper'],
                        **{key:run['paired'][key] for key in ('paired_users','bootstrap_seed','bootstrap_samples','direction')}})
    return {'groups.csv':definitions,'group-summary.csv':summary,'group-runs.csv':runs}


def verify_reports(folder, manifest):
    counts = {}
    for filename,expected_rows in expected_csv_rows(manifest).items():
        data = (folder/filename).read_bytes()
        assert data.startswith(b'\xef\xbb\xbf'), filename
        reader = csv.DictReader(io.StringIO(data.decode('utf-8-sig'),newline=''))
        actual_rows = list(reader)
        assert len(actual_rows)==len(expected_rows)
        for actual,expected in zip(actual_rows,expected_rows):
            assert set(actual)==set(expected)
            for key,value in expected.items():
                saved = actual[key]
                if value is None:
                    assert saved=='', (filename,key,saved)
                elif isinstance(value,bool):
                    assert saved==str(value)
                elif isinstance(value,(float,int)):
                    close(float(saved),float(value))
                else:
                    text = str(value)
                    if text.lstrip().startswith(('=','+','-','@')):
                        text = "'"+text
                    assert saved==text, (filename,key,saved,text)
                active = saved.lstrip()
                assert not active.startswith(('=','+','@')), (filename,key,saved)
                if active.startswith('-'):
                    assert re.fullmatch(r'-?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?',active), (filename,key,saved)
        counts[filename]=len(actual_rows)
    markdown = (folder/'report.md').read_text(encoding='utf8')
    document = (folder/'report.html').read_text(encoding='utf8')
    for text in (markdown,document):
        assert manifest['id'] in text and manifest['source_study']['id'] in text
        for key in ('snapshot_sha256','protocol_fingerprint','recipe_fingerprint'):
            assert manifest[key] in text
        assert manifest['source_study']['manifest_sha256'] in text
        assert 'min(10,子集目标数)' in text and '未作多重比较校正' in text
        assert '不能把三种子' in text and '2000' in text and '1729' in text
        assert '零宽区间' in text
    assert '<script' not in document.lower() and '<iframe' not in document.lower()
    def percent(value): return '—' if value is None else f'{value*100:.4f}%'
    def mean_sd(value): return '—' if value['mean'] is None else f"{percent(value['mean'])} ± {value['std']*100:.4f}个百分点"
    expected_tables = []
    for dimension in manifest['dimensions']:
        for group in dimension['groups']:
            for metric in METRICS:
                delta = group['aggregate']['difference'][metric]['mean']
                expected_tables.append([group['label'],str(group['n_users']),str(group['n_targets']),
                    '空组' if not group['n_users'] else '样本较少' if group['low_support'] else '仍需谨慎解释',
                    'Recall@10' if metric=='recall' else 'NDCG@10',
                    mean_sd(group['aggregate']['baseline'][metric]),mean_sd(group['aggregate']['reranked'][metric]),
                    '—' if delta is None else f'{delta*100:+.4f}'])
        for group in dimension['groups']:
            for run in group['runs']:
                for metric in METRICS:
                    pair = run['paired']['metrics'][metric]
                    warning = ('空组' if not group['n_users'] else '未观察到命中' if run['diagnostics']['no_observed_hits']
                        else '区间退化' if pair['ci_lower']==pair['ci_upper'] else '样本较少' if group['low_support'] else '探索性区间')
                    expected_tables.append([group['label'],str(run['seed']),
                        'Recall@10' if metric=='recall' else 'NDCG@10',
                        *['—' if pair[key] is None else f'{pair[key]*100:+.4f}' for key in ('difference','ci_lower','ci_upper')],warning])
    html_rows = [re.findall(r'<td(?:\s[^>]*)?>(.*?)</td>',row,re.S) for row in re.findall(r'<tr(?:\s[^>]*)?>(.*?)</tr>',document,re.S)]
    html_rows = [[html.unescape(value) for value in row] for row in html_rows if row]
    same(html_rows,expected_tables)
    md_rows = [line for line in markdown.splitlines() if line.startswith('| ') and not line.startswith('| ---')]
    # Six table headers, followed by summary and seed-CI rows for each dimension.
    md_values = [[cell.strip() for cell in line[2:-2].split(' | ')] for line in md_rows
        if not line.startswith('| 分组 |')]
    same(md_values,expected_tables)
    defined = [run['paired']['metrics'][metric] for dimension in manifest['dimensions']
        for group in dimension['groups'] for run in group['runs'] for metric in METRICS
        if run['paired']['metrics'][metric]['difference'] is not None]
    excludes = sum(pair['interval_excludes_zero'] is True for pair in defined)
    expected_text = f'共有{len(defined)}个非空的逐组、逐种子、逐指标95%用户配对区间，其中{excludes}个不包含零'
    assert expected_text in markdown and expected_text in document
    overall = [pair for run in manifest['overall']['runs'] for pair in run['paired']['metrics'].values() if pair['difference'] is not None]
    expected_text = f'总体准确性{len(overall)}个逐种子用户配对区间中，{sum(pair["interval_excludes_zero"] is True for pair in overall)}个不包含零'
    assert expected_text in markdown and expected_text in document
    return {**counts,'markdown_numeric_rows':len(md_values),'html_numeric_rows':len(html_rows),
        'summary_rows':24,'paired_interval_rows':72,
        'defined_group_intervals':len(defined),'group_intervals_excluding_zero':excludes,'formula_active_cells':0}


def preflight():
    gold = reconstruct('shortvideo', 'v2-94db86a7e0a9738b389eb196',
        'b8dd294ee985bbc6e28efc109d401b20a040f13a57bae0655892666e9fe9fb3a')
    members = memberships(gold)
    return {'status':'passed', 'train_rows':len(gold['train']), 'train_users':len(gold['activity']),
        'catalog_items':len(gold['catalog']), 'test_users':len(gold['targets']),
        'test_targets':sum(map(len, gold['targets'].values())),
        'activity_quantiles':gold['activity_quantiles'], 'duration_quantiles':gold['duration_quantiles'],
        'groups': {name:{'users':len(users), 'targets':sum(map(len,users.values())),
            'target_user_sha256':digest(users)} for name,users in members.items()}}


def audit(study_id, database, output_path=None):
    assert re.fullmatch('[a-f0-9]{32}',study_id)
    folder = ROOT/'backend/data/studies'/study_id
    with sqlite3.connect(Path(database).resolve().as_uri()+'?mode=ro',uri=True) as db:
        database_rows = {row[0]:{'sha256':row[1],'version':row[2],'fingerprint':row[3]}
            for row in db.execute('select id,manifest_sha256,dataset_version,protocol_fingerprint from research_study')}
        experiments = {row[0]:json.loads(row[1]) for row in db.execute('select id,config from model_experiment')}
    study,payload = checked_json(folder,'study.json',database_rows[study_id]['sha256'])
    assert study['id']==study_id and study['schema']=='subgroup-robustness-v1' and study['status']=='completed'
    assert study['dataset_version']==database_rows[study_id]['version']
    assert study['protocol_fingerprint']==database_rows[study_id]['fingerprint']
    assert study['seeds']==SEEDS and study['top_k']==10 and study['direction']=='reranked minus baseline'
    protocol = study['protocol']
    assert protocol['fingerprint']==study['protocol_fingerprint']==digest({key:value for key,value in protocol.items() if key!='fingerprint'})
    assert protocol['source']['dataset_id']==study['dataset_id']
    assert protocol['source']['dataset_version']==study['dataset_version']
    assert protocol['source']['snapshot_sha256']==study['snapshot_sha256']
    same(study['source_quality'],protocol['source']['source_quality'])
    differences = set()
    source_hashes(study,differences)
    assert study['assembly_provenance']['source_file']=='backend/app/robustness_study.py'
    source_names = ('research/robustness.py','research/run_robustness.py','backend/app/robustness_study.py',
        'backend/app/robustness_report.py','backend/app/evaluation.py')
    sources = study['environment']['source_files']
    assert study['recipe_fingerprint']==digest({'recipe':study['recipe'],
        'source_study_sha256':study['source_study']['manifest_sha256'],
        'sources':{name:sources[name]['sha256'] for name in source_names}})
    recipe = study['recipe']
    assert recipe['top_k']==10 and recipe['target_count']==[1,'2-5','6+']
    assert recipe['target_subset_denominator'] is True and recipe['low_support_users']==30
    assert recipe['bootstrap_samples']==2000 and recipe['bootstrap_seed']==1729
    assert recipe['test_used_for_selection'] is False and recipe['diagnostic_only'] is True
    assert recipe['multiple_comparisons_adjusted'] is False and recipe['seed_pooling'] is False
    assert recipe['empty_metrics']=='null'
    analysis = study['analysis']
    assert analysis['new_model_training_runs']==analysis['new_ranking_inference_runs']==0
    assert analysis['test_parameter_search'] is False and analysis['seed_pooling'] is False
    assert analysis['bootstrap_seed']==1729 and analysis['bootstrap_samples']==2000
    assert analysis['multiple_comparisons_adjusted'] is False and analysis['low_support_threshold']==30
    files = {}
    for entry in study['files']:
        assert re.fullmatch(r'[A-Za-z0-9_-]+\.(?:json|npz|md|html|csv)',entry['name']) and entry['name']!='study.json'
        assert entry['name'] not in files
        data = (folder/entry['name']).read_bytes()
        assert len(data)==entry['bytes'] and hashlib.sha256(data).hexdigest()==entry['sha256']
        files[entry['name']]=entry
    assert set(files)=={'grouping.npz','groups-evidence.json','report.md','report.html','groups.csv','group-summary.csv','group-runs.csv'}
    gold = reconstruct(study['dataset_id'],study['dataset_version'],study['snapshot_sha256'])
    assert study['counts']=={'test_users':len(gold['targets']),'target_events':sum(map(len,gold['targets'].values())),
        'candidate_items':len(gold['catalog']),'train_users':len(gold['activity']),'train_rows':len(gold['train'])}
    assert protocol['split']['valid_start']==gold['valid_start'] and protocol['split']['test_start']==gold['test_start']
    grouping = verify_grouping(folder/'grouping.npz',study['grouping'],gold)
    parent,source_rows,_ = verify_parent(study,database_rows,experiments,gold,differences)
    evidence,_ = checked_json(folder,'groups-evidence.json',files['groups-evidence.json']['sha256'])
    assert evidence['schema']=='fixed-ranking-subgroups-evidence-v1'
    assert evidence['protocol_fingerprint']==study['protocol_fingerprint'] and evidence['top_k']==10 and evidence['seeds']==SEEDS
    groups,overall = verify_dimensions(study,evidence,gold,source_rows)
    for run,parent_run in zip(study['overall']['runs'],parent['runs']):
        same(run['paired']['metrics'],parent_run['paired']['metrics'])
        for role in ('baseline','reranked'):
            same(run[role],{metric:parent_run[f'{role}_test']['metrics'][metric] for metric in METRICS})
    reports = verify_reports(folder,study)
    proof = {'status':'passed','study_id':study_id,'manifest_sha256':hashlib.sha256(payload).hexdigest(),
        'source_study':study['source_study'],'protocol_fingerprint':study['protocol_fingerprint'],
        'recipe_fingerprint':study['recipe_fingerprint'],'snapshot_sha256':study['snapshot_sha256'],
        'verifier_sha256':hashlib.sha256(SOURCE_BYTES).hexdigest(),
        'assembly_source_sha256':study['assembly_provenance']['source_sha256'],
        'saved_source_files_different_from_current_release':sorted(differences),
        'historical_source_policy':'Archived source and all data/model/file hashes remain exact; current-release changes are informational.',
        'grouping':grouping,'groups_checked':groups,'overall_checked':overall,'reports_checked':reports,
        'user_group_seed_rows_checked':sum(item['users'] for item in groups)*3+overall['users']*3,
        'new_model_training_or_ranking_inference_runs':0,
        'limitations':['Exploratory post-hoc groups and multiple comparisons are unadjusted.',
            'Duration groups overlap in users and subset target denominators differ.',
            'Three seeds repeat the same users; no artificial sample pooling.',
            'No observed hits or degenerate intervals do not prove equal population effects.']}
    if output_path:
        Path(output_path).write_text(json.dumps(proof,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(proof,ensure_ascii=False,indent=2))
    return proof


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--study-id')
    parser.add_argument('--database',type=Path,default=ROOT/'backend/data/pulselens.db')
    parser.add_argument('--output',type=Path)
    parser.add_argument('--preflight',action='store_true')
    args = parser.parse_args()
    if args.preflight:
        proof = preflight()
        if args.output:
            args.output.write_text(json.dumps(proof,ensure_ascii=False,indent=2),encoding='utf8')
        print(json.dumps(proof,ensure_ascii=False,indent=2))
    else:
        assert args.study_id, '--study-id is required'
        audit(args.study_id,args.database,args.output)
