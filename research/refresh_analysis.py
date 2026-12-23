"""Retain unreachable targets in end-to-end scores. Pair comparisons before resampling."""
from math import fsum, log2
from types import SimpleNamespace

from research.refresh_data import evaluation, require
from research.weekly_analysis import estimate, mean


def verify_lists(lists, initial, current, seen, plan):
    expected = set(initial.users)
    require(set(lists) == set(map(str, plan["seeds"])), "种子缺失。")
    catalogs = (set(initial.catalog), set(current))
    for arms in lists.values():
        require(set(arms) == set(plan["arms"]), "对照组缺失。")
        for arm, rankings in arms.items():
            catalog = catalogs[arm in ("catalog", "both")]
            require(set(rankings) == expected, "出榜人群不一致。")
            for u, items in rankings.items():
                require(len(items) == len(set(items)) == plan["top_k"] and set(items) <= catalog
                        and not seen[u].intersection(items), "榜单越界、重复、不足或含已见视频。")


def diagnostics(targets, catalog, seen, lists, plan):
    users = sorted(targets)
    items = set(catalog)
    reachable = {u: len(items.intersection(targets[u])) for u in users}
    inside = sum(reachable.values())
    total = sum(map(len, targets.values()))
    none = sum(n == 0 for n in reachable.values())
    data = SimpleNamespace(users={"test": users}, catalog=catalog, seen=seen, targets={"test": targets},
                           target_times={"test": dict.fromkeys(users)}, fingerprint=evaluation.digest(targets),
                           protocol={"top_k": plan["top_k"], "counts": {"test": {}}})
    per_seed = {}
    vectors = {}
    for seed, rows in lists.items():
        ranker = SimpleNamespace(rank=lambda user, k: rows[user])
        result = evaluation.evaluate_rankings(data, ranker, bootstrap_samples=0)
        records = result["per_user"]
        hits = sum(r["hit_count"] for r in records)
        hit_users = sum(r["hit_count"] > 0 for r in records)
        vectors[seed] = [r["ndcg"] for r in records]
        per_seed[seed] = dict(ndcg=mean(vectors[seed]), recall=result["metrics"]["recall"],
                              hits=hits, missed=inside - hits, hit_users=hit_users,
                              missed_users=len(users) - none - hit_users)
    scores = [mean(values) for values in zip(*vectors.values(), strict=True)]
    # Recompute IDCG on reachable targets only for the conditional ranking diagnostic.
    def idcg(n):
        return fsum(1 / log2(i + 2) for i in range(min(n, plan["top_k"])))
    conditional = [score * idcg(len(targets[u])) / idcg(reachable[u])
                   for u, score in zip(users, scores, strict=True) if reachable[u]]
    result = dict(candidates=len(catalog), catalog_sha256=evaluation.digest(catalog),
                  users=len(users), targets=total, reachable=inside, unavailable=total - inside,
                  coverage=inside / total, no_candidate_users=none, conditional_users=len(users) - none,
                  conditional_ndcg=mean(conditional), ndcg=mean(scores),
                  recall=mean([s["recall"] for s in per_seed.values()]), seeds=per_seed)
    return result, vectors


def compare(left, right, plan):
    seeds = list(map(str, plan["seeds"]))
    values = [[b - a for a, b in zip(left[s], right[s], strict=True)] for s in seeds]
    deltas = [mean(group) for group in zip(*values, strict=True)]
    return dict(**estimate(deltas, plan), seeds=[mean(row) for row in values],
                gained=sum(d > 0 for d in deltas), lost=sum(d < 0 for d in deltas),
                tied=sum(d == 0 for d in deltas))


def analyze(initial, current, seen, targets, lists, plan):
    require(targets and set(targets) <= set(initial.users) and
            all(vs and len(vs) == len(set(vs)) and not seen[u].intersection(vs)
                for u, vs in targets.items()), "评估用户或目标错误。")
    verify_lists(lists, initial, current, seen, plan)
    arms, scores = {}, {}
    for arm in plan["arms"]:
        catalog = current if arm in ("catalog", "both") else initial.catalog
        rankings = {seed: rows[arm] for seed, rows in lists.items()}
        arms[arm], scores[arm] = diagnostics(targets, catalog, seen, rankings, plan)
    comparisons = [dict(left=a, right=b, **compare(scores[a], scores[b], plan)) for a, b in plan["contrasts"]]
    return dict(arms=arms, comparisons=comparisons)
