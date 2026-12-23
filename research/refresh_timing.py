"""Measure actual batch paths, keeping one paired rolling fit and one clock per operation."""
from datetime import datetime, timezone
import gc
import os
import platform
from statistics import median
from time import perf_counter_ns

import numpy as np
import pandas as pd
import threadpoolctl

from research.refresh_data import (evaluation, prepare_additions, recommend, require, seen_before,
                                   train_model, vk)


def environment():
    pools = [{k: p[k] for k in ("internal_api", "version", "num_threads")}
             for p in threadpoolctl.threadpool_info()]
    require(pools and all(p["num_threads"] == 1 for p in pools), "未能限制计算线程。")
    return dict(os=platform.platform(), cpu=platform.processor(), logical_cpus=os.cpu_count(),
                python=platform.python_version(), numpy=np.__version__, pandas=pd.__version__,
                threadpoolctl=threadpoolctl.__version__, pools=pools, clock="perf_counter_ns")


def orders(plan):
    arms = list(plan["arms"])
    return [arms] + [arms[i:] + arms[:i] for i in range(plan["timing"]["repeats"])]


def generate(frame, end, initial, frozen, seed, plan, order):
    times = {}

    def timed(name, fn, *args):
        start = perf_counter_ns()
        result = fn(*args)
        times[name] = perf_counter_ns() - start
        return result

    seen = timed("seen", seen_before, frame, end)
    fresh = timed("additions", prepare_additions, frame, initial.catalog, end)
    history = timed("prepare", vk.freeze_history, frame, {**plan, "history": [0, end]})
    require(history.seen == seen and set(history.catalog) == set(initial.catalog) | set(fresh),
            "历史或新旧目录不一致。")
    rolling = timed("fit", train_model, history, seed, plan)
    lists = {arm: timed(arm, recommend, arm, initial, frozen, rolling, seen, fresh, plan) for arm in order}
    run = dict(order=order, ns=times, rankings={k: evaluation.digest(v) for k, v in lists.items()})
    return lists, run


def summarize(runs, plan, expected_hashes, users):
    require(users > 0 and len(runs) == 1 + plan["timing"]["repeats"], "计时轮次不符。")
    for run, order in zip(runs, orders(plan), strict=True):
        require(run["order"] == order and run["rankings"] == expected_hashes, "计时顺序或榜单不一致。")
        raw = run["ns"]
        require(set(raw) == set(order) | {"seen", "additions", "prepare", "fit"} and
                all(type(t) is int and t > 0 for t in raw.values()), "无效计时值。")
    summary = {}
    for arm in plan["arms"]:
        prep = {"fixed": None, "catalog": "additions", "model": "prepare", "both": "prepare"}[arm]
        components = {"seen": "seen", "prepare": prep, "fit": "fit" if prep == "prepare" else None, "rank": arm}
        phases = {key: [r["ns"][op] / 1e6 if op else 0 for r in runs[1:]] for key, op in components.items()}
        totals = [sum(row) for row in zip(*phases.values(), strict=True)]
        summary[arm] = dict(median_ms=median(totals), min_ms=min(totals), max_ms=max(totals),
                            per_user_ms=median(totals) / users,
                            phases_ms={key: median(values) for key, values in phases.items()})
    return summary


def measurement(frame, end, initial, frozen, plan, rankings, saved=None):
    seed = plan["timing"]["seed"]
    if saved is None:
        runs = []
        for i, order in enumerate(orders(plan)):
            gc.collect()
            print("timing", end, i, flush=True)
            _, run = generate(frame, end, initial, frozen[seed], seed, plan, order)
            runs.append(run)
        date = datetime.now(timezone.utc).isoformat()
    else:
        runs, date = saved["runs"], saved["measured_at"]
    summary = summarize(runs, plan, rankings[str(seed)], len(initial.users))
    return dict(measured_at=date, runs=runs, summary=summary)
