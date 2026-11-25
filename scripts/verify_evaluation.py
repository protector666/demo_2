"""Independently reconstruct holdouts and audit saved experiment evidence."""
import argparse
import csv
import hashlib
import json
import math
import statistics
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def positive(row):
    return float(row['watch_time']) > 3 or (json.loads(row['known_fields']).get('liked') is True
        and str(row['liked']).lower() in {'true','1','1.0','yes'})


def interval(values, samples):
    generator = np.random.default_rng(1729)
    values = np.asarray(values)
    sampled = generator.integers(0, len(values), size=(samples, len(values)))
    return np.quantile(values[sampled].mean(axis=1), [.025, .975]).tolist()


def verify(base, ids):
    downloads = {}
    def fetch(path):
        with urllib.request.urlopen(base + path, timeout=120) as response:
            downloads[path] = response.read()
            return json.loads(downloads[path])
    experiments = fetch('/api/experiments?dataset_id=shortvideo')
    experiments = [entry for entry in experiments if entry['id'] in ids]
    assert {entry['id'] for entry in experiments} == set(ids)
    version = experiments[0]['config']['dataset_version']
    source = ROOT / 'backend/data/versions/shortvideo' / version / 'data.csv'
    source_sha = hashlib.sha256(source.read_bytes()).hexdigest()
    with source.open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(stream))
    rows.sort(key=lambda row: (float(row['event_time']), row['user_id'], row['video_id']))
    times = sorted({float(row['event_time']) for row in rows})
    valid_start, test_start = times[int(len(times)*.7)], times[int(len(times)*.85)]
    train = [row for row in rows if float(row['event_time']) < valid_start]
    held = {'valid':[row for row in rows if valid_start <= float(row['event_time']) < test_start],
            'test':[row for row in rows if float(row['event_time']) >= test_start]}
    catalog = {row['video_id'] for row in train}
    seen, likes = defaultdict(set), defaultdict(set)
    history, item_users = defaultdict(list), defaultdict(set)
    popularity = Counter()
    for row in train:
        user, item = row['user_id'], row['video_id']
        seen[user].add(item)
        if positive(row):
            likes[user].add(item); history[user].append(item); item_users[item].add(user); popularity[item] += 1
    warm = {user for user, items in likes.items() if len(items) >= 2}
    expected = {}
    for split, data in held.items():
        targets, diagnostics = defaultdict(dict), Counter(total_events=len(data), positive_events=0)
        for row in data:
            if not positive(row): continue
            diagnostics['positive_events'] += 1
            user, item = row['user_id'], row['video_id']
            if user not in warm:
                diagnostics['cold_user_events'] += 1
                diagnostics['new_user_events' if user not in seen else 'insufficient_history_events'] += 1
            elif item not in catalog: diagnostics['cold_item_events'] += 1
            elif item in seen[user]: diagnostics['seen_target_events'] += 1
            elif item in targets[user]: diagnostics['duplicate_target_events'] += 1
            else:
                targets[user][item] = float(row['event_time'])
                diagnostics['target_events'] += 1
        expected[split] = (targets, diagnostics)
    pop_order = sorted(catalog, key=lambda item: (-popularity[item], item))
    results, fingerprint, archived_revisions = [], None, set()
    for experiment in experiments:
        assert experiment['config']['dataset_version'] == version
        assert experiment['config']['snapshot_sha256'] == source_sha
        package = fetch(f"/api/experiments/{experiment['id']}/artifact")
        folder = ROOT / 'backend/data/experiments' / experiment['id']
        raw = (folder / 'artifact.json').read_bytes()
        assert hashlib.sha256(raw).hexdigest() == experiment['config']['artifact']['sha256']
        assert hashlib.sha256(downloads[f"/api/experiments/{experiment['id']}/artifact"]).hexdigest() == experiment['config']['artifact']['sha256']
        assert json.loads(raw) == package
        protocol = package['evaluation']['protocol']
        assert protocol['source']['snapshot_sha256'] == source_sha
        assert protocol['source']['source_quality']['upstream_verified'] is False
        assert protocol['split']['valid_start'] == valid_start and protocol['split']['test_start'] == test_start
        assert protocol['counts']['candidate_items'] == len(catalog)
        assert protocol['counts']['warm_users'] == len(warm)
        fingerprint = fingerprint or protocol['fingerprint']
        assert fingerprint == protocol['fingerprint'] == experiment['config']['protocol_fingerprint']
        for relative, code in package['environment']['source_files'].items():
            assert hashlib.sha256(code['text'].encode()).hexdigest() == code['sha256']
            current = ROOT / relative
            if not current.is_file() or hashlib.sha256(current.read_bytes()).hexdigest() != code['sha256']:
                # A later software release may legitimately differ; immutable
                # saved source remains protected by its own and the DB hash.
                archived_revisions.add(relative)
        for split in ('valid','test'):
            evaluated = package['evaluation']['validation' if split == 'valid' else 'test']
            targets, diagnostics = expected[split]
            for key, count in diagnostics.items():
                assert evaluated['diagnostics'][key] == count, (key, evaluated['diagnostics'][key], count)
            per_user = evaluated['per_user']
            assert {row['user_id'] for row in per_user} == set(targets)
            assert len(per_user) == len(targets)
            covered, recalls, ndcgs = set(), [], []
            sample_users = set(sorted(targets)[::max(1,len(targets)//5)][:5])
            for user_row in per_user:
                user, ranking = user_row['user_id'], user_row['ranking']
                assert user_row['target_ids'] == sorted(targets[user])
                assert user_row['target_times'] == targets[user]
                assert not (set(ranking) - catalog) and not (set(ranking) & seen[user])
                assert len(ranking) == len(set(ranking)) == min(evaluated['top_k'], len(catalog-seen[user]))
                hits = sum(item in targets[user] for item in ranking)
                recall = hits / len(targets[user])
                gain = sum(1/math.log2(index+2) for index,item in enumerate(ranking) if item in targets[user])
                ideal = sum(1/math.log2(index+2) for index in range(min(evaluated['top_k'],len(targets[user]))))
                assert math.isclose(user_row['recall'], recall) and math.isclose(user_row['ndcg'],gain/ideal)
                assert user_row['hit_count'] == hits and user_row['target_count'] == len(targets[user])
                if experiment['algorithm'] == 'popularity':
                    assert ranking == [item for item in pop_order if item not in seen[user]][:evaluated['top_k']]
                if experiment['algorithm'] == 'itemknn' and user in sample_users:
                    scores = Counter()
                    for item in list(dict.fromkeys(reversed(history[user])))[:50]:
                        co = Counter(candidate for neighbor in item_users[item] for candidate in likes[neighbor] if candidate != item)
                        nearest = sorted(co, key=lambda candidate: (-co[candidate]/math.sqrt(len(item_users[item])*len(item_users[candidate])),candidate))[:50]
                        for candidate in nearest:
                            if candidate not in seen[user]: scores[candidate] += co[candidate]/math.sqrt(len(item_users[item])*len(item_users[candidate]))
                    manual = sorted(catalog-seen[user], key=lambda item:(-scores[item],-popularity[item],item))[:evaluated['top_k']]
                    assert ranking == manual
                covered.update(ranking); recalls.append(recall); ndcgs.append(gain/ideal)
            for name, values in [('recall', recalls), ('ndcg', ndcgs)]:
                assert math.isclose(evaluated['metrics'][name], statistics.fmean(values))
                assert np.allclose(evaluated['metrics']['ci95'][name], interval(values,evaluated['confidence_interval_samples']),rtol=0,atol=1e-15)
            assert math.isclose(evaluated['metrics']['coverage'], len(covered)/len(catalog))
        assert experiment['metrics'] == package['evaluation']['test']['metrics']
        results.append({'id':experiment['id'],'algorithm':experiment['algorithm'],'seed':experiment['config']['seed'],'metrics':experiment['metrics']})
    result = {'status':'passed','dataset_version':version,'snapshot_sha256':source_sha,'protocol_fingerprint':fingerprint,
        'rows':len(rows),'train_rows':len(train),'valid_rows':len(held['valid']),'test_rows':len(held['test']),
        'catalog':len(catalog),'warm_users':len(warm),'test_users':len(expected['test'][0]),
        'test_targets':sum(map(len,expected['test'][0].values())), 'experiments':results,
        'saved_source_files_different_from_current_release': sorted(archived_revisions),
        'checks':['independent CSV timestamps/catalog/targets/exclusions','all per-user Recall/NDCG/coverage',
            'percentile bootstrap recomputation','all Popularity rankings','five ItemKNN users per holdout',
            'artifact and archived executable source content hashes','API equals immutable evidence','source remains unverified']}
    (ROOT/'docs/evaluation-verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base',default='http://127.0.0.1:8011')
    parser.add_argument('--experiment-ids',nargs='+',required=True)
    args = parser.parse_args()
    verify(args.base.rstrip('/'),args.experiment_ids)
