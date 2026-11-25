"""Validation-selected reranking of archived raw BPR models, without training."""
from __future__ import annotations

import copy
import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT/'backend'):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from research.diversity import (LAMBDAS, POOL_SIZE, RETENTION, FrozenBPR, enrich_diversity,
                                fit_metadata, pool_archive, rerank)


class PoolRanker:
    def __init__(self, pools, metadata, weight, cancel_check=None):
        self.pools, self.metadata, self.weight, self.cancel_check = pools, metadata, weight, cancel_check

    def rank(self, user, top_k):
        return rerank(self.pools[str(user)], self.metadata, self.weight, top_k, self.cancel_check)


def _close(actual, expected, label):
    if actual is None or expected is None:
        if actual is not expected:
            raise ValueError(f'Archived BPR {label} does not replay')
    elif not math.isclose(actual, expected, rel_tol=1e-12, abs_tol=1e-15):
        raise ValueError(f'Archived BPR {label} does not replay')


def verify_baseline(plan, pools, saved, split):
    """Verify historic targets, Top-K and all metrics before selecting rerank weight.

    This is a verification of existing evidence, not a search over test scores.
    The unchanged shared evaluator is used only for nonzero validation weights
    and the one finally selected test configuration.
    """
    from app.evaluation import bootstrap_interval
    if (saved.get('protocol_fingerprint') != plan.fingerprint or saved.get('split') != split
        or saved.get('top_k') != plan.protocol['top_k']
        or [row['user_id'] for row in saved.get('per_user', [])] != plan.users[split]):
        raise ValueError('Archived BPR evaluation protocol/users differ from the frozen plan')
    covered = set()
    for row in saved['per_user']:
        user = row['user_id']
        ranking = pools[user][:plan.protocol['top_k']]
        targets = list(plan.targets[split][user])
        if (row['ranking'] != ranking or row['target_ids'] != targets
            or row.get('target_times') != plan.target_times[split][user]
            or row.get('target_count') != len(targets)):
            raise ValueError('Archived BPR Top-K or target identities do not replay exactly')
        relevant = set(targets)
        hits = sum(item in relevant for item in ranking)
        dcg = sum(1/math.log2(index+2) for index, item in enumerate(ranking) if item in relevant)
        ideal = sum(1/math.log2(index+2) for index in range(min(len(targets), plan.protocol['top_k'])))
        if row['hit_count'] != hits:
            raise ValueError('Archived BPR hit counts do not replay')
        _close(row['recall'], hits/len(targets), 'per-user recall')
        _close(row['ndcg'], dcg/ideal, 'per-user NDCG')
        covered.update(ranking)
    for metric in ('recall', 'ndcg'):
        values = [row[metric] for row in saved['per_user']]
        _close(saved['metrics'][metric], float(np.mean(values)), f'macro {metric}')
        ci = bootstrap_interval(values, saved['confidence_interval_samples'])
        for actual, expected in zip(saved['metrics']['ci95'][metric], ci):
            _close(actual, expected, f'{metric} interval')
    _close(saved['metrics']['coverage'], len(covered)/len(plan.catalog), 'catalog coverage')
    return copy.deepcopy(saved)


def select_weight(curve, baseline_ndcg, retention=RETENTION):
    """Fixed validation-only budget; objective ties choose the smaller weight."""
    minimum = retention*baseline_ndcg
    for entry in curve:
        entry['feasible'] = entry['metrics']['ndcg']+1e-15 >= minimum
        entry['selected'] = False
    feasible = [entry for entry in curve if entry['feasible']]
    if not feasible:
        raise ValueError('No validation-feasible reranker, including the unchanged baseline')
    selected = min(feasible, key=lambda entry: (-entry['diversity']['objective'], entry['lambda']))
    selected['selected'] = True
    return selected['lambda']


def _example_item(item, metadata, targets):
    record = metadata.records[item]
    return {'video_id': item, 'root_ids': list(record['root_ids']), 'author_id': record['author_id'],
            'author_status': record['author_status'], 'relevant': item in targets}


def execute_diversity(frame, dataset, baseline_package, model_path, seed, cancel_check=None, *,
                      pool_size=POOL_SIZE, lambdas=LAMBDAS, retention=RETENTION,
                      base_artifact_sha256=None, progress=None):
    """Read one archived model and return study-run evidence; never persist/train."""
    from app.evaluation import evaluate_rankings, paired_comparison, prepare_protocol
    if cancel_check:
        cancel_check()
    model_path = Path(model_path)
    artifact_data = model_path.with_name('artifact.json').read_bytes()
    artifact_sha = hashlib.sha256(artifact_data).hexdigest()
    if ((base_artifact_sha256 is not None and artifact_sha != base_artifact_sha256)
        or json.loads(artifact_data) != baseline_package):
        raise ValueError('Passed baseline evidence does not match its immutable artifact')
    experiment = baseline_package['experiment']
    config = experiment['config']
    if (experiment['algorithm'] != 'bpr' or config.get('seed') != seed or config.get('ablation_variant')
        or config.get('snapshot_sha256') != dataset.get('snapshot_sha256')):
        raise ValueError('Diversity study requires the matching raw BPR baseline seed and snapshot')
    if (not isinstance(pool_size, int) or isinstance(pool_size, bool) or not 1 <= pool_size <= 1000
        or tuple(lambdas) != tuple(sorted(set(lambdas))) or not lambdas or lambdas[0] != 0
        or any(not math.isfinite(value) or not 0 <= value <= 1 for value in lambdas)
        or not math.isfinite(retention) or not 0 < retention <= 1):
        raise ValueError('Invalid fixed pool, lambda grid or validation retention')
    top_k = int(config['top_k'])
    if pool_size < top_k:
        raise ValueError('Rerank pool cannot be smaller than the final Top-K')
    plan = prepare_protocol(frame, dataset, top_k=top_k, seed=seed)
    if not plan.users['valid'] or not plan.users['test']:
        raise ValueError('Diversity selection requires nonempty fixed validation and test users')
    if config.get('protocol_fingerprint') != plan.fingerprint:
        raise ValueError('Baseline ranking protocol differs from the frozen current protocol')
    model_entries = [entry for entry in baseline_package.get('files', []) if entry['name'] == model_path.name]
    if (len(model_entries) != 1 or hashlib.sha256(model_path.read_bytes()).hexdigest() != model_entries[0]['sha256']
        or model_path.stat().st_size != model_entries[0]['bytes']):
        raise ValueError('Archived BPR model hash or size differs from the immutable artifact')
    metadata = fit_metadata(plan.train, plan.catalog)
    model = FrozenBPR(model_path, plan)
    pools, scores = {}, {}
    for user in sorted(set(plan.users['valid']) | set(plan.users['test'])):
        if cancel_check:
            cancel_check()
        pools[user], scores[user] = model.pool(user, pool_size)
    baseline_valid = enrich_diversity(verify_baseline(plan, pools, baseline_package['evaluation']['validation'], 'valid'), metadata)
    baseline_test = enrich_diversity(verify_baseline(plan, pools, baseline_package['evaluation']['test'], 'test'), metadata)
    curve, validation_grid = [], []
    for weight in lambdas:
        if cancel_check:
            cancel_check()
        if progress:
            progress(f'验证重排 seed={seed} / lambda={weight:g}，未用测试选择强度。')
        evidence = (baseline_valid if weight == 0 else enrich_diversity(evaluate_rankings(plan,
            PoolRanker(pools, metadata, weight, cancel_check), split='valid', cancel_check=cancel_check), metadata))
        curve.append({'lambda': float(weight), 'metrics': evidence['metrics'], 'diversity': evidence['diversity']})
        validation_grid.append({'lambda': float(weight), 'evaluation': evidence})
    selected = select_weight(curve, baseline_valid['metrics']['ndcg'], retention)
    selected_valid = next(entry['evaluation'] for entry in validation_grid if entry['lambda'] == selected)
    if cancel_check:
        cancel_check()
    selected_test = enrich_diversity(evaluate_rankings(plan, PoolRanker(pools, metadata, selected, cancel_check),
        split='test', cancel_check=cancel_check), metadata)
    paired = paired_comparison(baseline_test, selected_test)
    examples = []
    for left, right in list(zip(baseline_test['per_user'], selected_test['per_user']))[:3]:
        targets = set(left['target_ids'])
        examples.append({'user_id': left['user_id'], 'target_ids': left['target_ids'],
            'baseline': [_example_item(item, metadata, targets) for item in left['ranking']],
            'reranked': [_example_item(item, metadata, targets) for item in right['ranking']],
            'baseline_diversity': left['diversity'], 'reranked_diversity': right['diversity']})
    return {'seed': seed, 'base_experiment_id': experiment['id'], 'base_artifact_sha256': artifact_sha,
        'protocol_fingerprint': plan.fingerprint, 'selected_lambda': selected, 'metadata_summary': metadata.summary,
        'selection': {'partition': 'valid', 'test_used_for_selection': False, 'grid': list(map(float, lambdas)),
            'baseline_ndcg': baseline_valid['metrics']['ndcg'], 'minimum_ndcg': retention*baseline_valid['metrics']['ndcg'],
            'retention_ratio': retention, 'feasibility_tolerance': 1e-15,
            'objective': '0.5 category_ild + 0.5 author_unique_ratio', 'tie_break': 'lower lambda',
            'selected_lambda': selected, 'validation_users': len(plan.users['valid']),
            'baseline_replay': 'all valid/test Top-K IDs, target IDs/times, per-user metrics, macro metrics and intervals verified before selection',
            'test_guarantee': 'validation retention is not a guarantee about test accuracy'},
        'validation_curve': curve,
        'baseline_test': {'metrics': baseline_test['metrics'], 'diversity': baseline_test['diversity']},
        'reranked_test': {'metrics': selected_test['metrics'], 'diversity': selected_test['diversity']},
        'paired': paired, 'examples': examples,
        '_artifacts': {'pool.npz': pool_archive(pools, scores, plan, pool_size), 'metadata.npz': metadata.archive()},
        '_evaluation': {'baseline_valid': baseline_valid, 'baseline_test': baseline_test,
            'reranked_valid': selected_valid, 'reranked_test': selected_test, 'validation_grid': validation_grid}}
