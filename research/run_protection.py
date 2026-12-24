"""Aggregate a protected promotion trial or independently regenerate a pinned download."""
import argparse
from functools import partial
import json
from pathlib import Path
import sys
import threadpoolctl

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/"backend")]
from research import retrieval_data as rd
from research.fusion_analysis import limits
from research.measure_retrieval import generate, require, vk
from research.retrieval_analysis import score, summarize
from research.measure_rerank import measure
from research.protection import run_batch, locked_plan, PLAN_SHA
from research.rerank_analysis import attach, timing
from research.protection_analysis import audit, assess
from research.run_fusion import read
from research.run_weekly import write


def compute(data, source, measured=None, saved=None):
    plan = locked_plan()
    initial, sample = rd.fd.cohort(data,source,plan,exclude_rerank=True)
    if saved:
        raw, tables = saved, generate(initial,source,plan,run_batch=run_batch)
    else:
        raw = read(measured/"timings.json")
        require(read(measured/"sample.json")==sample, "抽样凭证不符。")
        tables = (read(measured/f"lists-{w[0]-1}.json") for w in plan["windows"])
    costs = timing(raw["windows"],plan,sample["warm"])
    windows, records, people, gains = [], [], [], []
    for w,table in zip(raw["windows"],tables,strict=True):
        print("score",w["weeks"],flush=True)
        end = w["weeks"][0]-1
        seeds = rd.anchors(rd.history(initial,source,end),plan["anchors"])
        persons, changes = {}, {}
        check = partial(audit,seeds=seeds,by_person=persons,changes=changes,source=source,end=end)
        gains.append(changes)
        item, rows = score(initial,source,w,table,plan,audit=check)
        attach(item,[rows],[persons])
        people.append(persons)
        windows.append(item)
        records.append(rows)
    overall = summarize(records,plan)
    gates = limits(windows,costs,plan)
    attach(overall,records,people)
    vk.verify_inputs(data,source,plan)
    return dict(plan=plan,plan_sha256=PLAN_SHA,sample=sample,windows=windows,pooled=overall,
                costs=costs,gates=gates,measured_at=raw["measured_at"],environment=raw["environment"],
                decision=assess(overall,windows,gates,plan,gains))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data",required=True,type=Path)
    parser.add_argument("--source",type=Path,default=vk.vk_ingestion.default_source_root())
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output",type=Path)
    mode.add_argument("--measured",type=Path)
    mode.add_argument("--verify",type=Path)
    args = parser.parse_args()
    if args.output:
        return measure(args.data,args.source,args.output,locked_plan(),run_batch,exclude_rerank=True)
    saved = read(args.verify) if args.verify else None
    if args.verify:
        require(rd.fd.evaluation.digest(saved)==rd.fd.weekly_routes.PROTECTION_SHA, "保护报告凭证不符。")
    with threadpoolctl.threadpool_limits(limits=1):
        result = compute(args.data,args.source,args.measured,saved)
    if args.verify:
        require(saved==result, "复算与报告不符。")
    else:
        write(args.measured/"report.json",result)
    print(json.dumps(dict(sha256=rd.fd.evaluation.digest(result),decision=result["decision"],
                          users=result["pooled"]["users"],primary=result["pooled"]["comparisons"][0])))


if __name__ == "__main__":
    main()
