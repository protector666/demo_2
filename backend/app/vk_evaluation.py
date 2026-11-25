"""VK official-week protocol; row coordinates never stand in for timestamps."""
import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from . import evaluation, vk_ingestion

SCHEMA = 'vk-official-ranking-v1'
SOURCE_BYTES = Path(__file__).read_bytes()


@dataclass
class Plan:
    train: pd.DataFrame
    valid: pd.DataFrame
    test: pd.DataFrame
    catalog: tuple
    seen: dict
    positives: dict
    users: dict
    targets: dict
    target_sources: dict
    protocol: dict
    fingerprint: str


def prepare(frame, dataset):
    caps = dataset.get('capabilities', {})
    source = dataset.get('quality', {}).get('source_quality', {})
    if (dataset.get('id') != 'vk_lsvd' or dataset.get('time_granularity') != 'week'
            or caps.get('official_splits') is not True or caps.get('precise_time') is not False
            or source.get('status') != 'official_files_verified'):
        raise ValueError('VK官方评估需要经过核验的独立周次数据版本。')
    sha = dataset.get('snapshot_sha256', '')
    if len(sha) != 64 or any(value not in '0123456789abcdef' for value in sha):
        raise ValueError('VK评估必须绑定不可变CSV的SHA256。')
    if frame.empty or len(frame) > 200000 or frame.event_time.notna().any():
        raise ValueError('VK评估要求1至200000行观测且精确时间全部为空。')
    work = frame.copy()
    for field in ('user_id', 'video_id'):
        if work[field].isna().any() or work[field].astype(str).str.strip().eq('').any():
            raise ValueError('VK评估的用户和视频ID不能为空。')
        work[field] = work[field].astype(str)
    watch = pd.to_numeric(work.watch_time, errors='coerce')
    duration = pd.to_numeric(work.duration, errors='coerce')
    if not (np.isfinite(watch).all() and np.isfinite(duration).all() and watch.ge(0).all() and duration.gt(0).all()):
        raise ValueError('VK评估的观看秒数和视频时长无效。')
    work['watch_time'] = watch
    locators, coordinates, splits = [], set(), []
    for row in work.itertuples():
        values = row.source_row_ids
        if not isinstance(values, list) or len(values) != 1 or not isinstance(values[0], dict):
            raise ValueError('VK评估要求每行有唯一官方来源定位。')
        locator = values[0]
        week, number = locator.get('week'), locator.get('row')
        if (locator.get('dataset') != 'vk_lsvd' or type(week) is not int or not 0 <= week <= 26
                or type(number) is not int or number < 0):
            raise ValueError('VK来源周次或零基行号非法。')
        split = 'train' if week < 25 else 'validation' if week == 25 else 'test'
        name = f'{vk_ingestion.PREFIX}/{split}/week_{week:02d}.parquet'
        if locator.get('split') != split or locator.get('file') != name or row.period != f'week_{week:02d}':
            raise ValueError('VK官方split、文件、周次与规范记录不一致。')
        coordinate = (name, number)
        if coordinate in coordinates:
            raise ValueError('VK来源行定位重复，禁止重复计入评估。')
        coordinates.add(coordinate)
        locators.append({'week': week, 'file': name, 'row': number})
        splits.append('valid' if split == 'validation' else split)
    work['_source'] = locators
    work['_split'] = splits
    # Source order is used only to choose a deterministic locator for repeated
    # targets. Neither training algorithm consumes an ordered user history.
    work = work.sort_values(['user_id', 'video_id'], kind='stable').reset_index(drop=True)
    parts = {split: work.loc[work._split.eq(split)].copy() for split in ('train', 'valid', 'test')}
    if any(part.empty for part in parts.values()):
        raise ValueError('官方训练、验证、测试三个分区都必须非空。')
    train = parts['train']
    catalog = tuple(sorted(train.video_id.unique()))
    catalog_set, seen, positives = set(catalog), defaultdict(set), defaultdict(set)
    for row in train.itertuples():
        seen[row.user_id].add(row.video_id)
    for row in train.loc[evaluation.relevant(train)].itertuples():
        positives[row.user_id].add(row.video_id)
    warm = {user for user, items in positives.items() if len(items) >= 2}
    users, targets, sources, counts = {}, {}, {}, {}
    excluded = ('cold_user_events', 'new_user_events', 'insufficient_history_events',
        'cold_item_events', 'seen_target_events', 'duplicate_target_events', 'target_events')
    for split in ('valid', 'test'):
        part, chosen = parts[split], defaultdict(dict)
        mask = evaluation.relevant(part)
        counter = Counter({key: 0 for key in excluded})
        positive = part.loc[mask].to_dict('records')
        positive.sort(key=lambda row: (row['_source']['week'], row['_source']['row'], row['user_id'], row['video_id']))
        for row in positive:
            user, item = row['user_id'], row['video_id']
            if user not in warm:
                counter['cold_user_events'] += 1
                counter['new_user_events' if user not in seen else 'insufficient_history_events'] += 1
            elif item not in catalog_set:
                counter['cold_item_events'] += 1
            elif item in seen[user]:
                counter['seen_target_events'] += 1
            elif item in chosen[user]:
                counter['duplicate_target_events'] += 1
            else:
                chosen[user][item] = row['_source']
                counter['target_events'] += 1
        users[split] = sorted(chosen)
        targets[split] = {user: tuple(sorted(chosen[user])) for user in users[split]}
        sources[split] = {user: {item: chosen[user][item] for item in targets[split][user]} for user in users[split]}
        counts[split] = {**dict(counter), 'total_events': len(part), 'positive_events': int(mask.sum()),
            'total_users': int(part.user_id.nunique()), 'evaluated_users': len(chosen),
            'target_items': len({item for values in targets[split].values() for item in values}),
            'all_cold_item_events': int((~part.video_id.isin(catalog_set)).sum()),
            'all_non_warm_users': int(part.loc[~part.user_id.isin(warm), 'user_id'].nunique())}
    protocol = {'schema': SCHEMA,
        'source': {'dataset_id': 'vk_lsvd', 'dataset_version': dataset['version'], 'snapshot_sha256': sha,
            'official_revision': vk_ingestion.REVISION, 'source_content_fingerprint': source.get('source_sha256')},
        'split': {'method': 'official_week_files', 'train_weeks': list(range(25)), 'valid_weeks': [25],
            'test_weeks': [26], 'rows': {key: len(part) for key, part in parts.items()},
            'exact_timestamps': False, 'within_week_order_used_for_training': False},
        'relevance': 'watch_time > 3 OR explicitly known liked=true; no negative inference from unknown feedback',
        'candidate_catalog': 'all videos exposed in official train; full catalog without sampled negatives',
        'seen_filter': 'all train exposures for both holdouts; validation never updates train history',
        'warm_user_rule': 'at least 2 distinct relevant train videos',
        'target_rule': 'all distinct warm-user, train-catalog, train-unseen positive items; source coordinates only',
        'exclusion_order': ['non_warm_user', 'cold_item', 'train_seen', 'duplicate_target', 'eligible_target'],
        'aggregation': 'macro-user Recall and binary NDCG, ideal min(K,target_count); coverage/full train catalog',
        'top_k': 10, 'candidate_sha256': evaluation.digest(catalog),
        'target_sha256': {key: evaluation.digest(sources[key]) for key in ('valid', 'test')},
        'counts': {'train_rows': len(train), 'train_users': int(train.user_id.nunique()), 'warm_users': len(warm),
            'candidate_items': len(catalog), **counts},
        'confidence_interval': {'method': 'percentile user bootstrap', 'seed': evaluation.BOOTSTRAP_SEED, 'samples': 1000}}
    fingerprint = evaluation.digest(protocol)
    protocol['fingerprint'] = fingerprint
    return Plan(**parts, catalog=catalog, seen=dict(seen), positives=dict(positives), users=users,
        targets=targets, target_sources=sources, protocol=protocol, fingerprint=fingerprint)


def score_rows(plan, split, rows):
    """Validate complete saved rankings against the frozen protocol and rescore."""
    if split not in ('valid', 'test') or [row.get('user_id') for row in rows] != plan.users[split]:
        raise ValueError('VK评价用户必须与固定协议完整一致且顺序唯一。')
    per_user, covered, catalog = [], set(), set(plan.catalog)
    for row in rows:
        user, ranking = row['user_id'], row['ranking']
        if (not isinstance(ranking, list) or any(not isinstance(item, str) for item in ranking)
                or len(ranking) != min(10, len(catalog - plan.seen[user])) or len(set(ranking)) != len(ranking)
                or set(ranking) - catalog or set(ranking) & plan.seen[user]):
            raise ValueError('VK排名必须是完整、无重复、训练目录内且训练未见的Top10。')
        target = list(plan.targets[split][user])
        hits = sum(item in target for item in ranking)
        ideal = sum(1 / math.log2(index + 2) for index in range(min(10, len(target))))
        dcg = sum(1 / math.log2(index + 2) for index, item in enumerate(ranking) if item in target)
        per_user.append({'user_id': user, 'target_ids': target, 'target_sources': plan.target_sources[split][user],
            'target_count': len(target), 'ranking': ranking, 'hit_count': hits,
            'recall': hits / len(target), 'ndcg': dcg / ideal})
        covered.update(ranking)
    metrics = {key: float(np.mean([row[key] for row in per_user])) if per_user else None for key in ('recall', 'ndcg')}
    metrics['coverage'] = len(covered) / len(catalog) if per_user else None
    metrics['ci95'] = {key: evaluation.bootstrap_interval([row[key] for row in per_user], 1000) for key in ('recall', 'ndcg')}
    return {'protocol_fingerprint': plan.fingerprint, 'split': split, 'top_k': 10,
        'metrics': metrics, 'per_user': per_user, 'diagnostics': plan.protocol['counts'][split]}


def evaluate(plan, model, split, neighbors=50, cancel_check=None):
    rows = []
    for user in plan.users[split]:
        if cancel_check:
            cancel_check()
        rows.append({'user_id': user, 'ranking': model.rank(user, neighbors)})
    return score_rows(plan, split, rows)


def paired(left, right):
    if (left['protocol_fingerprint'] != right['protocol_fingerprint'] or left['split'] != right['split']
            or [(row['user_id'], row['target_ids'], row['target_sources']) for row in left['per_user']]
            != [(row['user_id'], row['target_ids'], row['target_sources']) for row in right['per_user']]):
        raise ValueError('VK配对比较必须使用相同协议、用户、目标和来源定位。')
    return evaluation.paired_comparison(left, right)
