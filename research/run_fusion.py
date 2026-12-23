"""Aggregate the locked fusion experiment, or re-fit all seeded runs from an anonymous download."""
import argparse
import json
from pathlib import Path
import sys

import threadpoolctl

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from research import fusion_data as fd
from research.cadence_analysis import pool
from research.fusion_analysis import groups, limits, score, timing, verdict
from research.measure_fusion import generate
from research.run_weekly import write


def read(path):
    return json.loads(path.read_bytes())


def compute(data, source, measured=None, saved=None):
    plan = fd.locked_plan()
    initial, sample = fd.cohort(data,source,plan)
    if saved:
        raw = saved
        tables = generate(initial,source,plan)
    else:
        raw = read(measured/"timings.json")
        fd.require(sample == read(measured/"sample.json"), "样本不符。")
        tables = (read(measured/f"lists-{w[0]-1}.json") for w in plan["windows"])
    costs = timing(raw["windows"],plan)
    windows, records = [], []
    for w,lists in zip(raw["windows"],tables,strict=True):
        receipt = {k:w[k] for k in ("weeks","rankings","runs")}
        item, rows = score(initial,source,receipt,lists,plan)
        records.append(rows)
        windows.append(item)
    overall = pool(records,plan,count_misses=True)
    bands = groups(initial,records,plan)
    fd.require(sum(b["users"] for b in bands) == overall["users"], "分组人数不闭合。")
    gates = limits(windows,costs,plan)
    fd.vk.verify_inputs(data,source,plan)
    return dict(plan=plan,plan_sha256=fd.PLAN_SHA,sample=sample,windows=windows,pooled=overall,bands=bands,
                costs=costs,gates=gates,decision=verdict(overall["comparisons"][0],gates),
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
        fd.require(fd.evaluation.digest(saved)==fd.weekly_routes.FUSION_SHA, "融合报告不符。")
    with threadpoolctl.threadpool_limits(limits=1):
        result = compute(args.data,args.source,args.measured,saved)
    if args.verify:
        fd.require(saved == result, "重训结果与报告不符。")
    else:
        write(args.measured/"report.json",result)
    print(json.dumps(dict(sha256=fd.evaluation.digest(result), users=result["pooled"]["users"],
                          decision=result["decision"],primary=result["pooled"]["comparisons"][0])))


if __name__ == "__main__":
    main()
