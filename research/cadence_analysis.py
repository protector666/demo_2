"""Score identical forecast populations, keeping repeated users together for inference."""
from collections import defaultdict
from types import SimpleNamespace

from research.cadence_data import checkpoint, evaluation, history, prepare, prior, require, vk
from research.weekly_analysis import estimate, mean


def check_rankings(initial, prepared, tables, w, plan):
    seen, fresh, _ = prepared
    old = set(initial.catalog)
    users = set(initial.users)
    slots = plan["slots"]
    k = plan["top_k"]
    hashes = {s:{p:evaluation.digest(rows) for p,rows in arms.items()} for s,arms in tables.items()}
    require(w["rankings"] == hashes and set(tables) == set(map(str, plan["seeds"])), "榜单或种子指纹不符。")
    expected = {u:prior.insert_fresh([], fresh, seen[u], slots, k) for u in users}
    for arms in tables.values():
        require(set(arms) == set(plan["policies"]), "缺少策略。")
        shared = {}
        for name, rows in arms.items():
            cp = checkpoint(plan, name, w["weeks"][0]-1)
            require(cp not in shared or shared[cp] == rows, "相同模型时点的榜单不同。")
            shared[cp] = rows
            require(set(rows) == users, "榜单用户不符。")
            for u, items in rows.items():
                require(len(items) == len(set(items)) == k and not seen[u].intersection(items)
                        and [items[i-1] for i in slots] == expected[u]
                        and sum(v in old for v in items) == k-len(slots), "补位、去重、目录或已见过滤错误。")
    require(len({h["recent"] for h in hashes.values()}) == 1, "近期热度策略不应随种子变化。")


def paired(users, scores, plan, count_misses=False):
    comparisons = []
    for left, right in plan["contrasts"]:
        vectors = [[b-a for a,b in zip(scores[left][u], scores[right][u], strict=True)] for u in users]
        deltas = [mean(row) for row in vectors]
        comparisons.append(dict(left=left, right=right, **estimate(deltas, plan),
                                seeds=[mean(v) for v in zip(*vectors, strict=True)],
                                gained=sum(v > 0 for v in deltas), lost=sum(v < 0 for v in deltas),
                                tied=sum(v == 0 for v in deltas)))
        if count_misses:
            # Nonnegative NDCG is zero exactly when every contributing list misses.
            comparisons[-1]["both_missed"] = sum(
                not any(scores[left][u]) and not any(scores[right][u]) for u in users)
    return comparisons


def summary(scores, recall, plan, *, count_misses=False):
    users = sorted(scores[next(iter(plan["policies"]))])
    require(users and all(set(scores[k]) == set(users) == set(recall[k]) for k in plan["policies"]),
            "各策略评分用户必须一致。")
    arms = {k:dict(ndcg=mean([mean(scores[k][u]) for u in users]),
                   recall=mean([mean(recall[k][u]) for u in users])) for k in plan["policies"]}
    return dict(users=len(users), users_sha256=evaluation.digest(users), arms=arms,
                comparisons=paired(users, scores, plan, count_misses))


def pool(records, plan, *, count_misses=False):
    def combine(index):
        combined = {}
        for policy in plan["policies"]:
            grouped = defaultdict(list)
            for record in records:
                for u, row in record[index][policy].items():
                    grouped[u].append(row)
            combined[policy] = {u:[mean(v) for v in zip(*rows, strict=True)] for u,rows in grouped.items()}
        return combined
    return summary(combine(0), combine(1), plan, count_misses=count_misses)


def score_window(initial, source, plan, w, tables):
    span = w["weeks"]
    end = span[0] - 1
    frame = history(initial, source, end)
    prepared = prepare(frame, end, initial.catalog)
    seen, fresh, _ = prepared
    require(len(frame) == w["rows"], "历史行数不符。")
    check_rankings(initial, prepared, tables, w, plan)
    catalog = sorted(set(initial.catalog) | set(fresh))
    future = vk.read_weeks(source, span, set(seen))
    targets, flow = prior.future_targets(future, span, initial.users, seen)
    users = sorted(targets)
    target_sha = evaluation.digest(targets)
    protocol = SimpleNamespace(users={"test":users}, catalog=catalog, seen=seen, targets={"test":targets},
                               target_times={"test":dict.fromkeys(users)}, fingerprint=target_sha,
                               protocol={"top_k":plan["top_k"], "counts":{"test":flow}})
    scores, recalls = {}, {}
    for name in plan["policies"]:
        nd, rc = defaultdict(list), defaultdict(list)
        for seed in plan["seeds"]:
            rows = tables[str(seed)][name]
            ranker = SimpleNamespace(rank=lambda u, k: rows[u])
            for item in evaluation.evaluate_rankings(protocol, ranker, bootstrap_samples=0)["per_user"]:
                nd[item["user_id"]].append(item["ndcg"])
                rc[item["user_id"]].append(item["recall"])
        scores[name], recalls[name] = nd, rc
    result = dict(**w, **summary(scores, recalls, plan), flow=flow, targets_sha256=target_sha,
                  catalog_sha256=evaluation.digest(catalog), candidates=len(catalog),
                  seen_sha256=evaluation.digest({u:sorted(v) for u,v in seen.items()}))
    return result, (scores, recalls)
