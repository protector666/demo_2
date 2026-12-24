"""Account for each policy path and audit where newly reachable positives disappear."""
from collections import Counter, defaultdict
from statistics import median

from research import retrieval_data as rd
from research.measure_quota import evaluation, order, require, vk
from research.weekly_analysis import mean

COMMON = ("prepare","catalog","positives","popularity","anchors","author_index")


def timing(windows, plan, warm):
    keys = plan["policies"]
    repeats = plan["timing"]["repeats"]
    require([w["weeks"] for w in windows]==plan["windows"], "计时窗口不符。")
    expected = {*COMMON,"needed","legacy","compact",*("retrieve_"+k for k in keys),
                *("allocate_"+k for k in keys)}
    sums = {k:[Counter() for _ in range(repeats)] for k in keys}
    fills = {k:Counter() for k in keys}
    for w in windows:
        require(len(w["runs"])==repeats+1, "计时轮次不符。")
        base = w["runs"][0]
        for i,run in enumerate(w["runs"]):
            ns = run["ns"]
            require(set(ns)==expected and all(type(t) is int and t>0 for t in ns.values())
                    and run["order"]==order(plan,i) and run["hashes"]==base["hashes"]
                    and set(run["hashes"])==set(keys) and run["hashes"]["legacy"]==run["hashes"]["balanced"]
                    and run["index_order"]==(["compact","legacy"] if i%2 else ["legacy","compact"])
                    and run["fills"]==base["fills"] and set(run["fills"])==set(keys)
                    and run["fills"]["legacy"]==run["fills"]["balanced"], "时钟、顺序或榜单发生变化。")
            for k in keys:
                if not i:
                    used = run["fills"][k]
                    slots = Counter((plan["schedules"][k]*plan["depth"])[:plan["depth"]])
                    require(set(used)==set("HAP") and all(type(v) is int and v>=0 for v in used.values())
                            and sum(used.values())==warm*plan["depth"]
                            and all(used[ch]<=warm*slots[ch] for ch in "AP"), "召回名额不符。")
                    fills[k].update(used)
                    continue
                index_ns = 0 if k=="author" else ns["needed"]+ns["legacy" if k=="legacy" else "compact"]
                sums[k][i-1].update(common=sum(ns[t] for t in COMMON),index=index_ns,
                                    retrieve=ns["retrieve_"+k],allocate=ns["allocate_"+k])
    costs = {}
    for k,rows in sums.items():
        passes = [sum(r.values())/1e6 for r in rows]
        costs[k] = dict(passes_ms=passes,median_ms=median(passes),fills=dict(fills[k]),
                        parts_ms={m:[r[m]/1e6 for r in rows] for m in rows[0]})
    return costs


def trace(pools, lists, goals, small, authors, plan):
    # Ranks refer to the pre-allocation pool. Rescues are a subset of delivered hits.
    bands = {name:dict(retrieved=0,hits=0) for name in ("1-10","11-50","51-100","101-200")}
    losses = Counter(cap=0,author=0,rotation=0)
    served = Counter()
    limit = int(len(pools)*plan["cap"])
    for u in sorted(pools,key=lambda u:(rd.fd.key(21063,u),u)):
        row = lists[u]
        goals_new = set(goals.get(u,()))-small
        for item in goals_new.intersection(pools[u]):
            pos = pools[u].index(item)+1
            key = "1-10" if pos<=10 else "11-50" if pos<=50 else "51-100" if pos<=100 else "101-200"
            bands[key]["retrieved"] += 1
            if item in row:
                bands[key]["hits"] += 1
            elif pos<=10:
                earlier = set(pools[u][:pos-1]).intersection(row[:9])
                # Once nine slots are full, the tenth uses a separate scan.
                if len(earlier)==9:
                    losses["rotation"] += 1
                elif served[item]>=limit:
                    losses["cap"] += 1
                else:
                    require(authors[item] in {authors[v] for v in earlier}, "未解释的名额损失。")
                    losses["author"] += 1
        served.update(row)
    first = bands["1-10"]
    require(first["retrieved"]-first["hits"]==sum(losses.values()), "原前十移除不闭合。")
    return dict(bands=bands,removed=dict(losses))


def audit(goals, small, authors, tables, plan, counts):
    result = {}
    for name,table in tables.items():
        losses = trace(table["pools"],table["lists"],goals,small,authors,plan)
        for metric in ("retrieved","hits"):
            require(sum(r[metric] for r in losses["bands"].values())==counts[name]["new_"+metric],
                    "新增目标计数不符。")
        result[name] = losses
    return result


def prior_loss(data, source, previous):
    from research.measure_retrieval import generate
    from research.run_fusion import read
    report = rd.fd.weekly_routes.retrieval_report()
    plan = report["plan"]
    initial, sample = rd.fd.cohort(data,source,plan,exclude_budget=True)
    require(sample==report["sample"], "前期样本不符。")
    batches = ((read(previous/f"lists-{w[0]-1}.json") for w in plan["windows"]) if previous
               else generate(initial,source,plan))
    windows = []
    for w,tables in zip(report["windows"],batches,strict=True):
        span = w["weeks"]
        end = span[0]-1
        seen, local = rd.fd.prepare(rd.history(initial,source,end),end)
        goals,_ = rd.fd.prior.future_targets(vk.read_weeks(source,span,set(seen)),span,initial.users,seen)
        authors = rd.fd.author_map(source,rd.catalog(rd.wider(source,end)[0]))
        table = tables["mixed"]
        require(evaluation.digest(table)==w["runs"][0]["hashes"]["mixed"]
                and evaluation.digest(goals)==w["targets_sha256"] and evaluation.digest(local)==w["local_sha256"]
                and evaluation.digest(authors)==w["authors_sha256"]
                and rd.fd.allocate(table["pools"],authors,plan)==table["lists"], "旧榜单或目标不符。")
        losses = audit(goals,set(local),authors,{"mixed":table},plan,w["counts"])
        windows.append(dict(weeks=span,losses=losses))
    return dict(users=report["pooled"]["users"],windows=windows)


def regressions(records, plan):
    left,right = plan["contrasts"][0]
    by_user = defaultdict(list)
    for record in records:
        for u,row in record.items():
            by_user[u].append(row)
    counts = Counter(recall_up=0,recall_same=0,recall_down=0)
    for rows in by_user.values():
        def delta(m):
            return mean([r[right][m] for r in rows])-mean([r[left][m] for r in rows])
        if delta("ndcg")<0:
            change = delta("recall200")
            counts["recall_up" if change>0 else "recall_down" if change<0 else "recall_same"] += 1
    return dict(counts)
