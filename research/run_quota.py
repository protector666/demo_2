"""Aggregate the quota trial or independently regenerate a pinned download."""
import argparse
import json
from pathlib import Path
import sys
import threadpoolctl

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/"backend")]
from research import retrieval_data as rd
from research.fusion_analysis import limits
from research.measure_retrieval import generate, require, vk
from research.retrieval_analysis import score, summarize, verdict
from research.measure_quota import batch
from research import quota_index as qi
from research.quota_analysis import audit, prior_loss, regressions, timing
from research.run_fusion import read
from research.run_weekly import write


def compute(data, source, previous=None, measured=None, saved=None):
    plan = qi.locked_plan()
    initial, sample = rd.fd.cohort(data,source,plan,exclude_retrieval=True)
    if saved:
        raw, tables = saved, generate(initial,source,plan,run_batch=batch)
    else:
        raw = read(measured/"timings.json")
        require(read(measured/"sample.json")==sample, "抽样凭证不符。")
        tables = (read(measured/f"lists-{w[0]-1}.json") for w in plan["windows"])
    costs = timing(raw["windows"],plan,sample["warm"])
    windows, records = [], []
    for w,table in zip(raw["windows"],tables,strict=True):
        print("score",w["weeks"],flush=True)
        item, rows = score(initial,source,w,table,plan,audit=audit)
        windows.append(item)
        records.append(rows)
    overall = summarize(records,plan)
    gates = limits(windows,costs,plan)
    prior = prior_loss(data,source,previous)
    vk.verify_inputs(data,source,plan)
    return dict(plan=plan,plan_sha256=qi.PLAN_SHA,sample=sample,windows=windows,pooled=overall,
                prior=prior,regressions=regressions(records,plan),costs=costs,gates=gates,measured_at=raw["measured_at"],environment=raw["environment"],
                decision=verdict(overall["comparisons"][0],gates,plan["minimum_gain"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data",required=True,type=Path)
    parser.add_argument("--source",type=Path,default=vk.vk_ingestion.default_source_root())
    parser.add_argument("--previous",type=Path,help="Optional stage 23 lists, otherwise regenerate")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--measured",type=Path)
    mode.add_argument("--verify",type=Path)
    args = parser.parse_args()
    saved = read(args.verify) if args.verify else None
    if args.verify:
        require(rd.fd.evaluation.digest(saved)==rd.fd.weekly_routes.QUOTA_SHA, "名额报告凭证不符。")
    with threadpoolctl.threadpool_limits(limits=1):
        result = compute(args.data,args.source,args.previous,args.measured,saved)
    if args.verify:
        require(saved==result, "复算与报告不符。")
    else:
        write(args.measured/"report.json",result)
    print(json.dumps(dict(sha256=rd.fd.evaluation.digest(result),decision=result["decision"],
                          users=result["pooled"]["users"],primary=result["pooled"]["comparisons"][0])))


if __name__ == "__main__":
    main()
