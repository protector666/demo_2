"""Read paired Top 10 lists from a published KuaiRand experiment."""
import json
import math
from itertools import combinations

import numpy as np

from . import evaluation, kuairand_benchmark as benchmark

CUTOFFS = (3, 5, 10)
RANK_BANDS = tuple(zip((0, *CUTOFFS[:-1]), CUTOFFS))
CANDIDATE_GROUPS = ((11, 19, "11–19"), (20, 39, "20–39"), (40, None, "40 及以上"))
CONTRAST_DRAWS = 10_000
CHANGE_LABELS = {"unchanged": "榜单完全相同", "reordered": "仅顺序改变", "new_entries": "有新视频进入"}
ENTRY_TERMS = {"entered_ndcg": "新入榜的有效观看视频", "exited_ndcg": "移出的有效观看视频",
               "retained_ndcg": "保留的有效观看视频名次变化"}


def paired_rows(manifest, rankings):
    video_rows, category_rows = (rankings[name]["per_user"] for name in benchmark.MODEL_LABELS)
    users = [row["user_id"] for row in video_rows]
    if (len(users) != manifest["counts"]["evaluated_users"] or len(set(users)) != len(users)
            or users != [row["user_id"] for row in category_rows]):
        raise ValueError("两条基线的评估用户范围不同。")
    for before, after in zip(video_rows, category_rows):
        if any(before[key] != after[key] for key in ("target_ids", "candidate_count")):
            raise ValueError("两条基线的评估目标或候选口径不同。")
        yield before, after


def read_rankings(version):
    folder, manifest = benchmark.load(version)
    rankings = json.loads((folder / "rankings.json").read_bytes())
    return manifest, rankings


def load_users(version):
    manifest, rankings = read_rankings(version)
    return {before["user_id"]: (before, after) for before, after in paired_rows(manifest, rankings)}


def paired_summary(scores, samples, seed):
    before, after = scores.T
    difference = after - before
    lower, upper = evaluation.bootstrap_interval(difference, samples=samples, seed=seed)
    return {"item_rate": float(before.mean()), "category_affinity": float(after.mean()),
            "difference": float(difference.mean()), "ci_lower": lower, "ci_upper": upper}


def simultaneous_contrasts(groups, gains, seed):
    """Joint user bootstrap for the three differences of mean paired gains."""
    margin = None
    if all(len(group) >= 2 for group in gains):
        rng = np.random.default_rng(seed)
        errors = np.empty((len(groups), CONTRAST_DRAWS))
        for index, values in enumerate(gains):
            for start in range(0, CONTRAST_DRAWS, 100):
                batch = errors[index, start:start + 100]
                draws = rng.choice(values, size=(len(batch), len(values)), replace=True)
                batch[:] = draws.mean(axis=1) - groups[index]["ndcg"]["difference"]
        # For all pairwise contrasts, the largest absolute error is max(error) - min(error).
        margin = float(np.quantile(np.ptp(errors, axis=0), .95, method="higher"))

    rows = []
    for smaller, larger in combinations(groups, 2):
        gain = None
        if smaller["users"] and larger["users"]:
            gain = larger["ndcg"]["difference"] - smaller["ndcg"]["difference"]
        rows.append({"larger_group": larger["label"], "smaller_group": smaller["label"],
                     "larger_users": larger["users"], "smaller_users": smaller["users"], "difference": gain,
                     "ci_lower": gain - margin if margin is not None else None,
                     "ci_upper": gain + margin if margin is not None else None})
    return {"method": "stratified_bootstrap_max_abs_centered", "family_size": len(rows),
            "confidence_level": .95, "bootstrap_samples": CONTRAST_DRAWS if margin is not None else 0,
            "seed": seed, "rows": rows}


def analyze_candidate_groups(pairs, scores_at_ten, samples, seed):
    sizes = np.array([before["candidate_count"] for before, _ in pairs], dtype=int)
    targets = np.array([len(before["target_ids"]) for before, _ in pairs], dtype=int)
    if np.any(sizes <= 10) or np.any(targets >= sizes):
        raise ValueError("冻结候选集不符合前十评估的纳入条件。")
    groups = []
    gains = []
    for low, high, label in CANDIDATE_GROUPS:
        selected = sizes >= low
        if high is not None:
            selected &= sizes <= high
        users = int(selected.sum())
        scores = scores_at_ten[selected]
        gains.append(scores[:, 1] - scores[:, 0])
        groups.append({"min_candidates": low, "max_candidates": high, "label": label, "users": users,
                       "candidates": int(sizes[selected].sum()), "targets": int(targets[selected].sum()),
                       "ndcg": paired_summary(scores, samples, seed) if users else None})
    return groups, simultaneous_contrasts(groups, gains, seed)


def ndcg_at_cutoffs(manifest, rankings):
    pairs = sorted(paired_rows(manifest, rankings), key=lambda pair: pair[0]["user_id"])
    if not pairs:
        raise ValueError("冻结榜单没有可配对的用户。")
    weights = [1 / math.log2(rank + 1) for rank in range(1, CUTOFFS[-1] + 1)]
    scores = np.empty((len(pairs), 2, len(CUTOFFS)))
    contributions = np.empty_like(scores)
    for user_index, pair in enumerate(pairs):
        targets = set(pair[0]["target_ids"])
        if not targets or len(targets) != len(pair[0]["target_ids"]):
            raise ValueError("冻结榜单的有效观看目标为空或重复。")
        ideal_at_ten = sum(weights[:len(targets)])
        for model_index, row in enumerate(pair):
            items = row["ranking"]
            if len(items) != len(weights) or len(set(items)) != len(weights):
                raise ValueError("逐用户对照需要完整且无重复的 Top 10 榜单。")
            gains = [weight if item in targets else 0.0 for item, weight in zip(items, weights)]
            for index, (start, k) in enumerate(RANK_BANDS):
                ideal = sum(weights[:min(k, len(targets))])
                scores[user_index, model_index, index] = sum(gains[:k]) / ideal
                contributions[user_index, model_index, index] = sum(gains[start:k]) / ideal_at_ten
            if not math.isclose(scores[user_index, model_index, -1], row["ndcg"], rel_tol=0, abs_tol=1e-14):
                raise ValueError("逐用户 NDCG@10 与冻结成绩不一致。")
            if not math.isclose(sum(contributions[user_index, model_index]), row["ndcg"], rel_tol=0, abs_tol=1e-14):
                raise ValueError("名次区段之和与逐用户 NDCG@10 不一致。")

    samples = manifest["recipe"]["bootstrap_samples"]
    seed = manifest["recipe"]["bootstrap_seed"]
    rows = [{"k": k, **paired_summary(scores[:, :, index], samples, seed)} for index, k in enumerate(CUTOFFS)]
    segments = [{"first_rank": start + 1, "last_rank": end,
                 **paired_summary(contributions[:, :, index], samples, seed)}
                for index, (start, end) in enumerate(RANK_BANDS)]
    groups, contrasts = analyze_candidate_groups(pairs, scores[:, :, -1], samples, seed)
    return {"version": manifest["version"], "dataset_version": manifest["dataset_version"],
            "snapshot_sha256": manifest["snapshot_sha256"], "users": len(pairs),
            "bootstrap_samples": samples, "seed": seed, "confidence_level": 0.95,
            "rows": rows, "segments": segments,
            "candidate_groups": groups, "candidate_contrasts": contrasts}


def group_users(users):
    groups = {"improved": [], "declined": [], "tied": []}
    for user, (before, after) in users.items():
        delta = after["ndcg"] - before["ndcg"]
        if delta > 0:
            groups["improved"].append(user)
        elif delta < 0:
            groups["declined"].append(user)
        else:
            groups["tied"].append(user)
    return groups


def ranking_change(before, after):
    left, right = before["ranking"], after["ranking"]
    if any(len(items) != benchmark.K or len(set(items)) != benchmark.K for items in (left, right)):
        raise ValueError("榜单变化分析需要完整且无重复的 Top 10。")
    if left == right:
        if before["ndcg"] != after["ndcg"]:
            raise ValueError("完全相同的配对榜单具有不同的 NDCG@10。")
        return "unchanged"
    return "reordered" if set(left) == set(right) else "new_entries"


def summarize_ranking_changes(records):
    n = len(records)
    if not n:
        raise ValueError("榜单变化分析缺少配对用户。")
    groups = {key: [] for key in CHANGE_LABELS}
    for row in records:
        groups[row["ranking_change"]].append(row["delta_ndcg"])
    groups["total"] = [row["delta_ndcg"] for row in records]
    rows = []
    for key, values in groups.items():
        up = [v for v in values if v > 0]
        down = [v for v in values if v < 0]
        net = math.fsum(values)
        rows.append({"change_type": key, "label": CHANGE_LABELS.get(key, "全体用户"), "users": len(values),
                     "improved": len(up), "declined": len(down), "tied": len(values) - len(up) - len(down),
                     "mean_difference": net / len(values) if values else None,
                     "positive_contribution": math.fsum(up) / n, "negative_contribution": math.fsum(down) / n,
                     "net_contribution": net / n})
    return rows


def entry_components(before, after):
    """Attribute the paired difference at each video's observed ranks using the user's full IDCG@10."""
    targets = set(before["target_ids"])
    if not targets or len(targets) != len(before["target_ids"]):
        raise ValueError("冻结榜单的有效观看目标为空或重复。")
    ideal = math.fsum(1 / math.log2(rank + 1) for rank in range(1, min(benchmark.K, len(targets)) + 1))
    left, right = ({item: 1 / math.log2(rank + 1) / ideal
                    for rank, item in enumerate(row["ranking"], 1) if item in targets} for row in (before, after))
    parts = {
        "entered_ndcg": math.fsum(right[item] for item in right.keys() - left.keys()),
        "exited_ndcg": math.fsum(-left[item] for item in left.keys() - right.keys()),
        "retained_ndcg": math.fsum(right[item] - left[item] for item in left.keys() & right.keys()),
    }
    if not math.isclose(math.fsum(parts.values()), after["ndcg"] - before["ndcg"], rel_tol=0, abs_tol=1e-14):
        raise ValueError("三项贡献之和与该用户冻结的 NDCG@10 差值不符。")
    return parts


def summarize_entry_components(records, samples, seed):
    selected = [row for row in records if row["ranking_change"] == "new_entries"]
    rows = []
    for key, label in {**ENTRY_TERMS, "total": "合计"}.items():
        field = "delta_ndcg" if key == "total" else key
        amount = math.fsum(row[field] for row in selected)
        rows.append({"component": key, "label": label,
                     "group_mean": amount / len(selected) if selected else None,
                     "cohort_contribution": amount / len(records)})
    # Preserve dependence between components, including ties. Fix the user order for replay.
    selected.sort(key=lambda r: r["user_id"])
    replacements = [r["entered_ndcg"] + r["exited_ndcg"] for r in selected]
    differences = [r["retained_ndcg"] - replacement for r, replacement in zip(selected, replacements)]
    draws = samples if len(selected) >= 2 else 0
    bounds = evaluation.bootstrap_interval(differences, samples=draws, seed=seed)
    contrast = {"contrast": "retained_minus_net_replacement", "method": "paired_user_percentile_bootstrap",
                "group_users": len(selected), "bootstrap_samples": draws, "seed": seed, "confidence_level": 0.95,
                "replacement_mean": math.fsum(replacements) / len(selected) if selected else None,
                "retained_mean": math.fsum(r["retained_ndcg"] for r in selected) / len(selected) if selected else None,
                "difference": math.fsum(differences) / len(selected) if selected else None,
                "ci_lower": bounds[0] if bounds else None, "ci_upper": bounds[1] if bounds else None}
    return {"group_users": len(selected), "cohort_users": len(records), "rows": rows, "paired_contrast": contrast}


def comparison(before, after):
    displayed = set(before["ranking"]) | set(after["ranking"])
    change = ranking_change(before, after)
    return {
        "user_id": before["user_id"],
        "ranking_change": change, "ranking_change_label": CHANGE_LABELS[change],
        "entry_components": entry_components(before, after) if change == "new_entries" else None,
        "candidate_count": before["candidate_count"],
        "target_count": len(before["target_ids"]),
        "hit_ids": [item for item in before["target_ids"] if item in displayed],
        "item_rate": {"ranking": before["ranking"], "ndcg": before["ndcg"]},
        "category_affinity": {"ranking": after["ranking"], "ndcg": after["ndcg"]},
    }
