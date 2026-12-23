"""Publish an anonymous study from measured batches, or re-fit a downloaded report."""
import argparse
import json
from pathlib import Path
import sys

import threadpoolctl

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from research.cadence_data import PLAN_SHA, cohort, evaluation, locked_plan, require, vk, weekly_routes
from research.cadence_analysis import pool, score_window
from research.cadence_concentration import window_concentration
from research.cadence_timing import summarize
from research.measure_cadence import produce
from research.run_weekly import write
from research.video_competition import competition


def read(path):
    return json.loads(path.read_bytes())


def compute(data, source, previous, measured=None, saved=None):
    plan = locked_plan()
    replay = competition(data, source, previous, plan)
    initial, sample = cohort(data, source, plan)
    if saved is not None:
        raw = saved
        tables = produce(initial, source, plan, saved=saved)
    else:
        require(sample == read(measured / "sample.json"), "计时抽样不符。")
        raw = read(measured / "timings.json")
        tables = (read(measured / f"lists-{w[0]-1}.json") for w in plan["windows"])
    costs = summarize(raw["windows"], plan)
    windows, records, exploratory = [], [], []
    for item, rows in zip(raw["windows"], tables, strict=True):
        receipt = {k:item[k] for k in ("weeks", "rows", "runs", "rankings")}
        result, record = score_window(initial, source, plan, receipt, rows)
        windows.append(result)
        records.append(record)
        exploratory.append(window_concentration(rows, receipt, plan, sample["warm"]))
    vk.verify_inputs(data, source, plan)
    return dict(plan=plan, plan_sha256=PLAN_SHA, competition=replay, sample=sample, windows=windows,
                pooled=pool(records, plan), costs=costs, environment=raw["environment"],
                measured_at=raw["measured_at"], exploratory_concentration=exploratory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--source", type=Path, default=vk.vk_ingestion.default_source_root())
    parser.add_argument("--previous", type=Path, required=True)
    cmd = parser.add_mutually_exclusive_group(required=True)
    cmd.add_argument("--measured", type=Path)
    cmd.add_argument("--verify", type=Path)
    args = parser.parse_args()
    saved = None
    if args.verify:
        saved = read(args.verify)
        require(evaluation.digest(saved) == weekly_routes.CADENCE_SHA, "重训间隔报告摘要不符。")
    with threadpoolctl.threadpool_limits(limits=locked_plan()["timing"]["threads"]):
        result = compute(args.data, args.source, args.previous, args.measured, saved)
    if args.verify:
        require(result == saved, "重训间隔复算不一致。")
    else:
        write(args.measured / "report.json", result)
    print(json.dumps(dict(sha256=evaluation.digest(result), users=result["pooled"]["users"],
                          primary=result["pooled"]["comparisons"][0])))


if __name__ == "__main__":
    main()
