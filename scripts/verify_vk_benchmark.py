"""Read-only independent VK reconstruction: no application/model imports.

Uses CSV + SQLite and literal protocol rules, a separate sorted-list ranker,
and explicit metric/bootstrap calculations. Never submits a training job.
"""
import argparse
import csv
import hashlib
import json
import math
import re
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def connection(path):
    return sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True)


def interval(values, samples):
    random = np.random.default_rng(1729)
    means = []
    values = np.array(values, dtype=float)
    for offset in range(0, samples, 100):
        indices = random.integers(0, len(values), size=(min(100, samples-offset), len(values)))
        means.extend(values[indices].mean(axis=1))
    return [float(value) for value in np.quantile(means, [.025, .975])]


def verify(study_id=None):
    with connection(ROOT/'backend/data/pulselens.db') as conn:
        found = conn.execute("SELECT id,manifest_sha256,summary FROM research_study WHERE dataset_id='vk_lsvd' ORDER BY created_at DESC").fetchall()
    found = [row for row in found if json.loads(row[2]).get('schema') == 'vk-official-benchmark-v1' and (study_id is None or row[0] == study_id)]
    require(bool(found), 'No registered VK benchmark')
    study_id, manifest_sha, saved_summary = found[0]
    require(re.fullmatch('[a-f0-9]{32}', study_id), 'Invalid study ID')
    folder = ROOT/'backend/data/studies'/study_id
    require(sha(folder/'study.json') == manifest_sha, 'Registered manifest SHA differs')
    manifest = json.loads((folder/'study.json').read_bytes())
    require(all(manifest[key] == value for key, value in json.loads(saved_summary).items()), 'Published summary differs')
    for entry in manifest['files']:
        require('/' not in entry['name'] and '\\' not in entry['name'] and entry['name'] not in ['.', '..'], 'Unsafe member')
        path = folder/entry['name']
        require(path.stat().st_size == entry['bytes'] and sha(path) == entry['sha256'], 'Artifact SHA differs')
    protocol = json.loads((folder/'protocol.json').read_bytes())
    evidence = json.loads((folder/'evaluation.json').read_bytes())
    require(evidence['protocol'] == protocol, 'Evidence protocol differs')
    without_fp = {key: value for key, value in protocol.items() if key != 'fingerprint'}
    require(digest(without_fp) == protocol['fingerprint'] == manifest['protocol_fingerprint'], 'Protocol fingerprint differs')
    require(protocol['split']['method'] == 'official_week_files' and protocol['split']['train_weeks'] == list(range(25))
        and protocol['split']['valid_weeks'] == [25] and protocol['split']['test_weeks'] == [26]
        and protocol['split']['exact_timestamps'] is False and protocol['top_k'] == 10, 'Wrong official split')
    source = ROOT/'backend/data/versions/vk_lsvd'/manifest['dataset_version']/'data.csv'
    require(sha(source) == manifest['snapshot_sha256'], 'Source snapshot SHA differs')
    seen, positives, item_users = defaultdict(set), defaultdict(set), defaultdict(set)
    parts, coordinates = {'train': [], 'valid': [], 'test': []}, set()
    with source.open(encoding='utf8', newline='') as stream:
        for row in csv.DictReader(stream):
            require(row['event_time'] == '', 'Exact timestamp was invented')
            locator = json.loads(row['source_row_ids'])[0]
            week, number = locator['week'], locator['row']
            split = 'train' if week < 25 else 'validation' if week == 25 else 'test'
            expected_file = f'subsamples/ur0.01_ir0.01/{split}/week_{week:02d}.parquet'
            require(locator['dataset'] == 'vk_lsvd' and locator['split'] == split and locator['file'] == expected_file
                and row['period'] == f'week_{week:02d}' and type(number) is int and number >= 0, 'Invalid source coordinate')
            coordinate = (expected_file, number)
            require(coordinate not in coordinates, 'Repeated source row')
            coordinates.add(coordinate)
            known = json.loads(row['known_fields'])
            positive = float(row['watch_time']) > 3 or (known.get('liked') is True and row['liked'] == 'True')
            entry = {'user': row['user_id'], 'item': row['video_id'], 'positive': positive,
                'source': {'week': week, 'file': expected_file, 'row': number}}
            parts['valid' if split == 'validation' else split].append(entry)
            if split == 'train':
                seen[entry['user']].add(entry['item'])
                if positive:
                    positives[entry['user']].add(entry['item'])
                    item_users[entry['item']].add(entry['user'])
    catalog = sorted({item for values in seen.values() for item in values})
    catalog_set = set(catalog)
    warm = {user for user, items in positives.items() if len(items) >= 2}
    targets, target_sources, counts = {}, {}, {'train_rows': len(parts['train']), 'train_users': len(seen),
        'warm_users': len(warm), 'candidate_items': len(catalog)}
    for split in ['valid', 'test']:
        picked = defaultdict(dict)
        c = Counter({key: 0 for key in ['cold_user_events', 'new_user_events', 'insufficient_history_events',
            'cold_item_events', 'seen_target_events', 'duplicate_target_events', 'target_events']})
        holdout = parts[split]
        for row in sorted(holdout, key=lambda value: (value['source']['week'], value['source']['row'], value['user'], value['item'])):
            if not row['positive']: continue
            user, item = row['user'], row['item']
            if user not in warm:
                c['cold_user_events'] += 1
                c['new_user_events' if user not in seen else 'insufficient_history_events'] += 1
            elif item not in catalog_set: c['cold_item_events'] += 1
            elif item in seen[user]: c['seen_target_events'] += 1
            elif item in picked[user]: c['duplicate_target_events'] += 1
            else:
                picked[user][item] = row['source']; c['target_events'] += 1
        targets[split] = {user: sorted(values) for user, values in sorted(picked.items())}
        target_sources[split] = {user: {item: picked[user][item] for item in values} for user, values in targets[split].items()}
        counts[split] = {**dict(c), 'total_events': len(holdout), 'positive_events': sum(row['positive'] for row in holdout),
            'total_users': len({row['user'] for row in holdout}), 'evaluated_users': len(picked),
            'target_items': len({item for values in picked.values() for item in values}),
            'all_cold_item_events': sum(row['item'] not in catalog_set for row in holdout),
            'all_non_warm_users': len({row['user'] for row in holdout if row['user'] not in warm})}
    require(counts == protocol['counts'] == manifest['counts'], 'Independent exclusion counts differ')
    require(digest(catalog) == protocol['candidate_sha256'] and {key: digest(value) for key, value in target_sources.items()} == protocol['target_sha256'], 'Independent catalog/targets fingerprint differs')
    support = {item: len(item_users[item]) for item in catalog}
    popularity = sorted(catalog, key=lambda item: (-support[item], item))
    cache = {}
    def neighbors(item):
        if item not in cache:
            co = Counter(candidate for user in sorted(item_users[item]) for candidate in positives[user] if candidate != item)
            cache[item] = sorted([(candidate, count/math.sqrt(len(item_users[item])*len(item_users[candidate]))) for candidate, count in co.items()], key=lambda value: (-value[1], value[0]))[:100]
        return cache[item]
    def ranking(user, model, n):
        scores = defaultdict(float)
        if model == 'itemknn':
            for item in sorted(positives[user]):
                for candidate, value in neighbors(item)[:n]:
                    if candidate not in seen[user]: scores[candidate] += value
        result = sorted(scores, key=lambda item: (-scores[item], -support[item], item))[:10]
        for item in popularity:
            if len(result) >= 10: break
            if item not in seen[user] and item not in result: result.append(item)
        return result
    max_error, rankings_checked = 0., 0
    reconstructed = {}
    def close(actual, expected, label):
        nonlocal max_error
        error = abs(float(actual)-float(expected));max_error=max(max_error,error)
        require(error <= 1e-14, 'Independent numeric mismatch: '+label)
    selected = manifest['selection']['neighbors']
    combinations = [('popularity-valid','valid','popularity',50), *[(f'itemknn-{n}-valid','valid','itemknn',n) for n in [20,50,100]],
        ('popularity-test','test','popularity',50), ('itemknn-test','test','itemknn',selected)]
    require(set(evidence['evaluations']) == {row[0] for row in combinations}, 'Missing validation/test evaluations')
    for name, split, model, n in combinations:
        saved = evidence['evaluations'][name]
        require([row['user_id'] for row in saved['per_user']] == sorted(targets[split]), 'Different evaluated users')
        numbers, covered = [], set()
        for row in saved['per_user']:
            user = row['user_id']; items = ranking(user, model, n); target = targets[split][user]
            require(items == row['ranking'] and target == row['target_ids'] and row['target_sources'] == target_sources[split][user], 'Independent full ranking or target source differs')
            hit = sum(item in target for item in items)
            ndcg = sum(1/math.log2(i+2) for i,item in enumerate(items) if item in target)/sum(1/math.log2(i+2) for i in range(min(10,len(target))))
            require(row['hit_count'] == hit and row['target_count'] == len(target), 'Wrong hit/target counts')
            recall = hit/len(target);close(row['recall'],recall,'per-user recall');close(row['ndcg'],ndcg,'per-user NDCG')
            numbers.append({'recall':recall,'ndcg':ndcg});covered.update(items);rankings_checked+=1
        reconstructed[name] = numbers
        for metric in ['recall','ndcg']:
            values = [row[metric] for row in numbers]
            close(saved['metrics'][metric], sum(values)/len(values), name+metric)
            for actual, expected in zip(saved['metrics']['ci95'][metric], interval(values,1000)): close(actual,expected,'bootstrap CI')
        close(saved['metrics']['coverage'],len(covered)/len(catalog),'coverage')
    chosen = min([20,50,100],key=lambda n:(-evidence['evaluations'][f'itemknn-{n}-valid']['metrics']['ndcg'],n))
    require(selected == chosen and manifest['selection']['test_used_for_selection'] is False, 'Wrong validation selection')
    for metric in ['recall','ndcg']:
        differences = [right[metric]-left[metric] for left,right in zip(reconstructed['popularity-test'],reconstructed['itemknn-test'])]
        value = manifest['paired']['metrics'][metric]
        close(value['difference'],sum(differences)/len(differences),'paired mean')
        for actual, expected in zip([value['ci_lower'],value['ci_upper']],interval(differences,2000)): close(actual,expected,'paired CI')
    freeze = json.loads((ROOT/'.runtime/vk-benchmark-source-freeze.json').read_bytes())
    require(manifest['recipe']['source_sha256'] == {Path(name).name:value for name,value in freeze['source_sha256'].items()}, 'Executed source differs from pre-run freeze')
    require(all(sha(ROOT/name) == value for name,value in freeze['source_sha256'].items()), 'Frozen math changed after fitting')
    with connection(ROOT/'.runtime/pre-vk-benchmark.sqlite') as old, connection(ROOT/'backend/data/pulselens.db') as new:
        for table in ['dataset_info','behavior_log','dataset_version','model_experiment','report_record']:
            require(old.execute(f'SELECT * FROM {table} ORDER BY 1').fetchall() == new.execute(f'SELECT * FROM {table} ORDER BY 1').fetchall(), 'Old table changed: '+table)
        for row in old.execute('SELECT * FROM research_study'):
            require(new.execute('SELECT * FROM research_study WHERE id=?',(row[0],)).fetchone() == row, 'Old study changed')
    return {'schema':'pulselens-vk-benchmark-independent-v1','status':'passed','checked_at':datetime.now(timezone.utc).isoformat(),
        'study_id':study_id,'manifest_sha256':manifest_sha,'protocol_fingerprint':manifest['protocol_fingerprint'],
        'snapshot_sha256':manifest['snapshot_sha256'],'recipe_fingerprint':manifest['recipe_fingerprint'],
        'counts':counts,'rankings_checked':rankings_checked,'validation_grid':[20,50,100],'selected_neighbors':selected,
        'max_numeric_error':max_error,'numeric_tolerance':1e-14,'rankings_targets_hashes_exact':True,
        'old_source_experiments_and_studies_unchanged':True,'application_imports':False,'submitted_training_jobs':0,
        'verifier_sha256':sha(Path(__file__))}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--study-id')
    parser.add_argument('--output',type=Path,default=ROOT/'docs/vk-benchmark-independent-verification.json')
    args = parser.parse_args(argv)
    path = args.output.resolve()
    require(path.is_relative_to(ROOT) and path.suffix == '.json' and not path.exists(), 'Output must be a new project JSON proof')
    result = verify(args.study_id)
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x',encoding='utf8') as stream: json.dump(result,stream,ensure_ascii=False,indent=2)
    print(json.dumps({key:result[key] for key in ['status','study_id','rankings_checked','selected_neighbors','max_numeric_error']}))


if __name__ == '__main__':main()
