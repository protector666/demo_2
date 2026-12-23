"""Account for entry, displacement and movement of hits in stage 19 Top 10 lists."""
from collections import Counter
from math import fsum, isclose, log2
import json

from research.cadence_data import evaluation, history, prior, require, vk, weekly_routes
from research.refresh_analysis import verify_lists

PAIRS = (("fixed", "catalog"), ("model", "both"))


def decompose(before, after, targets, old, k):
    """Positions use a common, all-target IDCG. An old hit can move down or leave, never both."""
    counts = Counter(dict(entrants=0, added=0, displaced=0, retained=0, lowered=0,
                          users_added=0, users_displaced=0, users_both=0))
    weights = [1 / log2(i + 2) for i in range(k)]
    parts = []
    for u, goals in targets.items():
        a, b = before[u], after[u]
        remaining = [v for v in b if v in old]
        require(len(a) == len(set(a)) == len(b) == len(set(b)) == k and set(a) <= old and
                remaining == a[:len(remaining)] and goals, "旧视频顺序、目标或榜单长度发生变化。")
        scale = fsum(weights[:len(goals)])
        aa = {v: weights[i]/scale for i,v in enumerate(a) if v in goals}
        bb = {v: weights[i]/scale for i,v in enumerate(b) if v in goals}
        added, lost, kept = bb.keys()-aa.keys(), aa.keys()-bb.keys(), aa.keys() & bb.keys()
        counts.update(entrants=k-len(remaining), added=len(added), displaced=len(lost),
                      retained=len(kept), lowered=sum(bb[v] < aa[v] for v in kept),
                      users_added=int(bool(added)), users_displaced=int(bool(lost)),
                      users_both=int(bool(added and lost)))
        parts.append((fsum(bb[v] for v in added), fsum(aa[v] for v in lost),
                      fsum(aa[v] - bb[v] for v in kept)))
    gains, losses, discount = [fsum(values)/len(targets) for values in zip(*parts, strict=True)]
    return dict(**counts, net=counts["added"]-counts["displaced"], gain=gains, loss=losses,
                discount=discount, delta=gains-losses-discount)


def competition(data, source, directory, plan):
    report = weekly_routes.refresh_report()
    require(evaluation.digest(report) == plan["previous_sha256"], "旧研究摘要不符。")
    initial, audit = prior.sample(data, source, report["plan"])
    require(audit == report["history"], "旧样本不符。")
    old = set(initial.catalog)
    results = []
    for w in report["windows"]:
        end = w["history_end"]
        frame = history(initial, source, end)
        seen = prior.seen_before(frame, end)
        future = vk.read_weeks(source, w["weeks"], set(seen))
        targets, flow = prior.future_targets(future, w["weeks"], initial.users, seen)
        lists = json.loads((directory / f"lists-{end}.json").read_bytes())
        hashes = {s:{k:evaluation.digest(v) for k,v in arms.items()} for s,arms in lists.items()}
        require(hashes == w["rankings"] and evaluation.digest(targets) == w["targets_sha256"]
                and flow == w["flow"] and evaluation.digest({u:sorted(v) for u,v in seen.items()}) == w["seen_sha256"],
                "旧榜单或对应目标不符。")
        verify_lists(lists, initial, set(frame.video_id), seen, report["plan"])
        pairs = []
        for left, right in PAIRS:
            rows = {}
            for seed, arms in lists.items():
                r = decompose(arms[left], arms[right], targets, old, plan["top_k"])
                a, b = [w["arms"][arm]["seeds"][seed] for arm in (left, right)]
                require(r["retained"] + r["displaced"] == a["hits"] and r["retained"] + r["added"] == b["hits"]
                        and isclose(r["delta"], b["ndcg"] - a["ndcg"], abs_tol=1e-14),
                        "新增、挤出与原始命中或 NDCG 差值不闭合。")
                rows[seed] = r
            pairs.append(dict(left=left, right=right, seeds=rows))
        results.append(dict(weeks=w["weeks"], users=len(targets), targets=flow["targets"],
                            targets_sha256=w["targets_sha256"], pairs=pairs))
    return results
