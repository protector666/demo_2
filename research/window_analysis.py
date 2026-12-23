"""Chronological evaluation and paired inference for disjoint groups of users."""
from datetime import datetime
from math import fsum, isfinite
from statistics import median

import numpy as np
import pandas as pd

from app import evaluation
from app.exploration import DAY, ZONE
from app.ranking_diagnostics import ACCURACY, require, score
from research.duration_calibration import BEHAVIORS


def midnight(day):
    return int(datetime.fromisoformat(day).replace(tzinfo=ZONE).timestamp())


def make_protocol(frame, day, snapshot, plan):
    require(day in plan["dates"] and plan["timezone"] == "UTC+08:00", "未知验证日期或时区。")
    start = midnight(day)
    cutoff = start - plan["buffer_hours"] * 3600
    ordered = frame.sort_values(["event_time", "user_id", "video_id"], kind="stable", ignore_index=True)
    times = ordered.event_time
    require(np.isfinite(times).all() and times.min() < cutoff and times.max() >= start + DAY - 3600,
            "缺少窗口前历史或测试日尾部数据。")
    train = ordered.loc[times < start].copy()
    test = ordered.loc[(times >= start) & (times < start + DAY)].copy()
    require(len(test) > 0, "测试日没有曝光。")
    # These exposures are known at ranking time, their labels are unavailable.
    buffered = train.event_time >= cutoff
    for field in (*BEHAVIORS, "disliked", "raw_click"):
        if field in train:
            train.loc[buffered, field] = False if pd.api.types.is_bool_dtype(train[field]) else "False"
    for field in ("watch_time", "watch_ratio"):
        if field in train:
            train.loc[buffered, field] = 0 if pd.api.types.is_numeric_dtype(train[field]) else "0"
    train.loc[buffered, "known_fields"] = "{}"
    info = dict(method="disjoint_calendar_day", date=day, timezone=plan["timezone"],
                feedback_end=cutoff, test_start=start, test_end=start+DAY,
                buffered_rows=int(buffered.sum()), later_rows=int((times >= start+DAY).sum()))
    dataset = dict(id="shortvideo", version=day + "-" + snapshot[:16], snapshot_sha256=snapshot,
                   quality=dict(source_quality=dict(status="reconstructed", upstream_verified=False,
                                                   recovered_sha256=plan["recovered_sha256"])))
    parts = dict(train=train, valid=train.iloc[:0].copy(), test=test)
    return evaluation.assemble_protocol(parts, dataset, plan["top_k"], info, plan["schema"], plan["interval"]["seed"])


def distribution(strata, spec):
    """One paired vector per date. Do not pool users or resample dates or seeds."""
    require(len(strata) > 0 and all(len(v) and np.isfinite(v).all() for v in strata), "窗口差值缺失。")
    means = [fsum(v) / len(v) for v in strata]
    result = dict(delta=fsum(means) / len(means), interval=None)
    if any(len(v) < 30 or len(set(v)) < 2 for v in strata):
        return result
    rng = np.random.default_rng(spec["seed"])
    count = spec["samples"]
    draws = np.zeros(count)
    for values in strata:
        x = np.asarray(values)
        for offset in range(0, count, 100):
            indices = rng.integers(len(x), size=(min(100, count - offset), len(x)))
            draws[offset:offset+len(indices)] += x[indices].mean(axis=1)
    tail = (1 - spec["level"]) / 2
    result["interval"] = np.quantile(draws / len(strata), [tail, 1-tail]).tolist()
    return result


def compare_rows(users, base, trials, plan):
    require(len(users) == len(set(users)) and set(users) == set(base)
            and set(trials) == set(plan["seeds"]) and all(set(t) == set(users) for t in trials.values()),
            "用户或种子配对失败。")
    stats, vectors = {}, {}
    for key in ACCURACY:
        a = [score(base[u], key) for u in users]
        seeds, differences = [], []
        for seed in plan["seeds"]:
            b = [score(trials[seed][u], key) for u in users]
            diff = [y-x for x, y in zip(a, b, strict=True)]
            differences.append(diff)
            seeds.append(dict(seed=seed, value=fsum(b)/len(users), delta=fsum(diff)/len(users)))
        vector = [fsum(d)/len(seeds) for d in zip(*differences, strict=True)]
        vectors[key] = vector
        stats[key] = dict(**distribution([vector], plan["interval"]), seeds=seeds, base=fsum(a)/len(users),
                          trial=fsum(s["value"] for s in seeds)/len(seeds),
                          gained=sum(v > 0 for v in vector), lost=sum(v < 0 for v in vector),
                          tied=sum(v == 0 for v in vector))
    return stats, vectors


def orders(plan):
    return [plan["models"][::1 if i % 2 == 0 else -1] for i in range(plan["timing"]["repeats"])]


def summarize_timing(timing, plan, hashes, users):
    require(users > 0 and len(timing["rounds"]) == plan["timing"]["repeats"], "计时轮数或人数不符。")
    batches = [timing["warmup"], *timing["rounds"]]
    for batch, order in zip(batches, [plan["models"], *orders(plan)], strict=True):
        require([r["model"] for r in batch] == order, "计时顺序有误。")
        for run in batch:
            require(run["ranking_sha256"] == hashes[run["model"]], "计时榜单与评分不符。")
            require(all(type(run[k]) is int and run[k] > 0 and isfinite(run[k]) for k in ("fit_ns","rank_ns")),
                    "计时原值有误。")
    summary = {}
    for name in plan["models"]:
        runs = [r for batch in timing["rounds"] for r in batch if r["model"] == name]
        values = {}
        for phase in ("fit", "rank"):
            ms = [r[phase+"_ns"]/1e6 for r in runs]
            values[phase] = dict(median_ms=median(ms), min_ms=min(ms), max_ms=max(ms))
        summary[name] = dict(**values, amortized_ms=values["rank"]["median_ms"]/users)
    return summary


def limits(row):
    s = row["timing"]["summary"]["multi"]
    return dict(fit_ms=s["fit"]["median_ms"], rank_ms=s["rank"]["median_ms"], amortized_ms=s["amortized_ms"])


def decide(windows, pooled, plan):
    require([w["date"] for w in windows] == plan["dates"], "日期缺失、重复或错序。")
    costs, positive = [], 0
    for row in windows:
        seeds = row["metrics"]["ndcg"]["seeds"]
        require([s["seed"] for s in seeds] == plan["seeds"], "缺少预设种子。")
        positive += sum(s["delta"] > 0 for s in seeds)
        costs.extend(value <= plan["budget"][key] for key, value in limits(row).items())
    ci = pooled["ndcg"]["interval"]
    adequate = bool(ci and all(w["users"] >= plan["minimum_users_per_window"]
                               and w["metrics"]["ndcg"]["interval"] for w in windows))
    consistent = positive == len(windows) * len(plan["seeds"])
    meets = bool(adequate and ci[0] >= plan["minimum_delta"])
    return dict(adequate=adequate, positive=positive, consistent=consistent, meaningful=meets,
                within_budget=sum(costs), checks=len(costs),
                review=meets and consistent and all(costs))
