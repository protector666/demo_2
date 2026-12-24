"""Paired hit accounting, delivered regressions and full-path clocks."""
from collections import Counter, defaultdict
from statistics import median

from research.measure_rerank import order, require, rerank
from research.weekly_analysis import mean

COMMON = ("prepare","catalog","positives","heat","anchors","authors","pairs")


def timing(windows, plan, warm):
    keys, parents = plan["policies"], plan["parents"]
    n = plan["timing"]["repeats"]
    require([w["weeks"] for w in windows]==plan["windows"], "重排计时窗口不符。")
    expected = {*COMMON, *("retrieve_"+k for k in plan["schedules"]),
                *("rerank_"+k for k in parents), *("allocate_"+k for k in keys)}
    totals = {k:[Counter() for _ in range(n)] for k in keys}
    for w in windows:
        require(len(w["runs"])==n+1, "计时轮次不符。")
        base = w["runs"][0]
        require(set(base["fills"])==set(plan["schedules"]), "来源不完整。")
        for k,used in base["fills"].items():
            slots = Counter((plan["schedules"][k]*plan["depth"])[:plan["depth"]])
            require(set(used)==set("HAP") and sum(used.values())==warm*plan["depth"]
                    and all(type(v) is int and v>=0 for v in used.values())
                    and all(used[c]<=warm*slots[c] for c in "AP"), "实际来源不符。")
        for i,run in enumerate(w["runs"]):
            ns = run["ns"]
            require(set(ns)==expected and all(type(v) is int and v>0 for v in ns.values())
                    and run["order"]==order(plan,i) and set(run["hashes"])==set(keys)
                    and run["fills"]==base["fills"] and run["hashes"]==base["hashes"],
                    "时钟、顺序或榜单不符。")
            if i:
                for k in keys:
                    totals[k][i-1].update(common=sum(ns[m] for m in COMMON),
                        retrieve=ns["retrieve_"+parents.get(k,k)],rerank=ns.get("rerank_"+k,0),
                        allocate=ns["allocate_"+k])
    result = {}
    for k,rows in totals.items():
        passes = [sum(r.values())/1e6 for r in rows]
        result[k] = dict(median_ms=median(passes),passes_ms=passes,
                         parts_ms={m:[r[m]/1e6 for r in rows] for m in rows[0]})
    return result


def promotions(base, trial, targets, local, authors, seeds):
    pools = base["pools"]
    require(rerank(pools,local,authors,seeds)==trial["pools"], "固定候选重排不符。")
    result = Counter(moved=0,available=0,selected=0,delivered=0,already=0)
    for u,row in pools.items():
        goals = set(targets.get(u,()))-local
        result["available"] += len(goals.intersection(row[10:50]))
        v = trial["pools"][u][2]
        if v!=row[2]:
            result["moved"] += 1
            if v in goals:
                result["selected"] += 1
                if v in trial["lists"][u]:
                    result["delivered"] += 1
                    result["already"] += int(v in base["lists"][u])
    return dict(result)


def paired_hits(a, b, small):
    result = {}
    for key in ("local","new"):
        counts = Counter(kept=0,gained=0,lost=0)
        for u in a:
            x,y = a[u],b[u]
            if key=="local":
                x,y = x & small,y & small
            else:
                x,y = x-small,y-small
            counts.update(kept=len(x&y),gained=len(y-x),lost=len(x-y))
        result[key] = dict(counts)
    return result


def hit_ledger(goals, small, tables, plan, counts, by_person):
    hits = {k:{u:set(g).intersection(table["lists"][u]) for u,g in goals.items()}
            for k,table in tables.items()}
    by_person.update({u:{k:len(v[u]) for k,v in hits.items()} for u in goals})
    pairs = []
    for left,right in plan["contrasts"]:
        row = paired_hits(hits[left],hits[right],small)
        for k,m in ((left,"lost"),(right,"gained")):
            require(sum(v["kept"]+v[m] for v in row.values())==counts[k]["hits"] and
                    row["new"]["kept"]+row["new"][m]==counts[k]["new_hits"], "命中未闭合。")
        pairs.append(row)
    return pairs, hits


def audit(goals, small, authors, tables, plan, counts, seeds, by_person):
    pairs,_ = hit_ledger(goals,small,tables,plan,counts,by_person)
    moves = {k:promotions(tables[v],tables[k],goals,small,authors,seeds)
             for k,v in plan["parents"].items()}
    return dict(pairs=pairs,moves=moves)


def attach(scope, records, by_person):
    grouped = defaultdict(list)
    for record,hit_counts in zip(records,by_person,strict=True):
        for u,row in record.items():
            grouped[u].append((row,hit_counts[u]))
    for pair in scope["comparisons"]:
        left,right = pair["left"],pair["right"]
        losses = Counter(fewer=0,same=0,more=0)
        for values in grouped.values():
            if mean([r[right]["ndcg"] for r,_ in values]) < mean([r[left]["ndcg"] for r,_ in values]):
                change = sum(h[right]-h[left] for _,h in values)
                losses["fewer" if change<0 else "more" if change>0 else "same"] += 1
        require(sum(losses.values())==pair["ndcg"]["lost"], "退化人数不符。")
        pair["regressions"] = dict(losses)


def decision(overall, windows, gates, minimum):
    primary = overall["comparisons"][0]
    eligible = all(gates[primary[k]]["eligible"] for k in ("left","right"))
    def above(pair, threshold):
        ci = pair["ndcg"]["interval"]
        return bool(ci and ci[0]>threshold)
    stable = [above(w["comparisons"][0],-minimum) for w in windows]
    return dict(eligible=eligible,supported=eligible and above(primary,minimum),
                by_window=stable,stable=all(stable))
