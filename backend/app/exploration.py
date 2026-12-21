"""Independent ShortVideo experiment. Freeze availability before revealing targets."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from itertools import islice
import math
import random

import numpy as np
import pandas as pd

from . import content_protocol, evaluation
from .exploration_metrics import METRICS, SAMPLES, evaluate, paired

SCHEMA = "shortvideo-exploration-v1"
ZONE = timezone(timedelta(hours=8))
DAY = 86400
K = 10
MAX_EVENTS = 200_000
MAX_USERS = 3000
BUDGETS = (25, 50, 100)
SEEDS = (7, 42, 2026)
# At most this many appended tail and newly available slots, in this order.
POLICIES = {"popular": (0, 0), "tail": (2, 0), "balanced": (2, 1), "recent": (2, 1), "wide": (4, 2)}
FIELDS = ("dataset_id", "event_time", "user_id", "video_id", "watch_time", "liked", "known_fields", "category")
RULES = {
    "schema": SCHEMA, "top_k": K, "windows": 3, "buffer_hours": 6, "timezone": "UTC+08:00",
    "split": "last three calendar days; expanding prefix; half-open intervals; rank at midnight",
    "train": "watch_time > 3 and event_time + 3 < fit_end; no likes, categories or demographics",
    "availability": "all pre-midnight IDs and per-user exposures; buffer feedback is masked",
    "target": "watch_time > 3 or known like; in catalog, not previously seen, distinct per user",
    "head": "top 20 percent of fit videos by exposure count, including all ties at the boundary",
    "tail": "remaining fit videos", "fresh": "first observed in buffer, no fit exposures",
    "budgets": BUDGETS, "seeds": SEEDS, "policies": POLICIES,
    "sampling": "nested random subsets of fit users supply watch labels; catalog and history masks fixed",
    "ranking": "positive count DESC, ID ASC; reserve unseen tail then fresh IDs without replacement",
    "exploration": "uniform by seed and user; recent uses latest pre-serve exposure DESC then ID ASC",
    "groups": "pre-serve exposure and distinct full-budget fit positives, fixed across cells",
    "diversity": "mean unequal-category pair share among known categories, first pre-test label, audit only",
    "head_gap": "pooled head slot share minus pooled head target share",
    "metrics": "macro user Recall and binary NDCG; distinct recommended IDs divided by catalog size",
    "uncertainty": {"paired_user_bootstrap": SAMPLES, "seed": evaluation.BOOTSTRAP_SEED, "level": .95},
}


@dataclass
class Prefix:
    counts: Counter
    bands: dict
    seen: dict
    votes: dict
    categories: dict
    head_min: int
    groups: dict
    last_exposure: dict


def prepare(frame):
    if frame.empty or len(frame) > MAX_EVENTS or not set(FIELDS).issubset(frame):
        raise ValueError("需要包含曝光时间和反馈标记的 ShortVideo 快照，最多 20 万行。")
    df = frame.loc[:, list(FIELDS)].copy()
    if not df.dataset_id.eq("shortvideo").all() or df.user_id.nunique() > MAX_USERS:
        raise ValueError("仅支持单一 ShortVideo 样本，最多 3,000 位用户。")
    for field in ("user_id", "video_id"):
        if df[field].isna().any() or df[field].astype(str).str.strip().eq("").any():
            raise ValueError("用户和视频 ID 必须完整。")
        df[field] = df[field].astype(str)
    for field in ("event_time", "watch_time"):
        df[field] = pd.to_numeric(df[field], errors="coerce")
        if not np.isfinite(df[field]).all() or (df[field] < 0).any():
            raise ValueError("需要有效的秒级曝光时间和观看时长。")
    if df.event_time.max() > 32_503_680_000:
        raise ValueError("曝光时间须使用秒级时间戳。")
    return df.sort_values(["event_time", "user_id", "video_id"], kind="stable").reset_index(drop=True)


def freeze(history, fit_end):
    """history has strictly pre-serve exposures. Do not read buffer feedback."""
    fit = history.loc[history.event_time < fit_end]
    counts = Counter(fit.video_id)
    if not counts:
        raise ValueError("首个窗口前没有训练曝光，请使用覆盖至少四天的快照。")
    head_min = sorted(counts.values(), reverse=True)[math.ceil(len(counts) / 5) - 1]
    seen = defaultdict(set)
    for user, item in zip(history.user_id, history.video_id):
        seen[user].add(item)
    votes = {u: [] for u in sorted(fit.user_id.unique())}
    positive = fit[(fit.watch_time > 3) & (fit.event_time + 3 < fit_end)]
    for user, item in zip(positive.user_id, positive.video_id):
        votes[user].append(item)
    positives = {u: set(items) for u, items in votes.items()}
    groups = {u: content_protocol.group_for(u, seen, positives) for u in seen}
    first = history.drop_duplicates("video_id")
    categories = {item: str(label) for item, label in zip(first.video_id, first.category)
                  if pd.notna(label) and str(label).strip() not in ("", "未分类", "未知")}
    bands = {v: ("fresh" if v not in counts else "head" if counts[v] >= head_min else "tail")
             for v in first.video_id}
    last = history.drop_duplicates("video_id", keep="last")
    return Prefix(counts, bands, dict(seen), votes, categories, head_min, groups,
                  dict(zip(last.video_id, last.event_time)))


def targets_for(prefix, test):
    targets = defaultdict(set)
    counts = Counter()
    positive = test.loc[evaluation.relevant(test)]
    for user, item in zip(positive.user_id, positive.video_id):
        if item not in prefix.bands:
            counts["unavailable"] += 1
        elif item in prefix.seen.get(user, ()):
            counts["seen"] += 1
        elif item in targets[user]:
            counts["duplicate"] += 1
        else:
            targets[user].add(item)
            counts["eligible"] += 1
    flow = {key: counts[key] for key in ("unavailable", "seen", "duplicate", "eligible")}
    return dict(targets), {"positive": len(positive), **flow}


def draw(pool, seen, size, seed):
    if size <= 0:
        return []
    # Partial Fisher-Yates walk. Even dense histories terminate without replacement.
    rng = random.Random(seed)
    swaps, chosen = {}, []
    for last in range(len(pool) - 1, -1, -1):
        i = rng.randrange(last + 1)
        item = pool[swaps.get(i, i)]
        swaps[i] = swaps.get(last, last)
        if item not in seen:
            chosen.append(item)
            if len(chosen) == size:
                break
    return chosen


def recent_plans(prefix, users):
    pools = {b: sorted((v for v, band in prefix.bands.items() if band == b),
                       key=lambda v: (-prefix.last_exposure[v], v)) for b in ("tail", "fresh")}
    return {u: [first_unseen(pools[b], prefix.seen.get(u, ()), limit)
                for b, limit in zip(("tail", "fresh"), POLICIES["recent"])] for u in users}


def first_unseen(pool, seen, limit):
    return list(islice((v for v in pool if v not in seen), limit))


def plans(prefix, users, seed):
    pools = {b: sorted(v for v, band in prefix.bands.items() if band == b) for b in ("tail", "fresh")}
    return {u: [draw(pools[b], prefix.seen.get(u, ()), max(q[i] for q in POLICIES.values()),
                     evaluation.digest([seed, u, b])) for i, b in enumerate(("tail", "fresh"))] for u in users}


def rank(prefix, users, sampled_users, draws, recent):
    votes = Counter(item for u in sampled_users for item in prefix.votes[u])
    order = sorted(prefix.bands, key=lambda v: (-votes[v], v))
    rankings = {key: {} for key in POLICIES}
    for u in users:
        seen = prefix.seen.get(u, ())
        popular = first_unseen(order, seen, K)
        for key, (nt, nf) in POLICIES.items():
            tail, fresh = recent[u] if key == "recent" else draws[u]
            extra = tail[:nt] + fresh[:nf]
            rankings[key][u] = [v for v in popular if v not in extra][:K-len(extra)] + extra
    return rankings


def run_window(df, start):
    fit_end = start - RULES["buffer_hours"] * 3600
    history = df.loc[df.event_time < start]
    test = df.loc[(df.event_time >= start) & (df.event_time < start + DAY)]
    prefix = freeze(history, fit_end)
    targets, flow = targets_for(prefix, test)
    users = sorted(targets)
    counts = Counter(prefix.bands.values())
    info = {
        "date": datetime.fromtimestamp(start, ZONE).date().isoformat(), "start": start,
        "fit_end": fit_end, "end": start + DAY, "test_rows": len(test),
        "train_rows": int((history.event_time < fit_end).sum()), "buffer_rows": int((history.event_time >= fit_end).sum()),
        "users": len(users), "flow": flow, "head_min": prefix.head_min,
        "catalog": {b: counts[b] for b in ("head", "tail", "fresh")},
        "catalog_sha256": evaluation.digest(prefix.bands),
        "targets_sha256": evaluation.digest({u: sorted(targets[u]) for u in users}),
    }
    info["window_id"] = evaluation.digest(info)
    recent = recent_plans(prefix, users)
    cells = []
    for seed in SEEDS:
        draws = plans(prefix, users, seed)
        available = sorted(prefix.votes)
        random.Random(seed).shuffle(available)
        for budget in BUDGETS:
            sample = available[:math.ceil(len(available) * budget / 100)]
            rankings = rank(prefix, users, sample, draws, recent)
            results, vectors = {}, {}
            for key, rows in rankings.items():
                results[key], vectors[key] = evaluate(users, rows, targets, prefix.bands, prefix.counts,
                                                       prefix.categories, prefix.seen, K)
                results[key]["ranking_sha256"] = evaluation.digest(rows)
                if key != "popular":
                    results[key]["paired"] = paired(vectors[key], vectors["popular"])
            cells.append({"seed": seed, "budget": budget, "train_users": len(sample),
                          "train_positives": sum(len(prefix.votes[u]) for u in sample),
                          "sample_sha256": evaluation.digest(sorted(sample)), "models": results,
                          "groups": cohort_metrics(prefix, users, targets, vectors)})
    return {**info, "cells": cells}


def cohort_metrics(prefix, users, targets, vectors):
    groups = {}
    for group in content_protocol.GROUPS:
        indices = [i for i, user in enumerate(users) if prefix.groups.get(user, "new_user") == group]
        models = {}
        for key, array in vectors.items():
            metrics = {name: float(array[indices, METRICS.index(name)].mean()) if indices else None
                       for name in ("recall", "ndcg")}
            if key != "popular":
                metrics["paired"] = paired(array[indices], vectors["popular"][indices], ("ndcg", "recall"))
            models[key] = metrics
        groups[group] = {"users": len(indices), "targets": sum(len(targets[users[i]]) for i in indices),
                         "models": models}
    return groups


def study(frame, version, snapshot_sha256):
    df = prepare(frame)
    last = int(df.event_time.max() + 8 * 3600) // DAY * DAY - 8 * 3600
    starts = [last - i * DAY for i in reversed(range(RULES["windows"]))]
    source = {"dataset_id": "shortvideo", "version": version, "snapshot_sha256": snapshot_sha256,
              "rows": len(df), "first": float(df.event_time.min()), "last": float(df.event_time.max())}
    protocol = {"source": source, "rules": RULES, "starts": starts}
    windows = [run_window(df, start) for start in starts]
    return {**protocol, "fingerprint": evaluation.digest(protocol), "windows": windows}
