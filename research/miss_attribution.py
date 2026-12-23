"""Replay stage 21. Keep loss from ordinary ranking separate from constraint displacement."""
from collections import Counter, defaultdict

from research import fusion_data as fd
from research.cadence_data import history, refit

STAGES = ("outside","retrieval","fusion","rank","displaced","hit")


def classify(goals, catalog, heat, bpr, fused, delivered, k):
    union = set(heat) | set(bpr)
    pool, raw, final = set(fused), set(fused[:k]), set(delivered)
    fd.require(final <= pool <= union and len(final) == k, "分配榜单不属于融合池。")
    counts = Counter()
    for v in goals:
        if v not in catalog:
            counts["outside"] += 1
        elif v not in union:
            counts["retrieval"] += 1
        elif v not in pool:
            counts["fusion"] += 1
        elif v in final:
            counts["hit"] += 1
            counts["rescued"] += int(v not in raw)
        elif v in raw:
            counts["displaced"] += 1
        else:
            counts["rank"] += 1
    fd.require(sum(counts[k] for k in STAGES) == len(goals) and
               counts["hit"]-counts["rescued"]+counts["displaced"] == len(raw.intersection(goals)),
               "目标分解不闭合。")
    return counts


def summarize(rows, users):
    totals, deepest = Counter(), Counter()
    for u in users:
        row = rows[u]
        totals.update(row)
        deepest[next(k for k in reversed(STAGES) if row[k])] += 1
    return dict(users=len(users), events=sum(totals[k] for k in STAGES),
                stages={k:totals[k] for k in STAGES}, rescued=totals["rescued"],
                deepest={k:deepest[k] for k in STAGES})


def replay(data, source):
    report = fd.weekly_routes.fusion_report()
    plan = report["plan"]
    initial, sample = fd.cohort(data,source,plan)
    fd.require(sample == report["sample"], "旧样本不一致。")
    records, hit = [], set()
    pooled = defaultdict(Counter)
    for w in report["windows"]:
        span = w["weeks"]
        end = span[0]-1
        frame = history(initial,source,end)
        seen, catalog = fd.prepare(frame,end)
        authors = fd.author_map(source,catalog)
        goals, flow = fd.prior.future_targets(fd.vk.read_weeks(source,span,set(seen)),span,initial.users,seen)
        fd.require(flow == w["flow"] and fd.evaluation.digest(goals) == w["targets_sha256"] and
                   fd.evaluation.digest(catalog) == w["catalog_sha256"] and
                   fd.evaluation.digest(authors) == w["authors_sha256"], "历史目标或目录不符。")
        depth,k = plan["depth"],plan["top_k"]
        heat = fd.heat_lists(frame,end,seen,catalog,initial.users,depth)
        safe_heat = fd.allocate(heat,authors,plan)
        available = set(catalog)
        for seed in plan["seeds"]:
            print("replay",end,seed,flush=True)
            model = refit(frame,end,seed,plan)
            bpr = {u:model.rank(u,depth) for u in initial.users}
            blend = {u:fd.fuse(heat[u],bpr[u],plan["heat_weight"],plan["offset"],depth) for u in initial.users}
            safe = fd.allocate(blend,authors,plan)
            hashes = {name:fd.evaluation.digest({u:v[:k] for u,v in pool.items()})
                      for name,pool in dict(heat=heat,bpr=bpr,blend=blend,safe_heat=safe_heat,safe_blend=safe).items()}
            fd.require(hashes == w["rankings"][str(seed)], "重放榜单与原报告不一致。")
            rows = {}
            for u,items in goals.items():
                rows[u] = classify(items,available,heat[u],bpr[u],blend[u],safe[u],k)
                pooled[u].update(rows[u])
                if rows[u]["hit"] or set(items).intersection(safe_heat[u]):
                    hit.add(u)
            records.append((span,seed,rows))
    missed = set(pooled)-hit
    fd.require(fd.evaluation.digest(sorted(pooled)) == report["pooled"]["users_sha256"] and
               len(missed) == report["pooled"]["comparisons"][0]["both_missed"], "双侧未命中不符。")

    def scopes(rows):
        return dict(all=summarize(rows,set(rows)),missed=summarize(rows,missed.intersection(rows)))

    return dict(pooled=scopes(pooled), slices=[dict(weeks=w,seed=s,**scopes(rows)) for w,s,rows in records],
                missed_sha256=fd.evaluation.digest(sorted(missed)))
