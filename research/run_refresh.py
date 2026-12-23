"""Run the locked VK refresh study, or re-fit and replay a downloaded report."""
import argparse
import json
from pathlib import Path
import sys

import pandas as pd
import threadpoolctl

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from research.refresh_data import (PLAN_SHA, evaluation, future_targets, locked_plan, require, sample,
                                   seen_before, train_model, vk)
from research.refresh_analysis import analyze
from research.refresh_timing import environment, generate, measurement
from research.run_weekly import write


def run_window(initial, frozen, frame, span, plan, source, output, saved):
    end = span[0] - 1
    seen = seen_before(frame, end)
    catalog = tuple(sorted(frame.video_id.unique()))
    lists, hashes = {}, {}
    for seed in plan["seeds"]:
        print("rank", end, seed, flush=True)
        rows, run = generate(frame, end, initial, frozen[seed], seed, plan, list(plan["arms"]))
        lists[str(seed)] = rows
        hashes[str(seed)] = run["rankings"]
    receipt = dict(weeks=span, history_end=end, history_rows=len(frame), rankings=hashes,
                   seen_sha256=evaluation.digest({u: sorted(v) for u, v in seen.items()}))
    if output:
        write(output / f"lists-{end}.json", lists)
        write(output / f"prefix-{end}.json", receipt)
    timing = measurement(frame, end, initial, frozen, plan, hashes, saved)
    future = vk.read_weeks(source, span, set(initial.seen))
    targets, flow = future_targets(future, span, initial.users, seen)
    scores = analyze(initial, catalog, seen, targets, lists, plan)
    return dict(**receipt, timing=timing, flow=flow, users_sha256=evaluation.digest(sorted(targets)),
                targets_sha256=evaluation.digest(targets), **scores)


def compute(data, source, output=None, saved=None):
    plan = locked_plan()
    with threadpoolctl.threadpool_limits(limits=plan["timing"]["threads"]):
        env = environment()
        initial, history = sample(data, source, plan)
        print("sample", history, flush=True)
        frozen = {s: train_model(initial, s, plan) for s in plan["seeds"]}
        windows = []
        for i, span in enumerate(plan["windows"]):
            update = vk.read_weeks(source, [plan["history"][1] + 1, span[0] - 1], set(initial.seen))
            frame = pd.concat([initial.train, update], ignore_index=True)
            timing = saved["windows"][i]["timing"] if saved else None
            windows.append(run_window(initial, frozen, frame, span, plan, source, output, timing))
        environment()
    vk.verify_inputs(data, source, plan)
    return dict(plan_sha256=PLAN_SHA, plan=plan, history=history,
                environment=saved["environment"] if saved else env, windows=windows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--source", type=Path, default=vk.vk_ingestion.default_source_root())
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path)
    mode.add_argument("--verify", type=Path)
    args = parser.parse_args()
    saved = None
    if args.verify:
        from app.weekly_routes import REFRESH_SHA
        saved = json.loads(args.verify.read_bytes())
        require(evaluation.digest(saved) == REFRESH_SHA, "动态更新报告指纹不符。")
    else:
        args.output.mkdir(parents=True, exist_ok=False)
    result = compute(args.data, args.source, args.output, saved)
    if saved:
        require(result == saved, "动态更新榜单、指标或计时复核不一致。")
    else:
        write(args.output / "report.json", result)
    print(json.dumps(dict(sha256=evaluation.digest(result), primary=result["windows"][-1]["comparisons"][0])))


if __name__ == "__main__":
    main()
