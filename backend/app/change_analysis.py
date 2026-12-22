"""Observed-period comparisons. A missing period is never a zero observation."""
from statistics import median

import pandas as pd

from . import analytics, evaluation
from .change_diagnostics import diagnostics
from .behavior_insights import comparison_bounds, ordinals, period_label

RULES = dict(schema=1, min_sample=30, history=7, min_history=3, mad_factor=3 * 1.4826,
             rate_floor=0.03, seconds_floor=2, count_floor=30, count_fraction=0.2)


def prepare(frame, weekly, metric, dimension, threshold):
    frame = frame.copy()
    frame["tick"] = ordinals(frame, weekly)
    frame["eligible"] = True
    frame["score"] = 1
    if metric == "completion_rate":
        frame["eligible"] = frame.watch_ratio.notna()
        frame["score"] = frame.watch_ratio.ge(threshold).fillna(False).astype(int)
    elif metric == "effective_rate":
        frame["score"] = frame.watch_time.gt(3).fillna(False).astype(int)
    elif metric == "like_rate":
        frame["eligible"] = analytics.known_mask(frame, "liked")
        frame["score"] = (frame.eligible & frame.liked.eq(True)).astype(int)
    elif metric == "avg_watch_time":
        frame["eligible"] = frame.watch_time.notna()
        frame["score"] = frame.watch_time.fillna(0)
    if dimension == "duration":
        frame["segment"] = "时长未知"
        for label, low, high in analytics.DURATION_BANDS:
            frame.loc[frame.duration.gt(low) & frame.duration.le(high), "segment"] = label
    elif dimension == "exposure_policy":
        frame["segment"] = frame.exposure_policy.map({"standard": "常规推荐", "random": "随机曝光"}).fillna("曝光未知")
    else:
        frame["segment"] = frame.category.replace("", None).fillna("分类未知")
    return frame


def summary(rows, total, base, metric):
    n = float(total) if metric == "avg_watch_time" else int(total)
    d = int(base)
    return dict(rows=int(rows), numerator=n, denominator=d,
                value=(n if metric == "views" else n / d) if d else None,
                small=d < RULES["min_sample"])


def aggregate(frame, field, metric):
    grouped = frame.groupby(field, sort=True).agg(rows=("id", "size"), total=("score", "sum"),
                                                 base=("eligible", "sum"))
    return {key: summary(count, total, base, metric)
            for key, count, total, base in grouped.itertuples(name=None)}


def summarize(frame, metric):
    return summary(len(frame), frame.score.sum(), frame.eligible.sum(), metric)


def period_trend(frame, start, end, metric, weekly):
    points = aggregate(frame.loc[frame.tick.between(start - RULES["history"], end)], "tick", metric)
    result = []
    for tick, point in points.items():
        if tick < start:
            continue
        history = [points[k]["value"] for k in range(tick - RULES["history"], tick)
                   if k in points and not points[k]["small"]]
        baseline = cutoff = flag = None
        if len(history) >= RULES["min_history"]:
            baseline = median(history)
            mad = median(abs(x - baseline) for x in history)
            floor = RULES["rate_floor"]
            if metric == "views":
                floor = max(RULES["count_floor"], baseline * RULES["count_fraction"])
            elif metric == "avg_watch_time":
                floor = RULES["seconds_floor"]
            cutoff = max(mad * RULES["mad_factor"], floor)
            if not point["small"]:
                flag = abs(point["value"] - baseline) > cutoff
        result.append(dict(**point, period=period_label(tick, weekly), history_count=len(history),
                           baseline=baseline, cutoff=cutoff, flag=flag))
    return result


def contributions(parts, windows, metric):
    # Only the total denominators enter the identity. A missing group's numerator
    # contributes zero mass, while its own group rate remains undefined.
    a, b = [aggregate(part, "segment", metric) for part in parts]
    empty = summary(0, 0, 0, metric)
    da, db = [1 if metric == "views" else win["denominator"] for win in windows]
    rows = []
    for label in sorted(a.keys() | b.keys()):
        before, after = a.get(label, empty), b.get(label, empty)
        value = after["numerator"] / db - before["numerator"] / da
        rows.append(dict(label=label, before=before, after=after, contribution=value))
    return sorted(rows, key=lambda row: -abs(row["contribution"]))


def analyze(frame, source, filters, metric, group_by, comparison):
    weekly = source["weekly"]
    frame = prepare(frame, weekly, metric, group_by, filters["completion_threshold"])
    result = dict(source=source, filters={k: str(v) if v and k in ("start", "end") else v
                                          for k, v in filters.items()},
                  metric=metric, group_by=group_by, comparison=comparison, rules=RULES,
                  diagnostics=None, rows=0, windows=[], groups=[], trend=[], delta=None, mode=None)
    if not frame.empty:
        if filters["week"] is not None:
            start = end = filters["week"]
        else:
            start = filters["start"].toordinal() if filters["start"] else int(frame.tick.min())
            end = filters["end"].toordinal() if filters["end"] else int(frame.tick.max())
        current = frame.loc[frame.tick.between(start, end)]
        if len(current):
            mode = ("previous" if start == end else "halves") if comparison == "auto" else comparison
            result.update(rows=len(current), mode=mode, start=period_label(start, weekly),
                          end=period_label(end, weekly), length=end - start + 1,
                          trend=period_trend(frame, start, end, metric, weekly))
            parts = []
            for lo, hi in comparison_bounds(start, end, mode, weekly) or []:
                part = frame.loc[frame.tick.between(lo, hi)]
                parts.append(part)
                result["windows"].append(dict(start=period_label(lo, weekly), end=period_label(hi, weekly),
                                              observed=int(part.tick.nunique()), length=hi - lo + 1,
                                              **summarize(part, metric)))
            windows = result["windows"]
            if windows and all(w["denominator"] for w in windows):
                result.update(delta=windows[1]["value"] - windows[0]["value"],
                              groups=contributions(parts, windows, metric))
                result["diagnostics"] = diagnostics(parts, result)
    return dict(result, fingerprint=evaluation.digest(result)), frame
