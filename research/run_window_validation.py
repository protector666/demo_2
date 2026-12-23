"""Run the locked comparison or re-fit all lists against a downloaded aggregate."""
from datetime import datetime, timezone
import gc
import json
import os
from pathlib import Path
import platform
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from app import evaluation
from app.ranking_diagnostics import ACCURACY, require
from research.run_reliability import fit, timed_run, train_inputs
from research.window_analysis import compare_rows, decide, distribution, make_protocol, orders, summarize_timing
from research.window_data import PLAN_SHA, inputs, load_frame, locked_plan, selection


def score_window(protocol, plan, masks):
    def evaluate(name, seed):
        model = fit(protocol.train, protocol.catalog, masks[name], name, seed, plan["bpr"])
        result = evaluation.evaluate_rankings(protocol, model, bootstrap_samples=0)
        return {r["user_id"]: r for r in result["per_user"]}

    base = evaluate("popularity", None)
    trials = {s: evaluate("multi", s) for s in plan["seeds"]}
    metrics, vectors = compare_rows(protocol.users["test"], base, trials, plan)
    lists = {"popularity": base, **{f"multi-{s}": rows for s, rows in trials.items()}}
    lists = {name: {u: row["ranking"] for u, row in rows.items()} for name, rows in lists.items()}
    return metrics, vectors, lists


def run_day(frame, day, snapshot, plan, saved_time=None):
    protocol = make_protocol(frame, day, snapshot, plan)
    users = protocol.users["test"]
    require(users, "没有合格用户，停止复验。")
    masks, training = train_inputs(protocol)
    metrics, vectors, lists = score_window(protocol, plan, masks)
    digests = {k: evaluation.digest(v) for k, v in lists.items()}
    hashes = dict(popularity=digests["popularity"], multi=digests["multi-" + str(plan["timing"]["seed"])])
    if saved_time is None:
        def batch(names):
            return [timed_run(name, protocol, masks, plan) for name in names]
        warmup = batch(plan["models"])
        rounds = [batch(order) for order in orders(plan)]
        timing = dict(warmup=warmup, rounds=rounds, measured_at=datetime.now(timezone.utc).isoformat())
    else:
        timing = {k: saved_time[k] for k in ("warmup", "rounds", "measured_at")}
    timing["summary"] = summarize_timing(timing, plan, hashes, len(users))
    details = protocol.protocol
    result = dict(date=day, users=len(users), targets=details["counts"]["test"]["target_events"],
                  candidates=len(protocol.catalog), metrics=metrics, training=training, split=details["split"],
                  fingerprint=protocol.fingerprint, candidate_sha256=details["candidate_sha256"],
                  targets_sha256=details["target_user_sha256"]["test"], snapshot_sha256=snapshot,
                  ranking_sha256=digests, timing=timing)
    return result, vectors, lists


def compute(data, previous, recovery, cohort, output=None, saved=None):
    import threadpoolctl
    plan = locked_plan()
    groups, audit = selection(data, previous, recovery, plan)
    receipt = json.loads((cohort / "receipt.json").read_bytes())
    require(receipt == dict(**audit, snapshots=receipt["snapshots"])
            and sorted(receipt["snapshots"]) == plan["dates"], "抽样回执不符。")
    windows, vectors = [], []
    with threadpoolctl.threadpool_limits(limits=plan["timing"]["threads"]):
        pools = [{k: p[k] for k in ("internal_api", "version", "num_threads")}
                 for p in threadpoolctl.threadpool_info()]
        require(pools and all(p["num_threads"] == 1 for p in pools), "单线程控制不可用。")
        environment = dict(os=platform.platform(), cpu=platform.processor(), logical_cpus=os.cpu_count(),
                           python=platform.python_version(), numpy=np.__version__, pandas=pd.__version__,
                           threadpoolctl=threadpoolctl.__version__, pools=pools, clock="perf_counter_ns")
        if saved is not None:
            environment = saved["environment"]  # Original clock observations remain attached to the original host.
        for i, day in enumerate(plan["dates"]):
            print(day, "start", flush=True)
            record = receipt["snapshots"][day]
            frame = load_frame(cohort, day, groups[day], record)
            result, values, lists = run_day(frame, day, record["snapshot_sha256"], plan,
                                           saved["windows"][i]["timing"] if saved else None)
            if output:
                (output / (day + ".json")).write_text(json.dumps(lists), encoding="utf8")
            windows.append(result)
            vectors.append(values)
            del frame, lists
            gc.collect()
            print(day, "verified", result["users"], flush=True)
        require(all(p["num_threads"] == 1 for p in threadpoolctl.threadpool_info()), "训练期间线程数发生变化。")
    pooled = {k: distribution([v[k] for v in vectors], plan["interval"]) for k in ACCURACY}
    return dict(schema=plan["schema"], plan=plan, plan_sha256=PLAN_SHA, cohort=receipt, windows=windows,
                environment=environment, pooled=pooled, decision=decide(windows, pooled, plan))


def main():
    parser = inputs()
    parser.description = __doc__
    parser.add_argument("--cohort", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path, help="New local directory for rankings and aggregate report")
    mode.add_argument("--verify", type=Path, help="Re-fit and check the fixed report without repeating clock observations")
    args = vars(parser.parse_args())
    path = args.pop("verify")
    saved = None
    if path:
        from app.window_routes import REPORT_SHA
        saved = json.loads(path.read_bytes())
        require(evaluation.digest(saved) == REPORT_SHA, "下载报告指纹与固定复核结果不符。")
    else:
        args["output"].mkdir(parents=True, exist_ok=False)
    result = compute(**args, saved=saved)
    if saved is not None:
        require(saved == result, "评分、区间、计时汇总或判定复算不符。")
    else:
        (args["output"] / "report.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf8")
    print(json.dumps(dict(sha256=evaluation.digest(result), decision=result["decision"], pooled=result["pooled"])))


if __name__ == "__main__":
    main()
