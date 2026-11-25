"""Independent read-only diversity audit; stdlib and NumPy, no app imports."""
import argparse
import csv
import hashlib
import json
import math
import re
import sqlite3
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
VERSION = 'v2-94db86a7e0a9738b389eb196'
SNAPSHOT = 'b8dd294ee985bbc6e28efc109d401b20a040f13a57bae0655892666e9fe9fb3a'
SEEDS = [42, 7, 2026]
STRENGTHS = [0., .1, .2, .3, .5]
UNKNOWN = {'', 'unknown', 'none', 'null', 'nan', '未知', '不详', '未分类'}
DIV_METRICS = ('category_ild', 'category_ild_known', 'category_pair_coverage', 'category_known_slot_ratio',
    'category_entropy_known', 'author_unique_ratio', 'author_unique_known_ratio',
    'author_known_slot_ratio', 'author_hhi_known', 'objective')


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def close(left, right):
    assert math.isclose(left, right, rel_tol=1e-12, abs_tol=1e-15), (left, right)


def interval(values, samples):
    values = np.asarray(values, dtype=float)
    indices = np.random.default_rng(1729).integers(len(values), size=(samples, len(values)))
    return np.quantile(values[indices].mean(axis=1), [.025, .975])


def positive(row):
    return (float(row['watch_time']) > 3 or
        (json.loads(row['known_fields']).get('liked') is True and
         row['liked'].strip().lower() in {'true', '1', '1.0', 'yes'}))


def known_token(value):
    return str(value).strip().lower() not in UNKNOWN


def reconstruct():
    source = ROOT/'backend/data/versions/shortvideo'/VERSION/'data.csv'
    assert hashlib.sha256(source.read_bytes()).hexdigest() == SNAPSHOT
    with source.open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(stream))
    rows.sort(key=lambda row: (float(row['event_time']), row['user_id'], row['video_id']))
    times = sorted({float(row['event_time']) for row in rows})
    valid_start, test_start = times[int(len(times)*.7)], times[int(len(times)*.85)]
    train = [row for row in rows if float(row['event_time']) < valid_start]
    seen, positive_pairs, roots, authors = [defaultdict(set) for _ in range(4)]
    for row in train:
        user, item = row['user_id'], row['video_id']
        seen[user].add(item)
        if positive(row):
            positive_pairs[user].add(item)
        categories = [value for value in json.loads(row['root_ids']) if known_token(value)]
        if not categories:
            categories = [path.get('root_id', '') for path in json.loads(row['category_paths']) if isinstance(path, dict)]
        roots[item].update(str(value).strip() for value in categories if known_token(value))
        if known_token(row['author_id']):
            authors[item].add(row['author_id'].strip())
    catalog = tuple(sorted({row['video_id'] for row in train}))
    metadata = {item: {'roots': frozenset(roots[item]),
        'author': next(iter(authors[item])) if len(authors[item]) == 1 else None,
        'author_status': 'known' if len(authors[item]) == 1 else 'conflicting' if authors[item] else 'missing'} for item in catalog}
    targets = {}
    for split in ('valid', 'test'):
        chosen = defaultdict(dict)
        for row in rows:
            time, user, item = float(row['event_time']), row['user_id'], row['video_id']
            take = valid_start <= time < test_start if split == 'valid' else time >= test_start
            if take and positive(row) and len(positive_pairs[user]) >= 2 and item in metadata and item not in seen[user]:
                chosen[user].setdefault(item, time)
        targets[split] = dict(chosen)
    return {'train': train, 'seen': seen, 'catalog': catalog, 'targets': targets,
        'metadata': metadata, 'valid_start': valid_start, 'test_start': test_start}


def jaccard(left, right):
    return len(left & right) / len(left | right) if left and right else 0.


def rerank(pool, metadata, strength, top_k=10):
    assert len(pool) == len(set(pool))
    if strength == 0:
        return list(pool[:top_k])
    n = len(pool)
    relevance = {item: (n-1-index)/(n-1) if n > 1 else 1. for index, item in enumerate(pool)}
    selected, remaining = [], list(pool)
    while remaining and len(selected) < top_k:
        scored = []
        for index, item in enumerate(remaining):
            current = metadata[item]
            categories = max([jaccard(current['roots'], metadata[prior]['roots']) for prior in selected], default=0.)
            author = max([float(current['author'] is not None and current['author'] == metadata[prior]['author']) for prior in selected], default=0.)
            score = (1-strength)*relevance[item] - strength*(.5*categories+.5*author)
            scored.append((score, -pool.index(item), index))
        chosen_index = max(scored)[2]
        selected.append(remaining.pop(chosen_index))
    return selected


def diversity(ranking, metadata):
    n = len(ranking)
    all_pairs, known_pairs, distance = n*(n-1)//2, 0, 0.
    category_slots, author_slots, mass, author_counts = 0, 0, Counter(), Counter()
    for index, item in enumerate(ranking):
        current = metadata[item]
        if current['roots']:
            category_slots += 1
            for category in current['roots']:
                mass[category] += 1/len(current['roots'])
        if current['author'] is not None:
            author_slots += 1
            author_counts[current['author']] += 1
        for other in ranking[index+1:]:
            if current['roots'] and metadata[other]['roots']:
                known_pairs += 1
                distance += 1-jaccard(current['roots'], metadata[other]['roots'])
    return {'category_ild': distance/all_pairs if all_pairs else 0.,
        'category_ild_known': distance/known_pairs if known_pairs else None,
        'category_pair_coverage': known_pairs/all_pairs if all_pairs else 0.,
        'category_known_slot_ratio': category_slots/n if n else 0.,
        'category_entropy_known': -math.fsum((value/category_slots)*math.log(value/category_slots) for value in mass.values()) if category_slots else None,
        'author_unique_ratio': len(author_counts)/n if n else 0.,
        'author_unique_known_ratio': len(author_counts)/author_slots if author_slots else None,
        'author_known_slot_ratio': author_slots/n if n else 0.,
        'author_hhi_known': math.fsum((count/author_slots)**2 for count in author_counts.values()) if author_slots else None,
        'objective': .5*(distance/all_pairs if all_pairs else 0.)+.5*(len(author_counts)/n if n else 0.)}


def verify_result(result, gold, split, pools, strength, *, enriched=True):
    users, targets, metadata = sorted(gold['targets'][split]), gold['targets'][split], gold['metadata']
    assert result['split'] == split and result['top_k'] == 10
    assert [row['user_id'] for row in result['per_user']] == users
    covered, div_rows = set(), []
    for row in result['per_user']:
        user, ranking = row['user_id'], row['ranking']
        assert row['target_ids'] == sorted(targets[user]) and row['target_times'] == targets[user]
        assert ranking == rerank(pools[user], metadata, strength)
        assert len(ranking) == len(set(ranking)) == min(10, len(pools[user]))
        assert set(ranking) <= set(gold['catalog']) and not set(ranking) & gold['seen'][user]
        hits = sum(item in targets[user] for item in ranking)
        ideal = sum(1/math.log2(index+2) for index in range(min(10, len(targets[user]))))
        gain = sum(1/math.log2(index+2) for index, item in enumerate(ranking) if item in targets[user])
        assert row['hit_count'] == hits and row['target_count'] == len(targets[user])
        close(row['recall'], hits/len(targets[user]))
        close(row['ndcg'], gain/ideal)
        covered.update(ranking)
        if enriched:
            expected = diversity(ranking, metadata)
            assert set(row['diversity']) == set(DIV_METRICS)
            for name, value in expected.items():
                if value is None:
                    assert row['diversity'][name] is None
                else:
                    close(row['diversity'][name], value)
            div_rows.append(expected)
    for metric in ('recall', 'ndcg'):
        values = [row[metric] for row in result['per_user']]
        close(result['metrics'][metric], statistics.fmean(values))
        assert np.allclose(result['metrics']['ci95'][metric], interval(values, 1000), rtol=0, atol=1e-15)
    close(result['metrics']['coverage'], len(covered)/len(gold['catalog']))
    if enriched:
        assert result['diversity']['evaluated_users'] == len(users)
        for metric in DIV_METRICS:
            values = [row[metric] for row in div_rows if row[metric] is not None]
            assert result['diversity']['supported_users'][metric] == len(values)
            if values:
                close(result['diversity'][metric], statistics.fmean(values))
            else:
                assert result['diversity'][metric] is None
    return {row['user_id']: row for row in result['per_user']}


def verify_metadata(path, summary, gold):
    items = gold['catalog']
    rows = [[item, sorted(gold['metadata'][item]['roots']), gold['metadata'][item]['author'] or '',
        gold['metadata'][item]['author_status']] for item in items]
    assert summary['metadata_sha256'] == digest(rows)
    assert summary['fit_partition'] == 'train' and summary['fit_rows'] == len(gold['train'])
    assert summary['catalog_items'] == len(items)
    with np.load(path, allow_pickle=False) as archive:
        data = {name: archive[name] for name in archive.files}
        assert tuple(map(str, data['items'])) == items
        assert str(data['fit_partition']) == 'train' and int(data['fit_rows']) == len(gold['train'])
        assert str(data['metadata_sha256']) == summary['metadata_sha256']
        for index, item in enumerate(items):
            expected = gold['metadata'][item]
            assert json.loads(str(data['root_ids_json'][index])) == sorted(expected['roots'])
            assert str(data['author_ids'][index]) == (expected['author'] or '')
            assert str(data['author_status'][index]) == expected['author_status']
    return summary['metadata_sha256']


def verify_pool(path, model_path, gold, fingerprint):
    union = sorted(set(gold['targets']['valid']) | set(gold['targets']['test']))
    pools, pool_scores = {}, {}
    with np.load(path, allow_pickle=False) as archive:
        data = {name: archive[name] for name in archive.files}
        assert list(map(str, data['users'])) == union
        assert list(map(str, data['valid_users'])) == sorted(gold['targets']['valid'])
        assert list(map(str, data['test_users'])) == sorted(gold['targets']['test'])
        assert str(data['protocol_fingerprint']) == fingerprint
        assert int(data['pool_size']) == 100
        assert data['items'].shape == data['scores'].shape == (len(union), 100)
        for index, user in enumerate(union):
            n = min(100, len(gold['catalog'])-len(gold['seen'][user]))
            assert int(data['lengths'][index]) == n
            pools[user] = list(map(str, data['items'][index, :n]))
            pool_scores[user] = data['scores'][index, :n].copy()
            assert len(pools[user]) == len(set(pools[user])) == n
            assert not set(pools[user]) & gold['seen'][user]
            assert np.isfinite(pool_scores[user]).all()
            assert np.all(data['items'][index, n:] == '') and np.all(data['scores'][index, n:] == 0)
        assert str(data['pool_sha256']) == digest([[user, pools[user]] for user in union])
    with np.load(model_path, allow_pickle=False) as model:
        items = tuple(map(str, model['items']))
        assert items == gold['catalog']
        users = {str(user): index for index, user in enumerate(model['users'])}
        assert set(users) == set(gold['seen'])
        item_index = {item: index for index, item in enumerate(items)}
        # NpzFile indexing decompresses an array each time; cache once per model.
        item_factors = model['item_factors']
        user_factors, item_bias = model['user_factors'], model['item_bias']
        for user in union:
            # Independent dense factor scoring + stable full sort, no ranker class.
            scores = np.sum(item_factors*user_factors[users[user]], axis=1)+item_bias
            assert np.isfinite(scores).all()
            scores[[item_index[item] for item in gold['seen'][user]]] = -np.inf
            order = np.argsort(-scores, kind='stable')[:len(pools[user])]
            assert [items[index] for index in order] == pools[user]
            assert np.allclose(scores[order], pool_scores[user], rtol=1e-12, atol=1e-15)
    return pools


def assert_same(actual, expected):
    if isinstance(expected, dict):
        assert set(actual) == set(expected), (set(actual), set(expected))
        for name, value in expected.items():
            assert_same(actual[name], value)
    elif isinstance(expected, list):
        assert len(actual) == len(expected)
        for left, right in zip(actual, expected):
            assert_same(left, right)
    elif expected is None or isinstance(expected, (str, bool, int)):
        assert actual == expected, (actual, expected)
    else:
        close(actual, expected)


def verify_baseline(run, records, gold, pools, fingerprint, current_source_differences):
    experiment_id = run['base_experiment_id']
    assert re.fullmatch('[a-f0-9]{32}', experiment_id)
    record = records[experiment_id]
    config = record['config']
    folder = ROOT/'backend/data/experiments'/experiment_id
    payload = (folder/'artifact.json').read_bytes()
    package = json.loads(payload)
    assert hashlib.sha256(payload).hexdigest() == run['base_artifact_sha256'] == config['artifact']['sha256']
    assert package['experiment']['id'] == experiment_id
    assert package['experiment']['config'] == {name: value for name, value in config.items() if name != 'artifact'}
    assert package['experiment']['algorithm'] == 'bpr' and package['experiment']['status'] == 'completed'
    assert config['seed'] == run['seed'] and not config.get('ablation_variant')
    assert config['protocol_fingerprint'] == fingerprint and config['snapshot_sha256'] == SNAPSHOT
    for relative, saved in package['environment']['source_files'].items():
        assert hashlib.sha256(saved['text'].encode()).hexdigest() == saved['sha256']
        current = ROOT/relative
        if not current.is_file() or hashlib.sha256(current.read_bytes()).hexdigest() != saved['sha256']:
            current_source_differences.add(relative)
    for entry in package['files']:
        assert re.fullmatch(r'[A-Za-z0-9_-]+\.npz', entry['name'])
        data = (folder/entry['name']).read_bytes()
        assert len(data) == entry['bytes'] and hashlib.sha256(data).hexdigest() == entry['sha256']
    for split, key in [('valid', 'validation'), ('test', 'test')]:
        assert package['evaluation'][key]['protocol_fingerprint'] == fingerprint
        verify_result(package['evaluation'][key], gold, split, pools, 0., enriched=False)
    return package, folder


def audit(study_id, database, output_path=None):
    assert re.fullmatch('[a-f0-9]{32}', study_id)
    folder = ROOT/'backend/data/studies'/study_id
    payload = (folder/'study.json').read_bytes()
    study = json.loads(payload)
    with sqlite3.connect(Path(database).resolve().as_uri()+'?mode=ro', uri=True) as db:
        master_sha = db.execute('select manifest_sha256 from research_study where id=?', (study_id,)).fetchone()[0]
        records = {row[0]: {'config': json.loads(row[1])} for row in db.execute('select id,config from model_experiment')}
    assert hashlib.sha256(payload).hexdigest() == master_sha
    assert study['id'] == study_id and study['schema'] == 'diversity-reranking-v1' and study['status'] == 'completed'
    assert study['dataset_version'] == VERSION and study['snapshot_sha256'] == SNAPSHOT
    assert study['seeds'] == SEEDS and [run['seed'] for run in study['runs']] == SEEDS
    assert study['direction'] == 'reranked minus baseline' and study['top_k'] == 10
    protocol = study['protocol']
    fingerprint = study['protocol_fingerprint']
    assert protocol['fingerprint'] == fingerprint == digest({name: value for name, value in protocol.items() if name != 'fingerprint'})
    assert protocol['source']['snapshot_sha256'] == SNAPSHOT and protocol['source']['source_quality']['upstream_verified'] is False
    assembly = study['assembly_provenance']
    current_source_differences = set()
    assert assembly['source_file'] == 'backend/app/diversity_study.py'
    assert hashlib.sha256(assembly['source_text'].encode()).hexdigest() == assembly['source_sha256']
    if not (ROOT/assembly['source_file']).is_file() or hashlib.sha256((ROOT/assembly['source_file']).read_bytes()).hexdigest() != assembly['source_sha256']:
        current_source_differences.add(assembly['source_file'])
    sources = study['environment']['source_files']
    for relative, saved in sources.items():
        assert hashlib.sha256(saved['text'].encode()).hexdigest() == saved['sha256']
        current = ROOT/relative
        if not current.is_file() or hashlib.sha256(current.read_bytes()).hexdigest() != saved['sha256']:
            current_source_differences.add(relative)
    recipe_sources = ('research/diversity.py', 'research/run_diversity.py', 'research/bpr.py',
        'backend/app/evaluation.py', 'backend/app/diversity_study.py')
    recipe = study['recipe']
    assert (recipe['candidate_pool_size'], recipe['top_k'], recipe['lambda_grid']) == (100, 10, STRENGTHS)
    assert recipe['validation_ndcg_retention'] == .95 and recipe['selection_partition'] == 'valid'
    assert recipe['test_used_for_selection'] is False and recipe['metadata_partition'] == 'train'
    recipe_sha = digest({'recipe': recipe, 'sources': {name: sources[name]['sha256'] for name in recipe_sources},
        'baselines': {str(run['seed']): run['base_artifact_sha256'] for run in study['runs']}})
    assert recipe_sha == study['recipe_fingerprint']
    assert len({entry['name'] for entry in study['files']}) == len(study['files']) == 9
    expected_files = {f'seed{seed}-{suffix}' for seed in SEEDS for suffix in ('pool.npz', 'metadata.npz', 'evaluation.json')}
    assert {entry['name'] for entry in study['files']} == expected_files
    for entry in study['files']:
        assert re.fullmatch(r'[A-Za-z0-9_-]+\.(npz|json)', entry['name'])
        data = (folder/entry['name']).read_bytes()
        assert len(data) == entry['bytes'] and hashlib.sha256(data).hexdigest() == entry['sha256']
    gold = reconstruct()
    assert protocol['split']['valid_start'] == gold['valid_start'] and protocol['split']['test_start'] == gold['test_start']
    assert protocol['candidate_sha256'] == digest(gold['catalog'])
    for split in ('valid', 'test'):
        assert protocol['target_user_sha256'][split] == digest(gold['targets'][split])
    tested = []
    for run in study['runs']:
        seed = run['seed']
        assert run['protocol_fingerprint'] == fingerprint and run['recipe_fingerprint'] == recipe_sha
        base_folder = ROOT/'backend/data/experiments'/run['base_experiment_id']
        pools = verify_pool(folder/f'seed{seed}-pool.npz', base_folder/'model.npz', gold, fingerprint)
        print(f'Independently verified seed={seed}: {len(pools)} full-catalog Top100 pools.', file=sys.stderr, flush=True)
        base, _ = verify_baseline(run, records, gold, pools, fingerprint, current_source_differences)
        verify_metadata(folder/f'seed{seed}-metadata.npz', run['metadata_summary'], gold)
        assert run['metadata_summary'] == study['metadata']['summary']
        evidence = json.loads((folder/f'seed{seed}-evaluation.json').read_bytes())
        assert set(evidence) == {'baseline_valid', 'baseline_test', 'reranked_valid', 'reranked_test', 'validation_grid'}
        for split, key in [('valid', 'validation'), ('test', 'test')]:
            result = evidence[f'baseline_{split}']
            verify_result(result, gold, split, pools, 0.)
            # The baseline rankings and original scores are historical evidence.
            assert [{name: value for name, value in row.items() if name != 'diversity'} for row in result['per_user']] == base['evaluation'][key]['per_user']
            assert_same(result['metrics'], base['evaluation'][key]['metrics'])
        curve = run['validation_curve']
        assert [entry['lambda'] for entry in curve] == STRENGTHS
        assert [entry['lambda'] for entry in evidence['validation_grid']] == STRENGTHS
        minimum = .95*evidence['baseline_valid']['metrics']['ndcg']
        for point, entry in zip(curve, evidence['validation_grid']):
            result = entry['evaluation']
            assert result['protocol_fingerprint'] == fingerprint
            verify_result(result, gold, 'valid', pools, point['lambda'])
            assert_same(point['metrics'], result['metrics'])
            assert_same(point['diversity'], result['diversity'])
            assert point['feasible'] is (result['metrics']['ndcg']+1e-15 >= minimum)
        selected = min((point for point in curve if point['feasible']), key=lambda point: (-point['diversity']['objective'], point['lambda']))
        assert [point['selected'] for point in curve] == [point is selected for point in curve]
        assert run['selected_lambda'] == selected['lambda']
        selection = run['selection']
        assert selection['partition'] == 'valid' and selection['test_used_for_selection'] is False
        assert selection['grid'] == STRENGTHS and selection['retention_ratio'] == .95 and selection['feasibility_tolerance'] == 1e-15
        assert selection['selected_lambda'] == selected['lambda']
        close(selection['minimum_ndcg'], minimum)
        close(selection['baseline_ndcg'], evidence['baseline_valid']['metrics']['ndcg'])
        assert_same(evidence['reranked_valid'], next(entry['evaluation'] for entry in evidence['validation_grid'] if entry['lambda'] == selected['lambda']))
        verify_result(evidence['reranked_test'], gold, 'test', pools, selected['lambda'])
        for role in ('baseline', 'reranked'):
            assert_same(run[f'{role}_test'], {name: evidence[f'{role}_test'][name] for name in ('metrics', 'diversity')})
        pair = run['paired']
        assert pair['protocol_fingerprint'] == fingerprint and pair['direction'] == 'right minus left'
        assert pair['seed'] == pair['training_seed'] == seed and pair['bootstrap_seed'] == 1729
        left = {row['user_id']: row for row in evidence['baseline_test']['per_user']}
        right = {row['user_id']: row for row in evidence['reranked_test']['per_user']}
        for metric in ('recall', 'ndcg'):
            differences = [right[user][metric]-left[user][metric] for user in sorted(left)]
            expected_interval = interval(differences, 2000)
            close(pair['metrics'][metric]['difference'], statistics.fmean(differences))
            close(pair['metrics'][metric]['ci_lower'], expected_interval[0])
            close(pair['metrics'][metric]['ci_upper'], expected_interval[1])
            assert pair['metrics'][metric]['interval_excludes_zero'] is bool(expected_interval[0] > 0 or expected_interval[1] < 0)
        assert [example['user_id'] for example in run['examples']] == sorted(left)[:3]
        for example in run['examples']:
            user = example['user_id']
            assert example['target_ids'] == sorted(gold['targets']['test'][user])
            for role, values in [('baseline', left), ('reranked', right)]:
                assert [item['video_id'] for item in example[role]] == values[user]['ranking']
                assert_same(example[f'{role}_diversity'], values[user]['diversity'])
                for item in example[role]:
                    expected = gold['metadata'][item['video_id']]
                    assert item['root_ids'] == sorted(expected['roots'])
                    assert item['author_id'] == expected['author'] and item['author_status'] == expected['author_status']
                    assert item['relevant'] is (item['video_id'] in gold['targets']['test'][user])
        tested.append({'seed': seed, 'base_experiment_id': run['base_experiment_id'], 'selected_lambda': selected['lambda'],
            'full_catalog_users_checked': len(pools), 'validation_candidates_replayed': len(STRENGTHS),
            'validation_users': len(gold['targets']['valid']), 'test_users': len(gold['targets']['test'])})
        print(f'Independently verified seed={seed}: all validation strengths and selected test.', file=sys.stderr, flush=True)
    for role in ('baseline', 'reranked'):
        for metric, aggregate in study['aggregate'][role].items():
            location = 'metrics' if metric in ('recall', 'ndcg', 'coverage') else 'diversity'
            values = [run[f'{role}_test'][location][metric] for run in study['runs']]
            close(aggregate['mean'], statistics.fmean(values))
            close(aggregate['std'], statistics.stdev(values))
    proof = {'status': 'passed', 'study_id': study_id, 'manifest_sha256': master_sha,
        'protocol_fingerprint': fingerprint, 'recipe_fingerprint': recipe_sha, 'snapshot_sha256': SNAPSHOT,
        'verifier_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'assembly_source_sha256': assembly['source_sha256'], 'train_rows': len(gold['train']),
        'saved_source_files_different_from_current_release': sorted(current_source_differences),
        'historical_source_policy': 'Archived source text/SHA remains exact; current-release revisions are informational. Model, file, target, metadata, pool and metric checks are unchanged.',
        'catalog_items': len(gold['catalog']), 'metadata_items_reconstructed': len(gold['metadata']),
        'full_catalog_top100_rankings_checked': sum(row['full_catalog_users_checked'] for row in tested),
        'runs': tested, 'checks': ['all_file_model_source_hashes', 'train_only_metadata_full_archive',
            'all_union_user_full_catalog_top100_scores', 'all_validation_grid_greedy_replays',
            'baseline_valid_test_original_identity', 'all_per_user_accuracy_diversity_and_confidence_intervals',
            'validation_only_constrained_selection', 'selected_test_only_no_test_grid',
            'paired_intervals_seed_identity', 'all_aggregate_means_and_sample_standard_deviations', 'fixed_first_three_examples']}
    if output_path:
        Path(output_path).write_text(json.dumps(proof, ensure_ascii=False, indent=2), encoding='utf8')
    return proof


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--study-id', required=True)
    parser.add_argument('--database', type=Path, default=ROOT/'backend/data/pulselens.db')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.study_id, args.database, args.output), ensure_ascii=False, indent=2))
