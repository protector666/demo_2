"""A separate expanded-user protocol; legacy warm-user math is unchanged."""
from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import Path

from . import evaluation

SOURCE_BYTES = Path(__file__).read_bytes()
GROUPS = {"new_user": "无训练曝光", "no_positive": "有曝光、零训练正例", "one_positive": "一个训练正例", "warm": "至少两个训练正例"}


def group_for(user, seen, positives):
    if not seen.get(user):
        return "new_user"
    count = len(positives.get(user, ()))
    return "no_positive" if count == 0 else "one_positive" if count == 1 else "warm"


def expanded(warm):
    catalog = set(warm.catalog)
    targets, times, users, diagnostics = {}, {}, {}, {}
    for split in ("valid", "test"):
        part = getattr(warm, split)
        chosen = defaultdict(dict)
        positives = part.loc[evaluation.relevant(part)]
        counts = Counter(total_events=len(part), positive_events=len(positives))
        for row in positives.itertuples():
            if row.video_id not in catalog:
                counts["cold_item_events"] += 1
            elif row.video_id in warm.seen.get(row.user_id, ()):
                counts["seen_target_events"] += 1
            elif row.video_id in chosen[row.user_id]:
                counts["duplicate_target_events"] += 1
            else:
                chosen[row.user_id][row.video_id] = float(row.event_time)
                counts["target_events"] += 1
        targets[split] = {user: tuple(sorted(items)) for user, items in sorted(chosen.items())}
        times[split] = dict(sorted(chosen.items()))
        users[split] = sorted(chosen)
        diagnostics[split] = {name: int(counts[name]) for name in ("total_events", "positive_events", "cold_item_events", "seen_target_events", "duplicate_target_events", "target_events")}
        diagnostics[split]["evaluated_users"] = len(chosen)
    protocol = {key: value for key, value in warm.protocol.items() if key not in ("fingerprint", "counts", "target_user_sha256")}
    protocol.update(schema="content-low-history-v1", warm_user_rule="no history eligibility restriction; zero profiles use popularity",
        exclusion_priority=["outside train catalog", "train seen", "duplicate target", "eligible target"],
        counts={"train_rows": len(warm.train), "candidate_items": len(warm.catalog), **diagnostics},
        target_user_sha256={split: evaluation.digest(times[split]) for split in ("valid", "test")})
    fingerprint = evaluation.digest(protocol)
    protocol["fingerprint"] = fingerprint
    return replace(warm, targets=targets, target_times=times, users=users, protocol=protocol, fingerprint=fingerprint)


def group_results(content, popularity, model, samples=1000):
    result = []
    for key, label in GROUPS.items():
        selected = [row["user_id"] for row in content["per_user"] if group_for(row["user_id"], model.seen, model.positives) == key]
        selected_set = set(selected)
        left = {**popularity, "per_user": [row for row in popularity["per_user"] if row["user_id"] in selected_set]}
        right = {**content, "per_user": [row for row in content["per_user"] if row["user_id"] in selected_set]}
        paired = evaluation.paired_comparison(left, right, samples) if selected else None
        zero_profiles = sum(not model.profile_nonzero.get(user, False) for user in selected)
        means = {name: {metric: sum(row[metric] for row in value["per_user"]) / len(selected) if selected else None
            for metric in ("recall", "ndcg")} for name, value in (("content", right), ("popularity", left))}
        degenerate = bool(paired and any(value["ci_lower"] == value["ci_upper"] for value in paired["metrics"].values()))
        result.append({"key": key, "label": label, "users": len(selected), "targets": sum(row["target_count"] for row in right["per_user"]),
            "zero_profiles": zero_profiles, "paired": paired, **means,
            "warning": "空组，指标未定义。" if not selected else "样本少于30，仅描述当前样本。" if len(selected) < 30 else
                "配对区间退化，不能证明总体无差异。" if degenerate else "探索性分组；未作多重比较校正。"})
    return result
