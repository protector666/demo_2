"""Window-specific, deterministic profile comparisons without persistent user labels."""
import numpy as np
import pandas as pd

from . import analytics
from .behavior_insights import ACTIONS, activity, ordinals, ratio

MIN_ROWS = 3


def features(frame, threshold):
    # Scale frequency and active periods logarithmically before standardisation.
    measures = pd.DataFrame({
        "user": frame.user_id, "period": frame.period, "effective": frame.watch_time.gt(3),
        "completion": frame.watch_ratio.ge(threshold).astype(float).where(frame.watch_ratio.notna()),
        "like": frame.liked.astype(float).where(analytics.known_mask(frame, "liked")),
        "video": frame.video_id,
    })
    stats = measures.groupby("user", sort=True).agg(
        views=("period", "size"), active=("period", "nunique"), effective=("effective", "mean"),
        completion=("completion", "mean"), like=("like", "mean"), unique=("video", "nunique"))
    stats = stats[stats.views >= MIN_ROWS].copy()
    stats["repeat"] = 1 - stats.unique / stats.views
    values = stats.drop(columns="unique").astype(float)
    values[["views", "active"]] = np.log1p(values[["views", "active"]])
    scaled = (values - values.mean()) / values.std(ddof=0).replace(0, np.nan)
    return stats, scaled.fillna(0).to_numpy()


def cluster(points):
    """Lloyd iterations with farthest-first seeding and deterministic tie breaks."""
    centers = [points[0]]
    distances = np.full(len(points), np.inf)
    for _ in range(2):
        distances = np.minimum(distances, ((points - centers[-1]) ** 2).sum(axis=1))
        if distances.max() < 1e-12:
            break
        centers.append(points[distances.argmax()])
    labels = np.full(len(points), -1)
    for _ in range(40):
        d = np.stack([((points - c) ** 2).sum(axis=1) for c in centers])
        closest = d.argmin(axis=0)
        if np.array_equal(labels, closest):
            break
        labels = closest
        centers = [points[labels == i].mean(axis=0) if (labels == i).any() else c for i, c in enumerate(centers)]
    return labels


def peers(frame, uid, threshold):
    stats, values = features(frame, threshold)
    if uid not in stats.index or len(stats) < 3:
        return {"reason": "至少需要 3 位各有 3 条观测的用户，且当前用户也要满足条件。"}
    labels = cluster(values)
    if len(set(labels)) < 2:
        return {"reason": "当前范围内用户特征没有足够差异，无法分群。"}
    i = stats.index.get_loc(uid)
    members = stats.iloc[labels == labels[i]]
    distance = np.linalg.norm(values - values[i], axis=1)
    neighbors = []
    for j in np.argsort(distance, kind="stable"):
        if j == i:
            continue
        other = stats.iloc[j]
        neighbors.append({"user_id": str(stats.index[j]), "distance": float(distance[j]),
                          "views": int(other.views), "active": int(other.active),
                          "effective": float(other.effective), "same_cluster": bool(labels[i] == labels[j])})
        if len(neighbors) == 3:
            break
    return {"eligible": len(stats), "clusters": len(set(labels)), "members": len(members),
            "avg_views": float(members.views.mean()), "avg_effective": float(members.effective.mean()),
            "neighbors": neighbors}


def changes(group, has_category, weekly):
    ticks = ordinals(group, weekly)
    if ticks.min() == ticks.max():
        return []
    midpoint = (int(ticks.min()) + int(ticks.max())) // 2
    out = []
    for mask in [ticks.le(midpoint), ticks.gt(midpoint)]:
        part = group.loc[mask]
        if has_category:
            counts = part.category.value_counts()
        else:
            counts = pd.Series({v["name"]: v["value"] for v in analytics.viewing_duration_distribution(part)})
        out.append({"first": part.period.min(), "last": part.period.max(), "rows": len(part),
                    "top": [{"name": name, **ratio(n, len(part))}
                            for name, n in counts.nlargest(3).items() if n]})
    return out


def describe(dataset, frame, uid, threshold):
    group = frame.loc[frame.user_id == uid]
    if group.empty:
        return None
    weekly = dataset["time_granularity"] == "week"
    has_category = bool(dataset["capabilities"].get("category"))
    hours = activity(group, dataset["capabilities"].get("precise_time"))
    feedback = []
    for key, label in ACTIONS.items():
        known = analytics.known_mask(group, key) & group[key].notna()
        if known.any():
            feedback.append({"name": label, **ratio(group.loc[known, key].sum(), known.sum())})
    return {"dataset_id": dataset["id"], "version": dataset["version"], "user_id": uid,
            "weekly": weekly, "has_category": has_category, "views": len(group),
            "first": group.period.min(), "last": group.period.max(), "active": int(group.period.nunique()),
            "effective": ratio(group.watch_time.gt(3).sum(), len(group)),
            "peak": max(hours, key=lambda h: h["count"]) if hours else None,
            "feedback": feedback, "changes": changes(group, has_category, weekly),
            "peers": peers(frame, uid, threshold)}
