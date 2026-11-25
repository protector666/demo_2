"""Subgroup diagnostics over immutable rankings, with no model inference or tuning."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT/'backend'):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from research.robustness import (LOW_SUPPORT_USERS, SEEDS, aggregate_runs, digest, dimensions,
                                 evaluate_group, fit_grouping, memberships, ranking_metrics)


def _close(actual, expected, label):
    if not isinstance(actual, (float, int)) or isinstance(actual, bool) or not math.isfinite(actual) or not math.isclose(actual, expected, rel_tol=1e-12, abs_tol=1e-15):
        raise ValueError(f'Immutable source {label} disagrees with its saved rankings')


def _validate_saved(plan, parent_run, saved):
    catalog = set(plan.catalog)
    rows = {}
    for role in ('baseline', 'reranked'):
        evaluation = saved[f'{role}_test']
        if (evaluation.get('protocol_fingerprint') != plan.fingerprint or evaluation.get('split') != 'test'
            or evaluation.get('top_k') != plan.protocol['top_k']
            or [row['user_id'] for row in evaluation.get('per_user', [])] != plan.users['test']
            or evaluation['metrics'] != parent_run[f'{role}_test']['metrics']):
            raise ValueError('Source study protocol, users or public metrics differ from the immutable evaluation')
        rows[role] = {row['user_id']: row for row in evaluation['per_user']}
        covered = set()
        for user, row in rows[role].items():
            ranking = row['ranking']
            if (row['target_ids'] != list(plan.targets['test'][user])
                or row.get('target_times') != plan.target_times['test'][user]
                or row.get('target_count') != len(plan.targets['test'][user])
                or len(ranking) != min(plan.protocol['top_k'], len(catalog-plan.seen[user]))
                or len(set(ranking)) != len(ranking) or set(ranking)-catalog or set(ranking)&plan.seen[user]):
                raise ValueError('Source study targets or unchanged Top-K ranking constraints differ')
            computed = ranking_metrics(ranking, row['target_ids'], plan.protocol['top_k'])
            if computed['hit_count'] != row['hit_count']:
                raise ValueError('Source study hit count differs from its ranking')
            for metric in ('recall', 'ndcg'):
                _close(row[metric], computed[metric], f'per-user {metric}')
            covered.update(ranking)
        for metric in ('recall', 'ndcg'):
            _close(evaluation['metrics'][metric], sum(row[metric] for row in rows[role].values())/len(rows[role]), f'macro {metric}')
        _close(evaluation['metrics']['coverage'], len(covered)/len(catalog), 'coverage')
    return rows


def _group_summary(definition, membership, rows, plan, cancel_check):
    runs, evidence = [], []
    for seed in SEEDS:
        public, detail = evaluate_group(membership, rows[seed]['baseline'], rows[seed]['reranked'],
            plan.target_times['test'], plan.protocol['top_k'], plan.fingerprint, seed, cancel_check)
        runs.append(public); evidence.append(detail)
    target_map = {user: {item: plan.target_times['test'][user][item] for item in targets} for user, targets in sorted(membership.items())}
    summary = {**definition, 'n_users': len(membership), 'n_targets': sum(len(targets) for targets in membership.values()),
        'target_user_sha256': digest(target_map), 'low_support': len(membership) < LOW_SUPPORT_USERS,
        'support_status': 'empty' if not membership else 'small' if len(membership) < LOW_SUPPORT_USERS else 'adequate',
        'runs': runs, 'aggregate': aggregate_runs(runs)}
    return summary, {'id': definition['id'], 'runs': evidence}


def execute_robustness(frame, dataset, parent_manifest, evaluations_by_seed, cancel_check=None):
    """Compute reproducible descriptive subgroups from already-saved test lists.

    The caller must first verify the parent manifest/file SHA256. This function
    independently rechecks fixed targets, ranking constraints and accuracy data.
    It neither loads model factors nor calls a ranker, optimizer or selector.
    """
    from app.evaluation import prepare_protocol
    if cancel_check:
        cancel_check()
    if (parent_manifest.get('schema') != 'diversity-reranking-v1' or parent_manifest.get('status') != 'completed'
        or parent_manifest.get('seeds') != list(SEEDS) or [run['seed'] for run in parent_manifest.get('runs', [])] != list(SEEDS)
        or parent_manifest.get('dataset_id') != dataset['id'] or parent_manifest.get('dataset_version') != dataset['version']
        or parent_manifest.get('snapshot_sha256') != dataset.get('snapshot_sha256')):
        raise ValueError('Subgroup diagnostics require the matching completed three-seed diversity study')
    plan = prepare_protocol(frame, dataset, top_k=parent_manifest['top_k'])
    if parent_manifest.get('protocol_fingerprint') != plan.fingerprint or not plan.users['test']:
        raise ValueError('Source study must use the same nonempty frozen test protocol')
    source_counts = parent_manifest.get('counts', {})
    if (source_counts.get('test_users') != len(plan.users['test'])
        or source_counts.get('target_events') != plan.protocol['counts']['test']['target_events']
        or source_counts.get('candidate_items') != len(plan.catalog)):
        raise ValueError('Source study fixed counts disagree with the current immutable snapshot')
    if set(evaluations_by_seed) != set(SEEDS):
        raise ValueError('Subgroup diagnostics require all three source evaluation files')
    rows = {run['seed']: _validate_saved(plan, run, evaluations_by_seed[run['seed']]) for run in parent_manifest['runs']}
    grouping = fit_grouping(plan.train, plan.catalog)
    selected = memberships(grouping, plan.users['test'], plan.targets['test'])
    public_dimensions, evidence_dimensions = [], []
    for dimension in dimensions(grouping):
        groups, evidence_groups = [], []
        for definition in dimension['groups']:
            if cancel_check:
                cancel_check()
            public, detail = _group_summary(definition, selected[dimension['id']][definition['id']], rows, plan, cancel_check)
            groups.append(public); evidence_groups.append(detail)
        if sum(group['n_targets'] for group in groups) != plan.protocol['counts']['test']['target_events']:
            raise ValueError('Every dimension must partition the fixed user-target pairs exactly')
        if not dimension['user_overlap'] and sum(group['n_users'] for group in groups) != len(plan.users['test']):
            raise ValueError('User-cohort dimensions must partition the fixed test users exactly')
        public_dimensions.append({**dimension, 'groups': groups})
        evidence_dimensions.append({'id': dimension['id'], 'groups': evidence_groups})
    overall, overall_evidence = _group_summary({'id': 'all', 'label': '全部固定测试用户'},
        plan.targets['test'], rows, plan, cancel_check)
    for run, original in zip(overall['runs'], parent_manifest['runs']):
        if run['paired']['metrics'] != original['paired']['metrics']:
            raise ValueError('Full-cohort paired differences no longer match the source study')
    return {'protocol_fingerprint': plan.fingerprint, 'top_k': plan.protocol['top_k'], 'seeds': list(SEEDS),
        'counts': {'test_users': len(plan.users['test']), 'target_events': plan.protocol['counts']['test']['target_events'],
            'candidate_items': len(plan.catalog), 'train_users': len(grouping.activity), 'train_rows': len(plan.train)},
        'grouping': grouping.summary, 'dimensions': public_dimensions, 'overall': overall,
        'analysis': {'scope': 'post-hoc descriptive diagnostics of one fixed selected reranking study',
            'new_model_training_runs': 0, 'new_ranking_inference_runs': 0, 'test_parameter_search': False,
            'bootstrap_unit': 'user within one subgroup and training seed', 'bootstrap_seed': 1729,
            'bootstrap_samples': 2000, 'seed_pooling': False, 'multiple_comparisons_adjusted': False,
            'low_support_threshold': LOW_SUPPORT_USERS,
            'warning': '分组区间为探索性描述，未作多重比较校正；不可据此宣称人群稳定收益或公平性改善。'},
        '_evidence': {'schema': 'fixed-ranking-subgroups-evidence-v1', 'protocol_fingerprint': plan.fingerprint,
            'top_k': plan.protocol['top_k'], 'seeds': list(SEEDS), 'overall': overall_evidence,
            'dimensions': evidence_dimensions}, '_artifacts': {'grouping.npz': grouping.archive()}}
