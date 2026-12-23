"""One train-frozen, full-catalog ranking protocol shared by every ranker."""
import hashlib
import json
import math
from collections import Counter, defaultdict
from dataclasses import dataclass

import numpy as np
import pandas as pd

SCHEMA = "ranking-protocol-v1"
BOOTSTRAP_SEED = 1729


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def relevant(frame):
    """An unknown like is never inferred to be a positive label."""
    likes = frame.get("liked", pd.Series(False, index=frame.index)).fillna("").astype(str).str.strip().str.lower()
    if "known_fields" in frame:
        def known(value):
            if isinstance(value, str):
                try:
                    value = json.loads(value)
                except ValueError:
                    return False
            return isinstance(value, dict) and value.get("liked") is True
        known_likes = frame.known_fields.map(known)
    else:
        known_likes = likes.isin(["true", "false", "1", "0", "1.0", "0.0", "yes", "no"])
    return pd.to_numeric(frame.watch_time).gt(3) | (likes.isin(["true", "1", "1.0", "yes"]) & known_likes)


@dataclass
class EvaluationPlan:
    train: pd.DataFrame
    valid: pd.DataFrame
    test: pd.DataFrame
    catalog: tuple
    seen: dict
    warm_users: frozenset
    targets: dict
    target_times: dict
    users: dict
    protocol: dict
    fingerprint: str


def chronological_split(frame):
    """Ratios count distinct timestamps, so a tie cannot straddle partitions."""
    ordered = frame.copy()
    for column in ("user_id", "video_id"):
        if ordered[column].isna().any() or ordered[column].astype(str).str.strip().eq("").any():
            raise ValueError("评估的用户和视频ID不能为空。")
        ordered[column] = ordered[column].astype(str)
    ordered["event_time"] = pd.to_numeric(ordered.event_time, errors="coerce")
    if not np.isfinite(ordered.event_time).all():
        raise ValueError("评估需要有限的精确曝光时间。")
    ordered = ordered.sort_values(["event_time", "user_id", "video_id"], kind="stable").reset_index(drop=True)
    times = sorted(ordered.event_time.unique())
    if len(times) < 3:
        raise ValueError("严格70/15/15划分至少需要3个不同时间点。")
    first = min(max(1, int(len(times) * .7)), len(times) - 2)
    second = min(max(first + 1, int(len(times) * .85)), len(times) - 1)
    valid_start, test_start = float(times[first]), float(times[second])
    return ({"train": ordered.loc[ordered.event_time.lt(valid_start)].copy(),
        "valid": ordered.loc[ordered.event_time.ge(valid_start) & ordered.event_time.lt(test_start)].copy(),
        "test": ordered.loc[ordered.event_time.ge(test_start)].copy()}, valid_start, test_start)


def prepare_protocol(frame, dataset, top_k=10, seed=42, max_users=None):
    if top_k < 1 or top_k > 100:
        raise ValueError("Top-K必须为1至100。")
    if max_users is not None:
        raise ValueError("统一评估不按模型或种子抽测试用户；请先建立有界用户数据版本。")
    snapshot_sha256 = dataset.get("snapshot_sha256")
    if not isinstance(snapshot_sha256, str) or len(snapshot_sha256) != 64:
        raise ValueError("统一评估必须绑定当前不可变快照的SHA256。")
    parts, valid_start, test_start = chronological_split(frame)
    split = {"method": "global_distinct_timestamp_70_15_15", "valid_start": valid_start, "test_start": test_start}
    return assemble_protocol(parts, dataset, top_k, split, SCHEMA, BOOTSTRAP_SEED)


def assemble_protocol(parts, dataset, top_k, split_info, schema, bootstrap_seed):
    """Share catalog, warm-user and target rules across explicitly identified time splits."""
    snapshot_sha256 = dataset["snapshot_sha256"]
    train = parts["train"]
    catalog = tuple(sorted(train.video_id.unique()))
    catalog_set = set(catalog)
    seen, positives = defaultdict(set), defaultdict(set)
    for row in train.itertuples():
        seen[row.user_id].add(row.video_id)
    for row in train.loc[relevant(train)].itertuples():
        positives[row.user_id].add(row.video_id)
    warm = frozenset(user for user, items in positives.items() if len(items) >= 2)
    targets, target_times, users, heldout_counts = {}, {}, {}, {}
    for split in ("valid", "test"):
        part = parts[split]
        chosen = defaultdict(dict)
        counts = Counter(total_events=len(part), total_users=part.user_id.nunique(), positive_events=int(relevant(part).sum()))
        for row in part.loc[relevant(part)].itertuples():
            if row.user_id not in warm:
                counts["cold_user_events"] += 1
                counts["new_user_events" if row.user_id not in seen else "insufficient_history_events"] += 1
            elif row.video_id not in catalog_set:
                counts["cold_item_events"] += 1
            elif row.video_id in seen[row.user_id]:
                counts["seen_target_events"] += 1
            elif row.video_id in chosen[row.user_id]:
                counts["duplicate_target_events"] += 1
            else:
                chosen[row.user_id][row.video_id] = float(row.event_time)
                counts["target_events"] += 1
        users[split] = sorted(chosen)
        targets[split] = {user: tuple(sorted(chosen[user])) for user in users[split]}
        target_times[split] = {user: chosen[user] for user in users[split]}
        defaults = {key: 0 for key in ("cold_user_events", "new_user_events", "insufficient_history_events", "cold_item_events", "seen_target_events", "duplicate_target_events", "target_events")}
        heldout_counts[split] = {**defaults, **{key: int(value) for key, value in counts.items()},
            "eligible_users": len(chosen), "evaluated_users": len(chosen),
            "target_items": len({item for items in targets[split].values() for item in items}),
            "cold_users": int(part.loc[~part.user_id.isin(warm), "user_id"].nunique()),
            "new_users": int(part.loc[~part.user_id.isin(seen), "user_id"].nunique()),
            "insufficient_history_users": int(part.loc[part.user_id.isin(seen) & ~part.user_id.isin(warm), "user_id"].nunique()),
            "cold_items": int(part.loc[~part.video_id.isin(catalog_set), "video_id"].nunique())}
    protocol = {"schema": schema,
        "source": {"dataset_id": dataset["id"], "dataset_version": dataset["version"], "snapshot_sha256": snapshot_sha256,
            "source_quality": dataset.get("quality", {}).get("source_quality", {"status": "legacy_unverified", "upstream_verified": False})},
        "split": {**split_info,
            "rows": {name: len(part) for name, part in parts.items()}},
        "relevance": "watch_time > 3 seconds OR explicitly known liked=true",
        "candidate_catalog": "all videos exposed in train; full-catalog ranking; no sampled candidate negatives",
        "seen_filter": "all train exposures for both valid and test; no validation feedback incorporated",
        "warm_user_rule": "at least 2 distinct relevant train videos",
        "target_rule": "all distinct eligible novel positive videos per user in each holdout; earliest time retained per target",
        "metric_aggregation": "macro user recall; binary NDCG with ideal min(K,target_count); coverage over full train catalog",
        "history_policy": "frozen train only for both valid and test",
        "user_selection": "all eligible users; identical across models and training seeds",
        "top_k": int(top_k), "candidate_sha256": digest(catalog),
        "target_user_sha256": {split: digest(target_times[split]) for split in ("valid", "test")},
        "counts": {"train_rows": len(train), "valid_rows": len(parts["valid"]), "test_rows": len(parts["test"]),
            "train_users": int(train.user_id.nunique()), "warm_users": len(warm), "candidate_items": len(catalog),
            **heldout_counts},
        "confidence_interval": {"method": "percentile user bootstrap", "level": .95, "seed": bootstrap_seed}}
    fingerprint = digest(protocol)
    protocol["fingerprint"] = fingerprint
    return EvaluationPlan(**parts, catalog=catalog, seen={u: frozenset(v) for u, v in seen.items()}, warm_users=warm,
        targets=targets, target_times=target_times, users=users, protocol=protocol, fingerprint=fingerprint)


def bootstrap_interval(values, samples=1000, seed=BOOTSTRAP_SEED):
    values = np.asarray(values, dtype=float)
    if not len(values) or samples == 0:
        return None
    if samples < 100 or samples > 10000:
        raise ValueError("Bootstrap次数必须为100至10000。")
    # Batches bound memory independently of the number of research users.
    rng, means = np.random.default_rng(seed), []
    for start in range(0, samples, 100):
        indices = rng.integers(0, len(values), size=(min(100, samples - start), len(values)))
        means.extend(values[indices].mean(axis=1))
    return [float(value) for value in np.quantile(means, [.025, .975])]


def evaluate_rankings(plan, ranker, split="test", bootstrap_samples=1000, cancel_check=None):
    if split not in {"valid", "test"}:
        raise ValueError("只能评估valid或test留出分区。")
    catalog, covered, per_user = set(plan.catalog), set(), []
    top_k = plan.protocol["top_k"]
    for user in plan.users[split]:
        if cancel_check:
            cancel_check()
        entries = ranker.rank(user, top_k)
        ranking = [str(entry["video_id"]) if isinstance(entry, dict) else str(entry) for entry in entries]
        if len(ranking) > top_k or len(set(ranking)) != len(ranking):
            raise ValueError("模型输出超过Top-K或含重复视频。")
        if set(ranking) - catalog or set(ranking) & plan.seen.get(user, frozenset()):
            raise ValueError("模型候选包含训练目录外或用户训练已曝光视频。")
        # Avoid copying the entire candidate catalog for every user.
        seen_count = len(catalog.intersection(plan.seen.get(user, ())))
        expected_length = min(top_k, len(catalog) - seen_count)
        if len(ranking) != expected_length:
            raise ValueError("模型未返回完整可用Top-K；不能通过省略候选改变覆盖率。")
        target_ids = list(plan.targets[split][user])
        target_set = set(target_ids)
        hits = sum(item in target_set for item in ranking)
        dcg = sum(1 / math.log2(index + 2) for index, item in enumerate(ranking) if item in target_set)
        ideal = sum(1 / math.log2(index + 2) for index in range(min(top_k, len(target_ids))))
        covered.update(ranking)
        per_user.append({"user_id": user, "target_ids": target_ids, "target_times": plan.target_times[split][user],
            "target_count": len(target_ids), "ranking": ranking, "hit_count": hits,
            "recall": hits / len(target_ids), "ndcg": dcg / ideal})
    metrics = {name: float(np.mean([row[name] for row in per_user])) if per_user else None for name in ("recall", "ndcg")}
    metrics["coverage"] = len(covered) / len(catalog) if per_user else None
    metrics["ci95"] = {name: bootstrap_interval([row[name] for row in per_user], bootstrap_samples) for name in ("recall", "ndcg")}
    return {"metrics": metrics, "per_user": per_user, "protocol_fingerprint": plan.fingerprint,
        "split": split, "top_k": top_k, "diagnostics": plan.protocol["counts"][split],
        "confidence_interval_samples": bootstrap_samples}


def paired_comparison(left, right, bootstrap_samples=2000):
    if not left.get("protocol_fingerprint") or left.get("protocol_fingerprint") != right.get("protocol_fingerprint"):
        raise ValueError("配对比较要求相同且非空的评估协议指纹。")
    if left.get("split") != right.get("split") or left.get("top_k") != right.get("top_k"):
        raise ValueError("配对比较要求同一留出分区和Top-K。")
    left_rows = {row["user_id"]: row for row in left["per_user"]}
    right_rows = {row["user_id"]: row for row in right["per_user"]}
    if len(left_rows) != len(left["per_user"]) or len(right_rows) != len(right["per_user"]) or not left_rows or set(left_rows) != set(right_rows):
        raise ValueError("配对比较要求完全相同且不重复的评估用户。")
    users = sorted(left_rows)
    if any(left_rows[user]["target_ids"] != right_rows[user]["target_ids"] or left_rows[user].get("target_times") != right_rows[user].get("target_times") for user in users):
        raise ValueError("配对比较要求每位用户的目标视频和时间完全一致。")
    metrics = {}
    for name in ("recall", "ndcg"):
        differences = [right_rows[user][name] - left_rows[user][name] for user in users]
        interval = bootstrap_interval(differences, bootstrap_samples)
        metrics[name] = {"difference": float(np.mean(differences)), "ci_lower": interval[0], "ci_upper": interval[1],
            "interval_excludes_zero": interval[0] > 0 or interval[1] < 0}
    return {"protocol_fingerprint": left["protocol_fingerprint"], "split": left["split"], "top_k": left["top_k"],
        "paired_users": len(users), "direction": "right minus left", "metrics": metrics,
        "method": "paired percentile user bootstrap", "bootstrap_samples": bootstrap_samples,
        "seed": BOOTSTRAP_SEED, "confidence_level": .95, "warning": "用户bootstrap不涵盖训练种子、源文件缺陷或平台曝光机制的不确定性。"}
