"""Descriptive statistics on observed rows. No inferred impressions or sign-up dates."""
from datetime import date
from itertools import combinations

import pandas as pd

from . import analytics

ACTIONS = {"liked": "点赞", "commented": "评论", "shared": "转发", "followed": "关注",
           "collected": "收藏", "disliked": "负反馈"}


def ratio(numerator, denominator):
    return {"count": int(numerator), "base": int(denominator),
            "rate": float(numerator / denominator) if denominator else None}


def ordinals(frame, weekly):
    dates = {p: int(p[5:]) if weekly else date.fromisoformat(p).toordinal() for p in frame.period.unique()}
    return frame.period.map(dates)


def interactions(frame):
    known = {key: analytics.known_mask(frame, key).astype(bool) & frame[key].notna() for key in ACTIONS}
    yes = {key: mask & frame[key].eq(True) for key, mask in known.items()}
    singles = [{"name": name, **ratio(yes[key].sum(), known[key].sum())} for key, name in ACTIONS.items()]
    pairs = []
    for a, b in combinations(ACTIONS, 2):
        denominator = (known[a] & known[b]).sum()
        if denominator:
            pairs.append({"name": ACTIONS[a] + " × " + ACTIONS[b],
                          **ratio((yes[a] & yes[b]).sum(), denominator)})
    return singles, sorted(pairs, key=lambda pair: -pair["count"])


def activity(frame, precise):
    if not precise:
        return []
    times = pd.to_datetime(frame.event_time, unit="s", utc=True, errors="coerce")
    hours = times.dt.tz_convert("Asia/Shanghai").dt.hour
    if not hours.notna().any():
        return []
    counts = hours.value_counts().reindex(range(24), fill_value=0)
    return [{"hour": h, **ratio(n, hours.notna().sum())} for h, n in counts.items()]


def retention(current, first, gaps):
    # Unit = one distinct user. A missing target day/week is unobserved, not a churn event.
    observed = set(current.tick)
    visits = set(current[["user_id", "tick"]].itertuples(index=False, name=None))
    result = []
    for gap in gaps:
        targets = [(uid, start + gap) for uid, start in first.items() if start + gap in observed]
        result.append({"gap": gap, **ratio(sum(target in visits for target in targets), len(targets))})
    return result


def comparison_bounds(start, end, mode, weekly):
    width = end - start + 1
    if mode == "halves":
        width //= 2
        if not width:
            return None
        left = start
    else:
        left = start - width
        if left < (0 if weekly else 1):
            return None
    return [(left, left + width - 1), (end - width + 1, end)]


def period_label(tick, weekly):
    return f"week_{tick:02d}" if weekly else date.fromordinal(tick).isoformat()


def comparison(frame, start, end, mode, weekly, threshold):
    bounds = comparison_bounds(start, end, mode, weekly)
    if not bounds:
        return None
    result = []
    for begin, stop in bounds:
        width = stop - begin + 1
        part = frame[frame.tick.between(begin, stop)]
        result.append({"start": period_label(begin, weekly), "end": period_label(stop, weekly), "periods": int(part.tick.nunique()),
                       "length": width, "completion_base": int(part.watch_ratio.notna().sum()),
                       **analytics.metrics(part, threshold)})
    return result


def describe(dataset, frame, filters, mode):
    weekly = dataset["time_granularity"] == "week"
    result = {"dataset_id": dataset["id"], "version": dataset["version"], "weekly": weekly, "rows": 0}
    if frame.empty:
        return result
    frame = frame.assign(tick=ordinals(frame, weekly))
    if filters["week"] is not None:
        start = end = filters["week"]
    else:
        start = filters["start"].toordinal() if filters["start"] else int(frame.tick.min())
        end = filters["end"].toordinal() if filters["end"] else int(frame.tick.max())
    current = frame[frame.tick.between(start, end)]
    if current.empty:
        return result
    first = frame.groupby("user_id").tick.min().reindex(current.user_id.unique())
    new = first[first >= start]
    seen = current.groupby(["user_id", "video_id"], sort=False).size()
    categories = []
    if dataset["capabilities"].get("category"):
        by_category = current.watch_time.gt(3).groupby(current.category).agg(["size", "sum"])
        for name, count, effective in by_category.nlargest(10, "size").itertuples(name=None):
            categories.append({"name": str(name), **ratio(count, len(current)),
                               "effective": ratio(effective, count)})
    singles, pairs = interactions(current)
    return {**result, "rows": len(current), "first": current.period.min(), "last": current.period.max(),
            "periods": int(current.tick.nunique()), "users": len(first), "new": len(new),
            "returning": len(first) - len(new), "prior_observed": bool((frame.tick < start).any()),
            "retention": retention(current, new, (1, 4) if weekly else (1, 7)),
            "hours": activity(current, dataset["capabilities"].get("precise_time")),
            "repeat": ratio((seen > 1).sum(), len(seen)),
            "repeat_rows": int(len(current) - len(seen)), "categories": categories,
            "actions": singles, "pairs": pairs,
            "comparison": comparison(frame, start, end, mode, weekly, filters["completion_threshold"])}
