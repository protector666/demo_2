"""Read-only independent matched-support study audit (stdlib + NumPy only)."""
import argparse
import csv
import hashlib
import json
import math
import re
import sqlite3
import statistics
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
VERSION = 'v2-94db86a7e0a9738b389eb196'
SNAPSHOT = 'b8dd294ee985bbc6e28efc109d401b20a040f13a57bae0655892666e9fe9fb3a'
SEEDS = [42, 7, 2026]
BEHAVIORS = ['liked', 'commented', 'shared', 'followed', 'collected']
GRID = [{'factors': factors, 'regularization': regularization}
        for factors in (16, 32) for regularization in (.002, .02)]


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def close(left, right):
    assert math.isclose(left, right, rel_tol=1e-12, abs_tol=1e-15), (left, right)


def interval(values, samples):
    values = np.asarray(values, dtype=float)
    indices = np.random.default_rng(1729).integers(len(values), size=(samples, len(values)))
    return np.quantile(values[indices].mean(axis=1), [.025, .975])


def positive(row, behavior):
    return (json.loads(row['known_fields']).get(behavior) is True
            and row[behavior].strip().lower() in {'true', '1', '1.0', 'yes'})


def pairs(rows, mask):
    return {(row['user_id'], row['video_id']) for row, yes in zip(rows, mask) if yes}


def label_evidence(train, mask, *, full_sort=False):
    labels = [[row['user_id'], row['video_id'], float(row['event_time']), bool(yes)]
              for row, yes in zip(train, mask)]
    labels = sorted(labels) if full_sort else sorted(labels, key=lambda row: (row[0], row[1], row[2]))
    selected = pairs(train, mask)
    return {'events': int(sum(mask)), 'pairs': len(selected),
            'label_sha256': digest(labels), 'pair_sha256': digest([list(pair) for pair in sorted(selected)])}


def matched_gold(gold, variant, seed):
    target = variant.removeprefix('matched_')
    pool = 'raw' if target == 'duration' else 'multi'
    mandatory_mask = gold['actions']['liked'] if target == 'duration' else gold['known']
    train = gold['train']
    target_pairs = pairs(train, gold['masks'][target])
    pool_pairs = pairs(train, gold['masks'][pool])
    mandatory_pairs = pairs(train, mandatory_mask)
    assert mandatory_pairs <= target_pairs <= pool_pairs
    counts = {name: Counter(user for user, _ in values) for name, values in
              [('target', target_pairs), ('pool', pool_pairs), ('mandatory', mandatory_pairs)]}
    eligible = defaultdict(list)
    for user, item in pool_pairs - mandatory_pairs:
        eligible[user].append(item)
    selected = set(mandatory_pairs)
    salt = f'per-user-pair-matched-control-v1/{variant}'
    users = sorted(gold['seen'])
    for user in users:
        need = counts['target'][user] - counts['mandatory'][user]
        order = sorted(eligible[user], key=lambda item: (digest([salt, seed, user, item]), item))
        assert 0 <= need <= len(order)
        selected.update((user, item) for item in order[:need])
    mask = np.array([bool(yes) and (row['user_id'], row['video_id']) in selected
                     for row, yes in zip(train, gold['masks'][pool])])
    counts['selected'] = Counter(user for user, _ in selected)
    assert counts['target'] == counts['selected'] and mandatory_pairs <= selected
    count_rows = [[user, counts['target'][user], counts['selected'][user],
                   counts['pool'][user], counts['mandatory'][user]] for user in users]
    return {'mask': mask, 'selected': selected, 'target': target_pairs, 'pool': pool_pairs,
            'mandatory': mandatory_pairs, 'counts': counts, 'count_rows': count_rows,
            'users': users, 'salt': salt, 'pool_variant': pool,
            **label_evidence(train, mask, full_sort=True)}


def verify_selection(folder, evidence, expected, gold, variant, seed):
    assert evidence['variant'] == variant and evidence['selection_seed'] == evidence['training_seed'] == seed
    assert evidence['selection_salt'] == expected['salt']
    assert evidence['per_user_counts_match'] and evidence['mandatory_pairs_retained']
    assert evidence['evaluation_targets_unchanged'] and evidence['no_dislike_filter']
    for key, value in [('selected_positive_events', expected['events']), ('selected_positive_pairs', expected['pairs']),
                       ('train_label_sha256', expected['label_sha256']), ('train_pair_sha256', expected['pair_sha256']),
                       ('mandatory_pair_sha256', digest([list(pair) for pair in sorted(expected['mandatory'])])),
                       ('per_user_count_sha256', digest(expected['count_rows'])),
                       ('target_overlap_pairs', len(expected['selected'] & expected['target']))]:
        assert evidence[key] == value, (variant, seed, key, evidence[key], value)
    for scope in ('target', 'pool'):
        arm = variant.removeprefix('matched_') if scope == 'target' else expected['pool_variant']
        labels = label_evidence(gold['train'], gold['masks'][arm])
        assert evidence[f'{scope}_train_pair_sha256'] == labels['pair_sha256']
        assert evidence[f'{scope}_train_label_sha256'] == labels['label_sha256']
        assert evidence[f'{scope}_positive_events'] == labels['events']
        assert evidence[f'{scope}_positive_pairs'] == labels['pairs']
    with np.load(folder/'selection.npz', allow_pickle=False) as archive:
        assert str(archive['schema']) == 'per-user-pair-matched-control-v1'
        assert str(archive['variant']) == variant and int(archive['selection_seed']) == seed
        assert str(archive['selection_salt']) == expected['salt']
        assert list(map(str, archive['users'])) == expected['users']
        for name in ('target', 'selected', 'pool', 'mandatory'):
            assert list(map(int, archive[f'{name}_pair_counts'])) == [expected['counts'][name][user] for user in expected['users']]
        for name in ('selected', 'target', 'mandatory'):
            saved_pairs = list(zip(map(str, archive[f'{name}_users']), map(str, archive[f'{name}_items'])))
            assert saved_pairs == sorted(expected[name])
        for key in ('train_label_sha256', 'train_pair_sha256', 'target_train_pair_sha256',
                    'pool_train_pair_sha256', 'mandatory_pair_sha256', 'per_user_count_sha256'):
            assert str(archive[key]) == evidence[key]


def verify_calibration(folder, gold):
    with np.load(folder/'calibration.npz', allow_pickle=False) as archive:
        assert int(archive['fit_rows']) == len(gold['train']) and int(archive['min_bin_support']) == 100
        assert np.allclose(archive['duration_quantiles'], gold['quantiles'], rtol=0, atol=1e-12)
        assert np.allclose(archive['duration_inner_edges'], gold['edges'], rtol=0, atol=1e-12)
        assert np.allclose(np.repeat(archive['global_ratio_values'], archive['global_ratio_counts']),
                           np.sort(gold['ratio']), rtol=0, atol=1e-15)
        for group, reference in enumerate(gold['references']):
            actual = np.repeat(archive[f'bin_{group}_ratio_values'], archive[f'bin_{group}_ratio_counts'])
            assert len(actual) == len(reference) and np.allclose(actual, reference, rtol=0, atol=1e-15)


def reconstruct():
    source = ROOT / 'backend/data/versions/shortvideo' / VERSION / 'data.csv'
    assert hashlib.sha256(source.read_bytes()).hexdigest() == SNAPSHOT
    with source.open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(stream))
    rows.sort(key=lambda row: (float(row['event_time']), row['user_id'], row['video_id']))
    timestamps = sorted({float(row['event_time']) for row in rows})
    valid_start, test_start = timestamps[int(len(timestamps)*.7)], timestamps[int(len(timestamps)*.85)]
    train = [row for row in rows if float(row['event_time']) < valid_start]
    duration = np.array([float(row['duration']) for row in train])
    watch = np.array([float(row['watch_time']) for row in train])
    ratio = np.minimum(watch/duration, 1.)
    quantiles = np.quantile(duration, [0, .25, .5, .75, 1])
    edges = np.unique(quantiles[1:-1])
    edges = edges[(edges > duration.min()) & (edges < duration.max())]
    groups = np.searchsorted(edges, duration, side='right')
    scores = np.zeros(len(train))
    references = []
    for group in range(len(edges)+1):
        take = groups == group
        values = np.sort(ratio[take])
        references.append(values)
        reference = values if len(values) >= 100 else np.sort(ratio)
        scores[take] = np.searchsorted(reference, ratio[take], side='right') / len(reference)
    actions = {action: np.array([positive(row, action) for row in train]) for action in BEHAVIORS}
    known = np.logical_or.reduce(list(actions.values()))
    raw = (watch > 3) | actions['liked']
    duration_mask = ((watch > 3) & (scores >= .75)) | actions['liked']
    masks = {'raw': raw, 'duration': duration_mask, 'multi': raw | known,
             'combined': duration_mask | known}
    seen = defaultdict(set)
    for row in train:
        seen[row['user_id']].add(row['video_id'])
    raw_counts = Counter(user for user, _ in pairs(train, raw))
    catalog = tuple(sorted({row['video_id'] for row in train}))
    catalog_set = set(catalog)
    targets = {}
    for split in ('valid', 'test'):
        chosen = defaultdict(dict)
        for row in rows:
            time = float(row['event_time'])
            if not (valid_start <= time < test_start if split == 'valid' else time >= test_start):
                continue
            user, item = row['user_id'], row['video_id']
            if (float(row['watch_time']) > 3 or positive(row, 'liked')) and raw_counts[user] >= 2:
                if item in catalog_set and item not in seen[user]:
                    chosen[user].setdefault(item, time)
        targets[split] = dict(chosen)
    return {'train': train, 'masks': masks, 'actions': actions, 'known': known,
            'seen': seen, 'catalog': catalog, 'targets': targets,
            'valid_start': valid_start, 'test_start': test_start, 'references': references,
            'ratio': ratio, 'quantiles': quantiles, 'edges': edges}


def verify_metrics(package, gold, top_k, fingerprint, artifact):
    protocol = package['evaluation']['protocol']
    assert protocol['fingerprint'] == fingerprint
    without_fingerprint = {key: value for key, value in protocol.items() if key != 'fingerprint'}
    assert digest(without_fingerprint) == fingerprint
    assert protocol['source']['snapshot_sha256'] == SNAPSHOT
    assert protocol['source']['source_quality']['upstream_verified'] is False
    assert protocol['split']['valid_start'] == gold['valid_start']
    assert protocol['split']['test_start'] == gold['test_start']
    assert protocol['candidate_sha256'] == digest(gold['catalog'])
    for split in ('valid', 'test'):
        targets = gold['targets'][split]
        assert protocol['target_user_sha256'][split] == digest(targets)
        result = package['evaluation']['validation' if split == 'valid' else split]
        by_user = {row['user_id']: row for row in result['per_user']}
        assert len(by_user) == len(result['per_user']) == len(targets)
        assert set(by_user) == set(targets)
        covered = set()
        for user, row in by_user.items():
            assert row['target_ids'] == sorted(targets[user])
            assert row['target_times'] == targets[user]
            ranking = row['ranking']
            assert len(ranking) == len(set(ranking)) == min(top_k, len(gold['catalog'])-len(gold['seen'][user]))
            assert set(ranking) <= set(gold['catalog']) and not set(ranking) & gold['seen'][user]
            hits = sum(item in targets[user] for item in ranking)
            ideal = sum(1/math.log2(i+2) for i in range(min(top_k, len(targets[user]))))
            dcg = sum(1/math.log2(i+2) for i, item in enumerate(ranking) if item in targets[user])
            assert row['hit_count'] == hits and row['target_count'] == len(targets[user])
            close(row['recall'], hits/len(targets[user]))
            close(row['ndcg'], dcg/ideal)
            covered.update(ranking)
        for metric in ('recall', 'ndcg'):
            values = [by_user[user][metric] for user in sorted(by_user)]
            close(result['metrics'][metric], statistics.fmean(values))
            assert np.allclose(result['metrics']['ci95'][metric], interval(values, 1000), rtol=0, atol=1e-15)
        close(result['metrics']['coverage'], len(covered)/len(gold['catalog']))
    with np.load(artifact/'model.npz', allow_pickle=False) as model:
        users = {str(user): i for i, user in enumerate(model['users'])}
        items = tuple(map(str, model['items']))
        assert items == gold['catalog'] and set(users) == set(gold['seen'])
        test_rows = package['evaluation']['test']['per_user']
        for row in test_rows[::max(1, len(test_rows)//20)][:20]:
            scores = np.sum(model['item_factors'] * model['user_factors'][users[row['user_id']]], axis=1) + model['item_bias']
            eligible = [i for i, item in enumerate(items) if item not in gold['seen'][row['user_id']]]
            ranked = sorted(eligible, key=lambda i: (-float(scores[i]), items[i]))[:top_k]
            assert [items[i] for i in ranked] == row['ranking']


def verify_package(experiment_id, expected_sha, record, gold, top_k, fingerprint):
    assert re.fullmatch('[a-f0-9]{32}', experiment_id)
    folder = ROOT / 'backend/data/experiments' / experiment_id
    data = (folder/'artifact.json').read_bytes()
    package = json.loads(data)
    assert hashlib.sha256(data).hexdigest() == expected_sha == record['artifact']['sha256']
    assert package['experiment']['config'] == {key: value for key, value in record.items() if key != 'artifact'}
    assert package['experiment']['id'] == experiment_id
    assert record['protocol_fingerprint'] == fingerprint and record['snapshot_sha256'] == SNAPSHOT
    for source in package['environment']['source_files'].values():
        assert hashlib.sha256(source['text'].encode()).hexdigest() == source['sha256']
    for entry in package['files']:
        assert re.fullmatch(r'[a-zA-Z0-9_-]+\.npz', entry['name'])
        blob = (folder/entry['name']).read_bytes()
        assert len(blob) == entry['bytes'] and hashlib.sha256(blob).hexdigest() == entry['sha256']
    selection = record['training']['selection']
    assert selection['search_configs'] == GRID and selection['epoch_checkpoints'] == [10, 30]
    assert selection['test_used_for_selection'] is False and len(selection['trials']) == 8
    verify_metrics(package, gold, top_k, fingerprint, folder)
    return package, folder


def audit(study_id, database, output_path=None):
    assert re.fullmatch('[a-f0-9]{32}', study_id)
    data = (ROOT/'backend/data/studies'/study_id/'study.json').read_bytes()
    study = json.loads(data)
    with sqlite3.connect(Path(database).resolve().as_uri()+'?mode=ro', uri=True) as db:
        manifest_sha = db.execute('select manifest_sha256 from research_study where id=?', (study_id,)).fetchone()[0]
        parent_sha = db.execute('select manifest_sha256 from research_study where id=?', (study['parent_study']['id'],)).fetchone()[0]
        records = {row[0]: json.loads(row[1]) for row in db.execute('select id,config from model_experiment')}
    assert hashlib.sha256(data).hexdigest() == manifest_sha
    assert study['schema'] == 'matched-support-v1' and study['id'] == study_id
    assert study['dataset_version'] == VERSION and study['snapshot_sha256'] == SNAPSHOT
    assert study['seeds'] == SEEDS and study['top_k'] == 10
    assert study['protocol']['fingerprint'] == study['protocol_fingerprint']
    assert digest({key: value for key, value in study['protocol'].items() if key != 'fingerprint'}) == study['protocol_fingerprint']
    assert study['direction'] == 'target minus matched control'
    assert study['sampling']['test_used_for_sampling'] is False
    parent_data = (ROOT/'backend/data/studies'/study['parent_study']['id']/'study.json').read_bytes()
    assert hashlib.sha256(parent_data).hexdigest() == parent_sha == study['parent_study']['manifest_sha256']
    parent = json.loads(parent_data)
    assert parent['schema'] == 'fixed-target-ablation-v2'
    current_source_differences = set()
    def note_revision(relative, saved_sha):
        path = ROOT/relative
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != saved_sha:
            current_source_differences.add(relative)
    assembly = study['assembly_provenance']
    assert assembly['source_file'] == 'backend/app/matched_study.py'
    assert hashlib.sha256(assembly['source_text'].encode()).hexdigest() == assembly['source_sha256']
    note_revision(assembly['source_file'], assembly['source_sha256'])
    gold = reconstruct()
    assert study['counts'] == {'test_users': len(gold['targets']['test']),
                               'target_events': sum(map(len, gold['targets']['test'].values())),
                               'candidate_items': len(gold['catalog'])}
    assert [comparison['id'] for comparison in study['comparisons']] == ['duration', 'combined']
    checked = []
    for comparison in study['comparisons']:
        target_variant = comparison['id']
        control_variant = f'matched_{target_variant}'
        assert comparison['target_variant'] == target_variant and comparison['control_variant'] == control_variant
        assert [run['seed'] for run in comparison['runs']] == SEEDS
        parent_arm = next(arm for arm in parent['variants'] if arm['variant'] == target_variant)
        parent_runs = {run['seed']: run for run in parent_arm['runs']}
        target_gold = label_evidence(gold['train'], gold['masks'][target_variant])
        for run in comparison['runs']:
            seed = run['seed']
            assert run['target_experiment_id'] == parent_runs[seed]['experiment_id']
            assert run['target_artifact_sha256'] == parent_runs[seed]['artifact_sha256']
            expected = matched_gold(gold, control_variant, seed)
            packages = {}
            for role, variant in [('target', target_variant), ('control', control_variant)]:
                experiment_id = run[f'{role}_experiment_id']
                config = records[experiment_id]
                assert config['seed'] == seed and config['ablation_variant'] == variant
                if role == 'control':
                    assert config['matched_variant'] == variant
                package, folder = verify_package(experiment_id, run[f'{role}_artifact_sha256'], config,
                                                  gold, study['top_k'], study['protocol_fingerprint'])
                for relative, saved_source in package['environment']['source_files'].items():
                    note_revision(relative, saved_source['sha256'])
                assert package['experiment']['metrics'] == run[f'{role}_metrics']
                packages[role] = package
                training = config['training']
                evidence = training['ablation'] if role == 'target' else training['matched']
                assert run[f'{role}_training'] == evidence
                assert run[f'{role}_selected'] == training['selection']['selected']
                verify_calibration(folder, gold)
                label_gold = target_gold if role == 'target' else expected
                for key, value in [('selected_positive_events', label_gold['events']),
                                   ('selected_positive_pairs', label_gold['pairs']),
                                   ('train_label_sha256', label_gold['label_sha256']),
                                   ('train_pair_sha256', label_gold['pair_sha256'])]:
                    assert evidence[key] == value
                actual_pairs = expected['target'] if role == 'target' else expected['selected']
                optimizable = sum(len(gold['seen'][user]) < len(gold['catalog']) for user, _ in actual_pairs)
                assert training['training_positive_pairs'] == optimizable
                close(evidence['optimizer_triplet_updates'], optimizable*training['selection']['selected']['epochs'])
                selected = training['selection']['selected']
                key = lambda index_trial: (index_trial[1]['validation_metrics']['ndcg'], index_trial[1]['validation_metrics']['recall'],
                    -index_trial[1]['config']['factors'], -index_trial[1]['config']['epochs'],
                    -index_trial[1]['config']['regularization'], -(index_trial[0]//2))
                best = max(enumerate(training['selection']['trials']), key=key)[1]
                assert selected == best['config']
                if role == 'control':
                    verify_selection(folder, evidence, expected, gold, control_variant, seed)
                    assert evidence['optimizable_positive_pairs'] == optimizable
                checked.append({'role': role, 'variant': variant, 'seed': seed, 'id': experiment_id,
                                'events': label_gold['events'], 'pairs': label_gold['pairs'],
                                'selected_epochs': selected['epochs'], 'optimizer_triplet_updates': evidence['optimizer_triplet_updates']})
            support = run['support']
            assert support['target_pairs'] == support['control_pairs'] == expected['pairs']
            assert support['per_user_counts_match'] and support['mandatory_pairs_retained']
            paired = run['paired']
            assert paired['seed'] == paired['training_seed'] == seed and paired['bootstrap_seed'] == 1729
            assert paired['direction'] == 'right minus left' and paired['bootstrap_samples'] == 2000
            assert paired['paired_users'] == len(gold['targets']['test'])
            by_user = {role: {row['user_id']: row for row in package['evaluation']['test']['per_user']}
                       for role, package in packages.items()}
            for metric in ('recall', 'ndcg'):
                values = [by_user['target'][user][metric]-by_user['control'][user][metric]
                          for user in sorted(gold['targets']['test'])]
                saved = paired['metrics'][metric]
                close(saved['difference'], statistics.fmean(values))
                bounds = interval(values, 2000)
                assert np.allclose([saved['ci_lower'], saved['ci_upper']], bounds, rtol=0, atol=1e-15)
                assert saved['interval_excludes_zero'] == bool(bounds[0] > 0 or bounds[1] < 0)
        for role in ('target', 'control'):
            for metric in ('recall', 'ndcg', 'coverage'):
                values = [run[f'{role}_metrics'][metric] for run in comparison['runs']]
                close(comparison['aggregate'][role][metric]['mean'], statistics.fmean(values))
                close(comparison['aggregate'][role][metric]['std'], statistics.stdev(values))
    output = {'status': 'passed', 'study_id': study_id, 'manifest_sha256': manifest_sha,
              'parent_study': study['parent_study'], 'protocol_fingerprint': study['protocol_fingerprint'],
              'verifier_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              'assembly_source_sha256': assembly['source_sha256'], 'train_rows': len(gold['train']),
              'saved_source_files_different_from_current_release': sorted(current_source_differences),
              'historical_source_policy': 'Archived source text/SHA remains exact; current-release revisions are informational. Model, file, target, label and metric checks are unchanged.',
              'experiments_checked': checked,
              'checks': ['independent chronological split and fixed valid/test target identities',
                         'all per-user quota/mandatory/pool sets and deterministic SHA256 selections',
                         'all train label/pair/count hashes and full selection NPZ',
                         'all training-only calibration distributions', 'all model/artifact/source hashes',
                         'all valid/test per-user metrics and user bootstrap intervals',
                         '20 full-catalog factor rankings per model', 'validation-only selected config',
                         'all seed means/sample standard deviations and paired differences/intervals'],
              'numeric_policy': 'calibration reference atol1e-15 for stdlib/pandas decimal decoding; labels, pair sets, counts and hashes exact'}
    destination = Path(output_path) if output_path else ROOT/'docs/matched-independent-verification.json'
    destination.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding='utf8')
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--study-id', required=True)
    parser.add_argument('--database', type=Path, default=ROOT/'.runtime/matched-qa.sqlite')
    parser.add_argument('--output', type=Path)
    arguments = parser.parse_args()
    audit(arguments.study_id, arguments.database, arguments.output)
