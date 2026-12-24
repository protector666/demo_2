"""Select a proposal using only pre-cutoff evidence and preserve the full candidate set."""
from bisect import bisect_left
from collections import Counter
from functools import partial
import json

from research.measure_rerank import ROOT, batch, promoted_index, rd, require

PLAN_SHA = "2c79381ab10eee2bea235433b555ab364d53ae1e264d7532c4bef8db51768266"


def locked_plan():
    path = ROOT/"docs/protection-plan.json"
    require(rd.fd.pipeline.sha256_file(path)==PLAN_SHA, "收益保护方案已改变。")
    return json.loads(path.read_bytes())


def supported(item, anchors, pairs, minimum):
    # Each CSR neighbour row is sorted. Support counts anchors, not edge weights.
    rank = pairs.rank[item]
    found = 0
    for v in set(anchors):
        i = pairs.rank[v]
        lo,hi = pairs.offset[i:i+2]
        pos = bisect_left(pairs.items,rank,int(lo),int(hi))
        if pos<hi and pairs.items[pos]==rank:
            found += 1
            if found>=minimum:
                return True
    return False


def proposal(row, local, authors, anchors, pairs, minimum):
    i = promoted_index(row,local,authors,anchors)
    if i is None:
        return None,"absent"
    if any(authors[v]==authors[row[i]] for v in anchors):
        return i,"author"
    if supported(row[i],anchors,pairs,minimum):
        return i,"co"
    return i,"weak"


def promote(pools, local, authors, seeds, pairs, plan, key, *, audit=None):
    destination = plan["positions"][key]-1
    result = {}
    for u,row in pools.items():
        if key=="fixed" and audit is None:
            i = promoted_index(row,local,authors,seeds[u])
            trigger = i is not None
        else:
            i,reason = proposal(row,local,authors,seeds[u],pairs,plan["protection"]["min_anchors"])
            trigger = i is not None and (key=="fixed" or reason!="weak")
            if audit is not None:
                audit[u] = (reason,row[i] if trigger else None)
        out = row.copy()
        if trigger:
            out.insert(destination,out.pop(i))
        result[u] = out
    return result


run_batch = partial(batch,transform=promote)


def trace(key, base, trial, targets, local, authors, seeds, pairs, plan):
    flags = {}
    expected = promote(base["pools"],local,authors,seeds,pairs,plan,key,audit=flags)
    require(expected==trial["pools"], "提案、插入顺序或回退不符。")
    counts = Counter(absent=0,author=0,co=0,weak=0,moved=0,in_list=0,selected=0,
                     delivered=0,already=0,indirect=0)
    for u,(reason,item) in flags.items():
        counts[reason] += 1
        if item is None:
            counts["indirect"] += int(base["lists"][u]!=trial["lists"][u])
            continue
        counts["moved"] += 1
        hit = item in targets.get(u,())
        served = item in trial["lists"][u]
        counts["in_list"] += int(served)
        counts["selected"] += int(hit)
        counts["delivered"] += int(hit and served)
        counts["already"] += int(hit and served and item in base["lists"][u])
    return dict(counts)
