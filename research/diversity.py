"""Train-frozen metadata and deterministic relevance/diversity reranking.

The diversity weight is the penalty weight (zero reproduces relevance order).
Unknown metadata has zero redundancy by convention, but contributes no evidence
to the fixed-denominator diversity selection objective.
"""
from __future__ import annotations

import hashlib
import io
import json
import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import combinations

import numpy as np

SCHEMA = 'train-metadata-rerank-v1'
LAMBDAS = (0., .1, .2, .3, .5)
POOL_SIZE = 100
RETENTION = .95
UNKNOWN = frozenset(('', 'unknown', 'none', 'null', 'nan', '未知', '不详', '未分类'))
METRICS = ('category_ild', 'category_ild_known', 'category_pair_coverage', 'category_known_slot_ratio',
           'category_entropy_known', 'author_unique_ratio', 'author_unique_known_ratio',
           'author_known_slot_ratio', 'author_hhi_known', 'objective')


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':'), allow_nan=False).encode('utf8')).hexdigest()


def _known_id(value):
    if value is None or isinstance(value, (dict, list, tuple, set)):
        return None
    value = str(value).strip()
    return None if value.lower() in UNKNOWN else value


def _list(value):
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except ValueError:
            return []
        return parsed if isinstance(parsed, list) else []
    return []


@dataclass
class CatalogMetadata:
    records: dict
    summary: dict

    def archive(self):
        items = sorted(self.records)
        archive = io.BytesIO()
        np.savez_compressed(archive, items=np.asarray(items, dtype=str),
            root_ids_json=np.asarray([json.dumps(list(self.records[item]['root_ids']), ensure_ascii=False,
                                                 separators=(',', ':')) for item in items], dtype=str),
            author_ids=np.asarray([self.records[item]['author_id'] or '' for item in items], dtype=str),
            author_status=np.asarray([self.records[item]['author_status'] for item in items], dtype=str),
            metadata_sha256=np.asarray(self.summary['metadata_sha256']), fit_partition=np.asarray('train'),
            fit_rows=np.asarray(self.summary['fit_rows']))
        return archive.getvalue()


def fit_metadata(train, catalog):
    """Union explicit roots; authors with conflicting train IDs remain unknown."""
    items = tuple(sorted(set(map(str, catalog))))
    roots, authors = defaultdict(set), defaultdict(set)
    for row in train.itertuples(index=False):
        item = str(row.video_id)
        categories = {_known_id(value) for value in _list(getattr(row, 'root_ids', []))}
        categories.discard(None)
        if not categories:
            categories = {_known_id(path.get('root_id')) for path in _list(getattr(row, 'category_paths', []))
                          if isinstance(path, dict)}
            categories.discard(None)
        roots[item].update(categories)
        author = _known_id(getattr(row, 'author_id', None))
        if author is not None:
            authors[item].add(author)
    records = {}
    for item in items:
        status = 'known' if len(authors[item]) == 1 else 'conflicting' if authors[item] else 'missing'
        records[item] = {'root_ids': tuple(sorted(roots[item])),
                         'author_id': next(iter(authors[item])) if status == 'known' else None,
                         'author_status': status}
    rows = [[item, list(record['root_ids']), record['author_id'] or '', record['author_status']]
            for item, record in records.items()]
    known_roots = sum(bool(record['root_ids']) for record in records.values())
    summary = {'schema': SCHEMA, 'fit_partition': 'train', 'fit_rows': len(train), 'catalog_items': len(items),
        'known_root_items': known_roots, 'unknown_root_items': len(items)-known_roots,
        'known_author_items': sum(record['author_status'] == 'known' for record in records.values()),
        'missing_author_items': sum(record['author_status'] == 'missing' for record in records.values()),
        'conflicting_author_items': sum(record['author_status'] == 'conflicting' for record in records.values()),
        'distinct_roots': len({root for record in records.values() for root in record['root_ids']}),
        'distinct_known_authors': len({record['author_id'] for record in records.values() if record['author_id'] is not None}),
        'metadata_sha256': digest(rows),
        'category_rule': 'union explicit root_ids over train exposures; per-row fallback to category_paths.root_id only',
        'author_rule': 'one distinct known train author ID; conflicting or missing IDs remain unknown',
        'unknown_redundancy': 0,
        'unknown_diversity_evidence': 'zero in fixed-denominator objective; conditional metrics and coverage reported separately'}
    return CatalogMetadata(records, summary)


def list_metrics(ranking, metadata):
    records = [metadata.records[str(item)] for item in ranking]
    count = len(records)
    roots = [frozenset(record['root_ids']) for record in records]
    authors = [record['author_id'] for record in records if record['author_id'] is not None]
    known_roots = [value for value in roots if value]
    pair_count = count*(count-1)//2
    distances = [1-len(left & right)/len(left | right) for left, right in combinations(known_roots, 2)]
    known_pair_count = len(distances)
    ild_sum = math.fsum(distances)
    fractional = defaultdict(float)
    for values in known_roots:
        for root in values:
            fractional[root] += 1/len(values)
    entropy = (-math.fsum((value/len(known_roots))*math.log(value/len(known_roots))
                         for value in fractional.values()) if known_roots else None)
    author_counts = Counter(authors)
    ild = ild_sum/pair_count if pair_count else 0.
    unique = len(author_counts)/count if count else 0.
    return {'category_ild': ild, 'category_ild_known': ild_sum/known_pair_count if known_pair_count else None,
        'category_pair_coverage': known_pair_count/pair_count if pair_count else 0.,
        'category_known_slot_ratio': len(known_roots)/count if count else 0.,
        'category_entropy_known': entropy, 'author_unique_ratio': unique,
        'author_unique_known_ratio': len(author_counts)/len(authors) if authors else None,
        'author_known_slot_ratio': len(authors)/count if count else 0.,
        'author_hhi_known': math.fsum((value/len(authors))**2 for value in author_counts.values()) if authors else None,
        'objective': .5*ild+.5*unique}


def enrich_diversity(evaluation, metadata):
    """Return copied standard evidence, with per-user and macro metadata metrics."""
    rows = [{**row, 'diversity': list_metrics(row['ranking'], metadata)} for row in evaluation['per_user']]
    aggregates, supported = {}, {}
    for name in METRICS:
        values = [row['diversity'][name] for row in rows if row['diversity'][name] is not None]
        supported[name] = len(values)
        aggregates[name] = math.fsum(values)/len(values) if values else None
    aggregates.update(evaluated_users=len(rows), supported_users=supported)
    return {**evaluation, 'per_user': rows, 'diversity': aggregates}


def rerank(pool, metadata, diversity_weight, top_k=10, cancel_check=None):
    """Greedy fixed-pool order; maximum category and author redundancy separately."""
    if not math.isfinite(diversity_weight) or not 0 <= diversity_weight <= 1:
        raise ValueError('Diversity weight must be finite and in [0,1]')
    if not isinstance(top_k, int) or isinstance(top_k, bool) or top_k < 1:
        raise ValueError('Reranking Top-K must be a positive integer')
    pool = tuple(map(str, pool))
    if len(set(pool)) != len(pool) or any(item not in metadata.records for item in pool):
        raise ValueError('Reranking pool must contain distinct known catalog items')
    if diversity_weight == 0 or not pool:
        return list(pool[:top_k])
    size = len(pool)
    relevance = np.arange(size-1, -1, -1, dtype=float)/(size-1) if size > 1 else np.ones(1)
    roots = [frozenset(metadata.records[item]['root_ids']) for item in pool]
    authors = [metadata.records[item]['author_id'] for item in pool]
    category_max, author_max = np.zeros(size), np.zeros(size)
    selected, remaining = [], np.ones(size, dtype=bool)
    for _ in range(min(top_k, size)):
        if cancel_check:
            cancel_check()
        scores = (1-diversity_weight)*relevance-diversity_weight*(.5*category_max+.5*author_max)
        scores[~remaining] = -np.inf
        chosen = int(np.argmax(scores))  # First pool position wins exact ties.
        selected.append(pool[chosen])
        remaining[chosen] = False
        for index in np.flatnonzero(remaining):
            similarity = (len(roots[index] & roots[chosen])/len(roots[index] | roots[chosen])
                          if roots[index] and roots[chosen] else 0.)
            category_max[index] = max(category_max[index], similarity)
            author_max[index] = max(author_max[index], float(authors[index] is not None and authors[index] == authors[chosen]))
    return selected


class FrozenBPR:
    """Read archived factors without reconstructing or fitting an optimizer."""
    def __init__(self, path, plan):
        with np.load(path, allow_pickle=False) as saved:
            self.users, self.items = tuple(saved['users'].tolist()), tuple(saved['items'].tolist())
            self.user_factors = saved['user_factors'].copy()
            self.item_factors, self.item_bias = saved['item_factors'].copy(), saved['item_bias'].copy()
        if self.items != tuple(plan.catalog) or self.users != tuple(sorted(set(plan.train.user_id.astype(str)))):
            raise ValueError('Archived BPR item/user mapping differs from the frozen train plan')
        dimensions = self.user_factors.shape[1] if self.user_factors.ndim == 2 else 0
        if (not dimensions or self.user_factors.shape != (len(self.users), dimensions)
            or self.item_factors.shape != (len(self.items), dimensions) or self.item_bias.shape != (len(self.items),)
            or not all(np.isfinite(array).all() for array in (self.user_factors, self.item_factors, self.item_bias))):
            raise ValueError('Archived BPR factors are malformed or non-finite')
        self.user_index, self.item_index = {user: i for i, user in enumerate(self.users)}, {item: i for i, item in enumerate(self.items)}
        self.seen = plan.seen

    def pool(self, user, size=POOL_SIZE):
        user = str(user)
        if user not in self.user_index:
            raise ValueError('Frozen BPR cannot rank an unknown training user')
        scores = np.einsum('ij,j->i', self.item_factors, self.user_factors[self.user_index[user]], optimize=False)+self.item_bias
        if not np.isfinite(scores).all():
            raise ValueError('Archived BPR scoring became non-finite')
        scores[[self.item_index[item] for item in self.seen.get(user, ())]] = -np.inf
        eligible = np.flatnonzero(np.isfinite(scores))
        limit = min(size, len(eligible))
        if not limit:
            return [], []
        threshold = np.partition(scores[eligible], -limit)[-limit]
        above = np.flatnonzero(scores > threshold)
        ties = np.flatnonzero(scores == threshold)[:limit-len(above)]
        chosen = sorted(np.concatenate([above, ties]), key=lambda index: (-float(scores[index]), self.items[index]))
        return [self.items[index] for index in chosen], [float(scores[index]) for index in chosen]


def pool_archive(pools, scores, plan, size):
    users = sorted(pools)
    items = np.full((len(users), size), '', dtype=f'<U{max(map(len, plan.catalog), default=1)}')
    values = np.zeros((len(users), size), dtype=float)
    lengths = np.asarray([len(pools[user]) for user in users], dtype=np.int64)
    for index, user in enumerate(users):
        items[index, :lengths[index]] = pools[user]
        values[index, :lengths[index]] = scores[user]
    archive = io.BytesIO()
    np.savez_compressed(archive, users=np.asarray(users, dtype=str), items=items, scores=values, lengths=lengths,
        pool_size=np.asarray(size), valid_users=np.asarray(plan.users['valid'], dtype=str),
        test_users=np.asarray(plan.users['test'], dtype=str), protocol_fingerprint=np.asarray(plan.fingerprint),
        pool_sha256=np.asarray(digest([[user, pools[user]] for user in users])))
    return archive.getvalue()
