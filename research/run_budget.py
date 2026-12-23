"""Verify both cohorts and account for all costs before testing the primary gain."""
import argparse
import json
from pathlib import Path
from statistics import median
import sys

import threadpoolctl

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from research import fusion_data as fd
from research.cadence_analysis import pool
from research.fusion_analysis import groups, limits, score
from research.measure_budget import PLAN_SHA, generate, locked_plan, order
from research.miss_attribution import replay
from research.run_fusion import read
from research.run_weekly import write


def timing(windows, plan, calls):
    spec = plan["timing"]
    policies = plan["policies"]
    fd.require([w["weeks"] for w in windows] == plan["windows"], "窗口不全。")
    costs = {k:[0]*spec["repeats"] for k in policies}
    for w in windows:
        end = w["weeks"][0]-1
        fd.require(len(w["runs"]) == spec["repeats"]+1, "轮次不符。")
        for i,r in enumerate(w["runs"]):
            ns = r["ns"]
            fd.require(r["order"] == order(plan,i) and r["calls"] == calls and
                       r["rankings"] == w["rankings"][str(spec["seed"])] and
                       set(ns) == {"prepare","heat","fit",*("serve_"+k for k in policies)} and
                       all(type(v) is int and v>0 for v in ns.values()), "计时或调用路径不符。")
            if i:
                for k,schedule in policies.items():
                    costs[k][i-1] += (ns["prepare"] + ns["heat"] + ns["serve_"+k]
                                      + (ns["fit"] if end in schedule else 0))
    return {k:dict(passes_ms=[t/1e6 for t in runs],median_ms=median(runs)/1e6,
                   calls=calls[k]*len(windows),fits=len(policies[k])) for k,runs in costs.items()}


def decision(pair, gates, minimum):
    if not all(gates[k]["eligible"] for k in (pair["left"],pair["right"])):
        return "ineligible"
    ci = pair["interval"]
    return "supported" if ci and ci[0] > minimum else "insufficient"


def compute(data, source, measured=None, saved=None):
    plan = locked_plan()
    initial, sample = fd.cohort(data,source,plan,exclude_fusion=True)
    if saved:
        raw, tables = saved, generate(initial,source,plan)
    else:
        raw = read(measured/"timings.json")
        fd.require(sample == read(measured/"sample.json"), "独立样本不符。")
        tables = (read(measured/f"lists-{w[0]-1}.json") for w in plan["windows"])
    selected = sum(len(initial.positives[u])>=plan["minimum_history"] for u in initial.users)
    calls = dict(heat=0,once=sample["warm"],select_once=selected,
                 rolling=sample["warm"],select_rolling=selected)
    costs = timing(raw["windows"],plan,calls)
    windows, records = [], []
    for w,lists in zip(raw["windows"],tables,strict=True):
        if not windows:
            fd.require(all(r["once"] == r["rolling"] and r["select_once"] == r["select_rolling"]
                           for r in lists.values()), "相同训练时点的分配不同。")
        receipt = {k:w[k] for k in ("weeks","rankings","runs")}
        item, rows = score(initial,source,receipt,lists,plan,all_constrained=True)
        records.append(rows)
        windows.append(item)
    overall = pool(records,plan,count_misses=True)
    bands = groups(initial,records,plan)
    fd.require(sum(b["users"] for b in bands) == overall["users"], "分组人数不闭合。")
    gates = limits(windows,costs,plan)
    audit = replay(data,source)
    fd.vk.verify_inputs(data,source,plan)
    return dict(plan=plan,plan_sha256=PLAN_SHA,sample=sample,windows=windows,pooled=overall,bands=bands,
                attribution=audit,costs=costs,gates=gates,
                decision=decision(overall["comparisons"][0],gates,plan["minimum_gain"]),
                measured_at=raw["measured_at"],environment=raw["environment"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data",type=Path,required=True)
    parser.add_argument("--source",type=Path,default=fd.vk.vk_ingestion.default_source_root())
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--measured",type=Path)
    mode.add_argument("--verify",type=Path)
    args = parser.parse_args()
    saved = read(args.verify) if args.verify else None
    if args.verify:
        fd.require(fd.evaluation.digest(saved)==fd.weekly_routes.BUDGET_SHA, "预算报告不符。")
    with threadpoolctl.threadpool_limits(limits=1):
        result = compute(args.data,args.source,args.measured,saved)
    if args.verify:
        fd.require(saved == result, "两批用户重放结果与报告不符。")
    else:
        write(args.measured/"report.json",result)
    print(json.dumps(dict(sha256=fd.evaluation.digest(result), users=result["pooled"]["users"],
                          decision=result["decision"],primary=result["pooled"]["comparisons"][0])))


if __name__ == "__main__":
    main()
