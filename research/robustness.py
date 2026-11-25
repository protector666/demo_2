"""Train-fitted subgroup definitions and fixed-ranking, target-subset statistics."""
from __future__ import annotations

import hashlib
import io
import json
import math
import statistics
from dataclasses import dataclass

import numpy as np
import pandas as pd

SCHEMA = 'fixed-ranking-subgroups-v1'
SEEDS = (42, 7, 2026)
BOOTSTRAP_SEED = 1729
BOOTSTRAP_SAMPLES = 2000
LOW_SUPPORT_USERS = 30
METRICS = ('recall', 'ndcg')
POSITIONS = (0., .25, .5, .75, 1.)


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':'), allow_nan=False).encode('utf8')).hexdigest()


def _quantiles(values):
    return [float(value) for value in np.quantile(np.asarray(values, dtype=float), POSITIONS, method='linear')] if values else []


def quartile_id(value, quantiles):
    if value is None or not np.isfinite(value) or not quantiles:
        return None
    # Upper-inclusive boundaries keep every equal value in the same group.
    return int(np.searchsorted(quantiles[1:4], float(value), side='left'))+1


@dataclass
class Grouping:
    activity: dict
    durations: dict
    summary: dict

    def archive(self):
        users, items = sorted(self.activity), sorted(self.durations)
        stream = io.BytesIO()
        np.savez_compressed(stream, users=np.asarray(users, dtype=str),
            activity_counts=np.asarray([self.activity[user] for user in users], dtype=np.int64),
            items=np.asarray(items, dtype=str),
            item_durations=np.asarray([np.nan if self.durations[item] is None else self.durations[item] for item in items], dtype=float),
            activity_quantiles=np.asarray(self.summary['activity']['quantiles'], dtype=float),
            duration_quantiles=np.asarray(self.summary['duration']['quantiles'], dtype=float),
            fit_partition=np.asarray('train'), fit_rows=np.asarray(self.summary['fit_rows']),
            metadata_sha256=np.asarray(self.summary['metadata_sha256']),
            activity_sha256=np.asarray(self.summary['activity_sha256']),
            duration_sha256=np.asarray(self.summary['duration_sha256']))
        return stream.getvalue()


def fit_grouping(train, catalog):
    """Fit activity on all training users and duration quantiles on catalog items."""
    if train.empty:
        raise ValueError('Subgroup definitions require nonempty training data')
    activity = {str(user): int(count) for user, count in train.groupby(train.user_id.astype(str), sort=True).size().items()}
    activity_quantiles = _quantiles(list(activity.values()))
    numeric = pd.to_numeric(train.duration, errors='coerce').to_numpy(dtype=float)
    valid = np.isfinite(numeric) & (numeric > 0)
    values = pd.DataFrame({'video_id': train.video_id.astype(str).to_numpy(), 'duration': numeric})
    medians = values.loc[valid].groupby('video_id', sort=True).duration.median().to_dict()
    durations = {str(item): float(medians[str(item)]) if str(item) in medians else None for item in sorted(set(map(str, catalog)))}
    known = [value for value in durations.values() if value is not None]
    duration_quantiles = _quantiles(known)
    activity_rows = [[user, count] for user, count in sorted(activity.items())]
    duration_rows = [[item, value] for item, value in durations.items()]
    summary = {'schema': SCHEMA, 'fit_partition': 'train', 'fit_rows': len(train),
        'activity': {'fit_partition': 'train', 'unit': 'training exposure event count per user',
            'fit_users': len(activity), 'quantiles': activity_quantiles, 'edges': activity_quantiles[1:4],
            'quantile_positions': list(POSITIONS), 'quantile_method': 'linear', 'boundary_side': 'left'},
        'duration': {'fit_partition': 'train', 'unit': 'median finite positive train duration per catalog item, seconds',
            'catalog_items': len(durations), 'known_items': len(known), 'unknown_items': len(durations)-len(known),
            'quantiles': duration_quantiles, 'edges': duration_quantiles[1:4],
            'quantile_positions': list(POSITIONS), 'quantile_method': 'linear', 'boundary_side': 'left',
            'quantile_weighting': 'one known median per catalog item; no exposure-frequency weighting'},
        'activity_sha256': digest(activity_rows), 'duration_sha256': digest(duration_rows),
        'metadata_sha256': digest({'activity_rows': activity_rows, 'duration_rows': duration_rows,
            'activity_quantiles': activity_quantiles, 'duration_quantiles': duration_quantiles}),
        'digest_format': 'canonical JSON; activity_rows=[user,event_count], duration_rows=[item,median_or_null], all rows sorted by ID',
        'heldout_metadata_used': False}
    return Grouping(activity, durations, summary)


def _definitions(prefix, label, quantiles):
    edges = quantiles[1:4] if quantiles else []
    return [{'id': f'{prefix}_q{index+1}', 'label': f'{label} Q{index+1}',
        'definition': {'quartile': index+1, 'lower': edges[index-1] if index and edges else None,
            'upper': edges[index] if index < 3 and edges else None,
            'lower_inclusive': False, 'upper_inclusive': True,
            'rule': 'searchsorted(internal_edges,value,side=left); tied values stay together'}} for index in range(4)]


def dimensions(grouping):
    return [
        {'id': 'activity', 'label': '用户训练活跃度', 'fit_partition': 'train', 'unit': 'user_cohort',
         'user_overlap': False, 'target_pairs_partition': True, 'diagnostic': True,
         'note': '按全部训练用户的曝光事件数拟合四分位，边界同值不拆分；分组只描述固定测试队列。',
         'groups': _definitions('activity', '训练活跃度', grouping.summary['activity']['quantiles'])},
        {'id': 'target_count', 'label': '测试目标数量', 'fit_partition': 'test_targets', 'unit': 'user_cohort',
         'user_overlap': False, 'target_pairs_partition': True, 'diagnostic': True,
         'note': '由固定测试目标定义的事后难度诊断，不是部署时可用用户特征。',
         'groups': [{'id': 'target_1', 'label': '1个目标', 'definition': {'minimum': 1, 'maximum': 1}},
                    {'id': 'target_2_5', 'label': '2–5个目标', 'definition': {'minimum': 2, 'maximum': 5}},
                    {'id': 'target_6_plus', 'label': '6个及以上目标', 'definition': {'minimum': 6, 'maximum': None}}]},
        {'id': 'duration', 'label': '目标视频训练时长', 'fit_partition': 'train', 'unit': 'target_subset',
         'user_overlap': True, 'target_pairs_partition': True, 'diagnostic': True,
         'note': '按训练目录视频时长中位数四分位划分目标子集；同一用户可出现在多个桶，排序Top-K完全不变。',
         'groups': [*_definitions('duration', '训练时长', grouping.summary['duration']['quantiles']),
                    {'id': 'duration_unknown', 'label': '训练时长未知', 'definition': {'unknown': True}}]}]


def memberships(grouping, users, targets):
    output = {dimension['id']: {group['id']: {} for group in dimension['groups']} for dimension in dimensions(grouping)}
    for user in users:
        if user not in grouping.activity:
            raise ValueError('A fixed eligible user has no training exposure count')
        selected = tuple(targets[user])
        if not selected:
            raise ValueError('Fixed evaluated users must have at least one target')
        activity = f"activity_q{quartile_id(grouping.activity[user], grouping.summary['activity']['quantiles'])}"
        count = 'target_1' if len(selected) == 1 else 'target_2_5' if len(selected) <= 5 else 'target_6_plus'
        output['activity'][activity][user] = selected
        output['target_count'][count][user] = selected
        for item in selected:
            bucket = quartile_id(grouping.durations.get(item), grouping.summary['duration']['quantiles'])
            group = f'duration_q{bucket}' if bucket is not None else 'duration_unknown'
            output['duration'][group].setdefault(user, []).append(item)
    for dimension in output.values():
        for group in dimension.values():
            for user, items in group.items():
                group[user] = tuple(sorted(items))
    return output


def ranking_metrics(ranking, target_ids, top_k):
    """Do not truncate/filter rankings when evaluating a target-duration subset."""
    target_ids = tuple(target_ids)
    if not target_ids or len(set(target_ids)) != len(target_ids):
        raise ValueError('Subgroup metrics need nonempty distinct targets')
    targets = set(target_ids)
    hits = sum(item in targets for item in ranking)
    dcg = sum(1/math.log2(index+2) for index, item in enumerate(ranking) if item in targets)
    ideal = sum(1/math.log2(index+2) for index in range(min(top_k, len(target_ids))))
    return {'hit_count': hits, 'recall': hits/len(target_ids), 'ndcg': dcg/ideal}


def bootstrap_interval(values, cancel_check=None):
    values = np.asarray(values, dtype=float)
    if not len(values):
        return None
    if not np.isfinite(values).all():
        raise ValueError('Subgroup bootstrap requires finite per-user differences')
    rng, means = np.random.default_rng(BOOTSTRAP_SEED), []
    for start in range(0, BOOTSTRAP_SAMPLES, 100):
        if cancel_check:
            cancel_check()
        indices = rng.integers(0, len(values), size=(min(100, BOOTSTRAP_SAMPLES-start), len(values)))
        means.extend(values[indices].mean(axis=1))
    return [float(value) for value in np.quantile(means, [.025, .975])]


def evaluate_group(membership, baseline, reranked, target_times, top_k, protocol_fingerprint, seed, cancel_check=None):
    rows = []
    for user, targets in sorted(membership.items()):
        if cancel_check:
            cancel_check()
        left, right = list(baseline[user]['ranking']), list(reranked[user]['ranking'])
        rows.append({'user_id': user, 'target_ids': list(targets), 'target_count': len(targets),
            'target_times': {item: target_times[user][item] for item in targets},
            'baseline_ranking': left, 'reranked_ranking': right,
            'baseline': ranking_metrics(left, targets, top_k), 'reranked': ranking_metrics(right, targets, top_k)})
    paired = {}
    constant = {}
    for metric in METRICS:
        differences = [row['reranked'][metric]-row['baseline'][metric] for row in rows]
        constant[metric] = all(value == differences[0] for value in differences) if rows else None
        interval = bootstrap_interval(differences, cancel_check)
        paired[metric] = {'difference': float(np.mean(differences)) if rows else None,
            'ci_lower': interval[0] if interval is not None else None,
            'ci_upper': interval[1] if interval is not None else None,
            'interval_excludes_zero': (interval[0] > 0 or interval[1] < 0) if interval is not None else None}
    public = {'seed': seed, 'protocol_fingerprint': protocol_fingerprint,
        **{role: {metric: float(np.mean([row[role][metric] for row in rows])) if rows else None for metric in METRICS}
           for role in ('baseline', 'reranked')},
        'hit_counts': {role: sum(row[role]['hit_count'] for row in rows) for role in ('baseline', 'reranked')},
        'diagnostics': {'no_observed_hits': all(row[role]['hit_count'] == 0 for row in rows for role in ('baseline', 'reranked')) if rows else None,
            'constant_difference': constant},
        'paired': {'protocol_fingerprint': protocol_fingerprint, 'split': 'test', 'top_k': top_k,
            'metrics': paired, 'paired_users': len(rows), 'training_seed': seed, 'bootstrap_seed': BOOTSTRAP_SEED,
            'bootstrap_samples': BOOTSTRAP_SAMPLES, 'direction': 'reranked minus baseline',
            'confidence_level': .95, 'method': 'paired percentile user bootstrap within one fixed subgroup and training seed',
            'status': 'evaluated' if rows else 'empty',
            'warning': '事后分组与多项比较未作校正；用户区间不涵盖训练、分桶拟合和来源不确定性。'}}
    return public, {'seed': seed, 'per_user': rows}


def aggregate_runs(runs):
    output = {role: {} for role in ('baseline', 'reranked', 'difference')}
    for role in output:
        for metric in METRICS:
            values = [run['paired']['metrics'][metric]['difference'] if role == 'difference' else run[role][metric] for run in runs]
            if any(value is None for value in values):
                if not all(value is None for value in values):
                    raise ValueError('Fixed subgroup membership cannot vary across training seeds')
                output[role][metric] = {'mean': None, 'std': None}
            else:
                output[role][metric] = {'mean': statistics.fmean(values), 'std': statistics.stdev(values)}
    return output
