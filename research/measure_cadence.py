"""Fit before scoring. Persist rankings in a new local directory, never in the active database."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import sys

import threadpoolctl

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from research.cadence_data import cohort, history, locked_plan, prior, vk, require
from research.cadence_timing import batch, summarize
from research.refresh_timing import environment
from research.run_weekly import write


def produce(initial, source, plan, output=None, saved=None):
    models = {s:{None:None, 12:prior.train_model(initial, s, plan)} for s in plan["seeds"]}
    windows = []
    for idx, span in enumerate(plan["windows"]):
        end = span[0] - 1
        frame = history(initial, source, end)
        tables, hashes = {}, {}
        for seed in plan["seeds"]:
            print("fit", end, seed, flush=True)
            rows, model, run = batch(initial, frame, end, models[seed], seed, plan, 0)
            tables[str(seed)] = rows
            hashes[str(seed)] = run["rankings"]
            models[seed][end] = model
        if output:
            write(output / f"lists-{end}.json", tables)
        if saved is None:
            runs = []
            seed = plan["timing"]["seed"]
            for i in range(plan["timing"]["repeats"] + 1):
                print("clock", end, i, flush=True)
                _, _, run = batch(initial, frame, end, models[seed], seed, plan, i)
                require(run["rankings"] == hashes[str(seed)], "计时和评估榜单不符。")
                runs.append(run)
        else:
            runs = saved["windows"][idx]["runs"]
        windows.append(dict(weeks=span, rows=len(frame), rankings=hashes, runs=runs))
        if not output:
            yield tables
    summarize(windows, plan)
    if output:
        write(output / "timings.json", dict(windows=windows, measured_at=datetime.now(timezone.utc).isoformat(),
                                           environment=environment()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--source", type=Path, default=vk.vk_ingestion.default_source_root())
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    plan = locked_plan()
    args.output.mkdir(parents=True, exist_ok=False)
    with threadpoolctl.threadpool_limits(limits=plan["timing"]["threads"]):
        environment()
        initial, audit = cohort(args.data, args.source, plan)
        print(audit, flush=True)
        write(args.output / "sample.json", audit)
        list(produce(initial, args.source, plan, args.output))
        vk.verify_inputs(args.data, args.source, plan)
        print("verified", len(plan["windows"]), flush=True)


if __name__ == "__main__":
    main()
