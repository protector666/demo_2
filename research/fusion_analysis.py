"""Audit complete delivery lists separately from relevance scores on eligible users."""
from collections import Counter, defaultdict
from statistics import median
from types import SimpleNamespace

from research.cadence_analysis import pool, summary
from research.cadence_data import history, prior
from research.fusion_data import author_map, evaluation, prepare, require, vk
from research.measure_fusion import PATHS, order


def exposure(rows, users, seen, authors, k, cap=None):
    n = len(users)
    require(n > 1 and set(users) == set(rows), "出榜用户不一致。")
    counts = Counter()
    distinct = 0
    for u, items in rows.items():
        require(len(items) == len(set(items)) == k and not seen[u].intersection(items)
                and all(v in authors for v in items), "榜单长度、候选或过滤错误。")
        distinct += len({authors[v] for v in items})
        counts.update(items)
    if cap is not None:
        require(max(counts.values()) <= int(cap*n) and distinct == n*k, "分配上限或作者去重失效。")
    # Each item appearing c times contributes c*(c-1)/2 pairwise intersections.
    return dict(top_share=sum(c for _,c in counts.most_common(k))/(n*k),
                distinct=len(counts), coverage=len(counts)/len(authors), author_ratio=distinct/(n*k),
                diversity=1-sum(c*(c-1) for c in counts.values())/(k*n*(n-1)))


def timing(windows, plan):
    spec = plan["timing"]
    require([w["weeks"] for w in windows] == plan["windows"], "窗口不全。")
    totals = {k:[0]*spec["repeats"] for k in PATHS}
    for w in windows:
        require(len(w["runs"]) == spec["repeats"]+1, "计时轮次不符。")
        for i, r in enumerate(w["runs"]):
            require(r["order"] == order(plan,i) and r["bpr_first"] == bool(i%2) and
                    r["rankings"] == w["rankings"][str(spec["seed"])], "计时顺序或榜单不符。")
            ns = r["ns"]
            require(set(ns) == {"prepare","heat","bpr","fit","blend",*("out_"+k for k in PATHS)}
                    and all(type(v) is int and v>0 for v in ns.values()), "计时原值不符。")
            if i:
                for k, path in PATHS.items():
                    totals[k][i-1] += sum(ns[p] for p in ["prepare",*path,"out_"+k])
    return {k:dict(passes_ms=[x/1e6 for x in runs], median_ms=median(runs)/1e6) for k,runs in totals.items()}


def limits(windows, costs, plan):
    thresholds = plan["limits"]
    result = {}
    for k in plan["policies"]:
        records = [row[k] for w in windows for row in w["exposure"].values()]
        worst = {m:(max if m=="top_share" else min)(r[m] for r in records)
                 for m in ("top_share","coverage","diversity","author_ratio")}
        checks = {m:v <= thresholds["max_top_share"] if m=="top_share" else v >= thresholds["min_"+m]
                  for m,v in worst.items()}
        checks["budget"] = costs[k]["median_ms"] <= thresholds["budget_ms"]
        result[k] = dict(worst=worst, checks=checks, eligible=all(checks.values()))
    return result


def verdict(primary, gates):
    if not all(gates[k]["eligible"] for k in (primary["left"],primary["right"])):
        return "ineligible"
    ci = primary["interval"]
    if not ci or ci[0] <= 0 <= ci[1]:
        return "uncertain"
    return primary["right"] if ci[0] > 0 else primary["left"]


def score(initial, source, w, tables, plan, *, all_constrained=False):
    span = w["weeks"]
    end = span[0]-1
    frame = history(initial,source,end)
    seen,catalog = prepare(frame,end)
    authors = author_map(source,catalog)
    targets,flow = prior.future_targets(vk.read_weeks(source,span,set(seen)),span,initial.users,seen)
    users = sorted(targets)
    target_sha = evaluation.digest(targets)
    proto = SimpleNamespace(users={"test":users}, catalog=catalog, seen=seen, targets={"test":targets},
                            target_times={"test":dict.fromkeys(users)}, fingerprint=target_sha,
                            protocol={"top_k":plan["top_k"], "counts":{"test":flow}})
    hashes = {s:{k:evaluation.digest(v) for k,v in r.items()} for s,r in tables.items()}
    require(hashes == w["rankings"] and set(tables) == set(map(str,plan["seeds"])) and
            all(set(v)==set(plan["policies"]) for v in tables.values()) and
            all(len({r[k] for r in hashes.values()}) == 1 for k in (("heat",) if all_constrained else ("heat","safe_heat"))), "榜单摘要或种子错误。")
    exposure_rows = {s:{} for s in tables}
    scores, recalls = {}, {}
    for name in plan["policies"]:
        nd, rc = defaultdict(list), defaultdict(list)
        for seed in map(str,plan["seeds"]):
            rows = tables[seed][name]
            exposure_rows[seed][name] = exposure(rows, initial.users, seen, authors, plan["top_k"],
                                                  plan["cap"] if all_constrained or name.startswith("safe_") else None)
            ranker = SimpleNamespace(rank=lambda u,k:rows[u])
            for item in evaluation.evaluate_rankings(proto,ranker,bootstrap_samples=0)["per_user"]:
                nd[item["user_id"]].append(item["ndcg"])
                rc[item["user_id"]].append(item["recall"])
        scores[name],recalls[name] = nd,rc
    return dict(**w, **summary(scores,recalls,plan,count_misses=True), exposure=exposure_rows, candidates=len(catalog),
                catalog_sha256=evaluation.digest(catalog), targets_sha256=target_sha,
                history_rows=len(frame), authors_sha256=evaluation.digest(authors), flow=flow), (scores,recalls)


def groups(initial, records, plan):
    bands = []
    for lo,hi in plan["bands"]:
        ids = {u for u in initial.users if lo <= len(initial.positives[u]) and
               (hi is None or len(initial.positives[u]) <= hi)}
        filtered = [tuple({k:{u:row for u,row in v.items() if u in ids} for k,v in cols.items()}
                          for cols in record) for record in records]
        eligible = any(s["heat"] for s,_ in filtered)
        bands.append(dict(minimum=lo,maximum=hi,warm=len(ids),
                          **(pool(filtered,plan,count_misses=True) if eligible else {"users":0})))
    return bands
