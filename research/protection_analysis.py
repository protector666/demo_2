"""Separate observed displacement from paired inference. Never offset lost local hits."""
from collections import Counter

from research.measure_rerank import qi, rd, require
from research.protection import trace
from research.rerank_analysis import hit_ledger
from research.weekly_analysis import estimate


def audit(goals, small, authors, tables, plan, counts, seeds, by_person, changes, source, end):
    ledger,hits = hit_ledger(goals,small,tables,plan,counts,by_person)
    # Reconstruct historical support independently of the measured lists.
    recent = rd.positives(rd.wider(source,end)[1])
    needed = {v for u in tables["early"]["pools"] for v in seeds[u]}
    index = qi.PairIndex(recent,plan["anchors"],needed,sorted(authors))
    moves = {}
    for k,base in plan["parents"].items():
        moves[k] = trace(k,tables[base],tables[k],goals,small,authors,seeds,index,plan)
        changes[k] = {u:len(hits[k][u]-small)-len(hits[base][u]-small) for u in goals}
    return dict(pairs=ledger,moves=moves)


def protection(local, limit):
    baseline = local["kept"]+local["lost"]
    allowance = baseline*limit//100
    return dict(baseline=baseline,allowance=allowance,
                rate=local["lost"]/baseline if baseline else None,
                passed=local["lost"]<=allowance if baseline else None)


def scope_summary(windows, index, plan):
    parts = {}
    for kind in ("local","new"):
        counts = Counter()
        for w in windows:
            counts.update(w["losses"]["pairs"][index][kind])
        parts[kind] = dict(counts,net=counts["gained"]-counts["lost"])
    changes = parts["local"]["net"]+parts["new"]["net"]
    return dict(**parts,total=changes,loss=protection(parts["local"],plan["protection"]["max_loss_percent"]))


def new_evidence(rows, key, plan):
    totals = Counter()
    for row in rows:
        totals.update(row[key])
    values = [totals[u] for u in sorted(totals)]
    changed = sum(v!=0 for v in values)
    result = estimate(values,plan)
    if changed<plan["protection"]["min_changed_users"]:
        result["interval"] = None
    return dict(**result,changed=changed,users=len(values),net=sum(values))


def assess(overall, windows, gates, plan, gains):
    decisions = {}
    for i,pair in enumerate(overall["comparisons"]):
        key = pair["right"]
        scopes = [pair,*(w["comparisons"][i] for w in windows)]
        for row,subset in zip(scopes,[windows,*([w] for w in windows)],strict=True):
            row["balance"] = scope_summary(subset,i,plan)
            ci = row["ndcg"]["interval"]
            row["quality"] = bool(ci and ci[0]>-plan["minimum_gain"])
            require(row["recall200"]["delta"]==0, "前移改变了候选召回。")
        evidence = new_evidence(gains,key,plan)
        require(evidence["users"]==overall["users"] and evidence["net"]==pair["balance"]["new"]["net"],
                "新增目标配对分母或差值不符。")
        ci = evidence["interval"]
        checks = dict(eligible=gates[pair["left"]]["eligible"] and gates[key]["eligible"],
                      loss=all(row["balance"]["loss"]["passed"] is True for row in scopes),
                      quality=all(row["quality"] for row in scopes),
                      total=pair["balance"]["total"]>0,new_gain=bool(ci and ci[0]>0))
        decisions[key] = dict(checks=checks,new_evidence=evidence,passed=all(checks.values()))
    primary = plan["contrasts"][0][1]
    return dict(primary=primary,supported=decisions[primary]["passed"],policies=decisions)
