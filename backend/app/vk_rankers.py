"""Order-invariant, binary-user-support VK baselines; no time truncation."""
import heapq
import math
from collections import Counter, defaultdict
from pathlib import Path

SOURCE_BYTES = Path(__file__).read_bytes()
NEIGHBOR_GRID = (20, 50, 100)
RECIPE = {'popularity': 'distinct relevant train users per item',
    'itemknn': 'binary user-item cosine; sum top-N item neighbors across all distinct positive train items',
    'neighbor_grid': list(NEIGHBOR_GRID), 'selection': 'max validation macro NDCG; lower N breaks exact ties',
    'tie_break': 'similarity score descending, positive-user popularity descending, item string ID ascending',
    'history_truncation': None, 'top_k': 10, 'test_used_for_selection': False}


class Ranker:
    def __init__(self, plan, algorithm, cancel_check=None):
        if algorithm not in ('popularity', 'itemknn'):
            raise ValueError('VK本阶段仅支持Popularity与ItemKNN。')
        self.plan, self.algorithm, self.cancel_check = plan, algorithm, cancel_check
        self.item_users = defaultdict(set)
        for user in sorted(plan.positives):
            if cancel_check:
                cancel_check()
            for item in sorted(plan.positives[user]):
                self.item_users[item].add(user)
        self.popularity = {item: len(self.item_users[item]) for item in plan.catalog}
        self.order = sorted(plan.catalog, key=lambda item: (-self.popularity[item], item))
        self.neighbor_cache = {}

    def nearest(self, item):
        if item not in self.neighbor_cache:
            if self.cancel_check:
                self.cancel_check()
            counts = Counter()
            for user in sorted(self.item_users[item]):
                counts.update(self.plan.positives[user] - {item})
            values = [(candidate, count / math.sqrt(len(self.item_users[item]) * len(self.item_users[candidate])))
                for candidate, count in counts.items()]
            self.neighbor_cache[item] = heapq.nsmallest(max(NEIGHBOR_GRID), values, key=lambda pair: (-pair[1], pair[0]))
        return self.neighbor_cache[item]

    def rank(self, user, neighbors=50):
        if neighbors not in NEIGHBOR_GRID:
            raise ValueError('VK近邻数不在冻结网格内。')
        if self.cancel_check:
            self.cancel_check()
        seen, scores = self.plan.seen.get(user, set()), Counter()
        if self.algorithm == 'itemknn':
            # Sort IDs to make floating-point summation deterministic even when
            # source rows or Python hash iteration orders change.
            for item in sorted(self.plan.positives.get(user, set())):
                for candidate, value in self.nearest(item)[:neighbors]:
                    if candidate not in seen:
                        scores[candidate] += value
        ranking = heapq.nsmallest(10, scores, key=lambda item: (-scores[item], -self.popularity[item], item))
        for item in self.order:
            if len(ranking) >= 10:
                break
            if item not in seen and item not in ranking:
                ranking.append(item)
        return ranking
