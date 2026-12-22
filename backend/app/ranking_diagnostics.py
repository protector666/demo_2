"""Read-only diagnostics for verified, train-frozen ShortVideo rankings."""
from collections import Counter, defaultdict
from dataclasses import dataclass
import hashlib
import io
import zipfile
from math import fsum, isclose, isfinite
import threading

import numpy as np
import pandas as pd

from . import evaluation, experiment_artifacts, pipeline, ranking_models, recommendation

AXES = {
    "activity": ("1 天", "2 天", "3 天及以上"),
    "history": ("1–20 个", "21–60 个", "61 个及以上"),
    "interest": ("低于 30%", "30% 至不足 60%", "60% 及以上", "分类未知"),
}
MIN_INTERVAL_USERS = 30
FIELDS = ["user_id", "video_id", "event_time", "watch_time", "liked", "known_fields", "duration", "category", "period", "watch_ratio"]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def train_facts(train):
    """The holdout can select users but must never define their histories."""
    active, seen = defaultdict(set), defaultdict(set)
    interests, recent = defaultdict(Counter), defaultdict(list)
    popularity, catalog = Counter(), {}
    for row, positive in zip(train.itertuples(), evaluation.relevant(train), strict=True):
        user, video = row.user_id, row.video_id
        active[user].add(int((row.event_time + 8 * 3600) // 86400))
        seen[user].add(video)
        category = str(row.category).strip()
        if category in ("", "未知", "未分类"):
            category = None
        duration = float(row.duration)
        catalog[video] = dict(category=category, duration=duration if isfinite(duration) and duration > 0 else None)
        if positive:
            popularity[video] += 1
            recent[user].append(dict(video_id=video, category=category, time=row.event_time))
            if category:
                interests[user][category] += 1
    profiles = {}
    for user in seen:
        days, items = len(active[user]), len(seen[user])
        counts = interests[user]
        known = sum(counts.values())
        share = max(counts.values()) / known if known else None
        profiles[user] = dict(days=days, items=items, known=known, share=share,
                              leading=counts.most_common(1)[0][0] if known else None,
                              recent=recent[user][-5:][::-1],
                              groups=dict(activity=min(days, 3) - 1, history=(items > 20) + (items > 60),
                                          interest=3 if share is None else (share >= .3) + (share >= .6)))
    for video, meta in catalog.items():
        meta["positive_events"] = popularity[video]
    return profiles, catalog


@dataclass
class Reference:
    plan: evaluation.EvaluationPlan
    profiles: dict
    catalog: dict
    neighbors: recommendation.Recommender | None = None


class SnapshotReader:
    """One derived reference per app. Recheck snapshot bytes even on a cache hit."""
    def __init__(self):
        self.lock = threading.Lock()
        self.cached = None

    def load(self, dataset, config):
        path = pipeline.snapshot_directory(dataset["id"], dataset["version"]) / "data.csv"
        with self.lock, path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
            require(digest == dataset["snapshot_sha256"], "数据快照文件与版本清单不一致。")
            if (self.cached and self.cached.plan.fingerprint == config["protocol_fingerprint"]
                    and self.cached.plan.protocol["source"]["snapshot_sha256"] == digest
                    and self.cached.plan.protocol["source"]["dataset_version"] == dataset["version"]):
                return self.cached
            stream.seek(0)
            frame = pd.read_csv(stream, dtype=str, keep_default_na=False, usecols=FIELDS)
            frame["duration"] = pd.to_numeric(frame.duration, errors="coerce")
            plan = evaluation.prepare_protocol(frame, dataset, top_k=config["top_k"])
            require(plan.fingerprint == config["protocol_fingerprint"], "无法从当前快照复现评估协议。")
            self.cached = Reference(plan, *train_facts(plan.train))
            return self.cached


def verified_rows(plan, package):
    """Re-score saved lists with the existing evaluator, without refitting."""
    experiment = package["experiment"]
    config = experiment["config"]
    test = package["evaluation"]["test"]
    require(experiment["status"] == "completed" and package["evaluation"]["protocol"] == plan.protocol
            and config["evaluation_protocol"] == plan.protocol and config["top_k"] == plan.protocol["top_k"]
            and config["candidate_items"] == len(plan.catalog) and config["evaluated_users"] == len(plan.users["test"])
            and config["protocol_fingerprint"] == plan.fingerprint and test["split"] == "test"
            and test["top_k"] == plan.protocol["top_k"] and test["protocol_fingerprint"] == plan.fingerprint
            and test["diagnostics"] == plan.protocol["counts"]["test"],
            "留出分区、目标或协议与快照不一致。")
    records = {row["user_id"]: row for row in test["per_user"]}
    require(len(records) == len(test["per_user"]) and sorted(records) == plan.users["test"],
            "测试用户缺失或重复。")

    class Replay:
        def rank(self, user, top_k):
            return records[user]["ranking"]

    checked = evaluation.evaluate_rankings(plan, Replay(), bootstrap_samples=0)
    require(all(records[row["user_id"]] == row for row in checked["per_user"]),
            "榜单目标、时间或逐用户指标无法复算。")
    for name in ("recall", "ndcg", "coverage"):
        actual = checked["metrics"][name]
        expected = test["metrics"][name]
        require(experiment["metrics"][name] == expected and
                (actual == expected or (actual is not None and expected is not None and isclose(actual, expected))),
                "榜单与保存的汇总指标不一致。")
    return records


ACCURACY = ("ndcg", "recall", "precision")


def score(row, metric):
    if metric == "precision":
        return row["hit_count"] / len(row["ranking"])
    if metric == "hit_rate":
        return int(row["hit_count"] > 0)
    return row[metric]


def metric_summary(users, records, catalog_size):
    rows = [records[user] for user in users]
    hit_users = sum(row["hit_count"] > 0 for row in rows)
    unique = len({video for row in rows for video in row["ranking"]})
    return dict(hit_users=hit_users, hit_targets=sum(row["hit_count"] for row in rows), distinct=unique,
                hit_rate=hit_users / len(rows) if rows else None, coverage=unique / catalog_size if rows else None,
                **{key: fsum(score(row, key) for row in rows) / len(rows) if rows else None for key in ACCURACY})


def paired_delta(differences):
    ci = (evaluation.bootstrap_interval(differences, 2000)
          if len(differences) >= MIN_INTERVAL_USERS and len(set(differences)) > 1 else None)
    return dict(delta=fsum(differences) / len(differences) if differences else None, interval=ci)


def summarize(users, models, catalog_size):
    result = dict(users=len(users), targets=sum(models[0][user]["target_count"] for user in users),
                  metrics=[metric_summary(users, model, catalog_size) for model in models], paired={})
    if len(models) == 2 and users:
        for key in (*ACCURACY, "hit_rate"):
            differences = [score(models[1][u], key) - score(models[0][u], key) for u in users]
            result["paired"][key] = paired_delta(differences)
    return result


def training_summary(ref, models, rule):
    members = rule.training_members(ref.plan.train)
    eligible = [user for user in ref.plan.users["test"] if user in members]
    return dict(scope="train_only", training_users=len(members),
                **summarize(eligible, models, len(ref.catalog)))


def outcome(a, b, metric):
    if score(a, metric) == score(b, metric):
        return "tie"
    return "gain" if score(b, metric) > score(a, metric) else "loss"


def transitions(users, a, b, metric):
    groups = {key: [] for key in ("gain", "loss", "tie")}
    for user in users:
        groups[outcome(a[user], b[user], metric)].append(score(b[user], metric) - score(a[user], metric))
    return {key: dict(users=len(values), contribution=fsum(values) / len(users) if users else None)
            for key, values in groups.items()}


def ranking_gap(row):
    # A perfect ordering cannot return more distinct targets than available slots.
    return min(row["target_count"], len(row["ranking"])) - row["hit_count"]


def failure_breakdown(ref, models):
    plan = ref.plan
    users = plan.users["test"]
    k = plan.protocol["top_k"]
    available = [len(plan.catalog) - len(plan.seen[u]) for u in users]
    # Count people left with no target after each gate separately from excluded events.
    positives = plan.test.loc[evaluation.relevant(plan.test)]
    warm = positives.loc[positives.user_id.isin(plan.warm_users)]
    in_catalog = warm.loc[warm.video_id.isin(plan.catalog)]
    counts = [int(frame.user_id.nunique()) for frame in (positives, warm, in_catalog)]
    result = dict(positive_users=counts[0], cold_users=counts[0] - counts[1],
                  outside_only=counts[1] - counts[2], seen_only=counts[2] - len(users),
                  minimum_candidates=min(available, default=None), short_lists=sum(n < k for n in available),
                  capacity_loss=sum(max(0, len(plan.targets["test"][u]) - k) for u in users),
                  ranking=[dict(gap=sum(ranking_gap(m[u]) for u in users),
                                users=sum(ranking_gap(m[u]) > 0 for u in users)) for m in models])
    if len(models) == 2:
        result["changes"] = {metric: transitions(users, *models, metric) for metric in ACCURACY}
        hits = Counter()
        for u in users:
            left, right = (set(m[u]["ranking"]) for m in models)
            for item in plan.targets["test"][u]:
                hits[item in left, item in right] += 1
        result["targets"] = dict(both=hits[True, True], gained=hits[False, True],
                                 lost=hits[True, False], neither=hits[False, False])
    return result


def overview(ref, models):
    counts = ref.plan.protocol["counts"]["test"]
    users = ref.plan.users["test"]
    require(counts["positive_events"] == sum(counts[k] for k in (
        "cold_user_events", "cold_item_events", "seen_target_events", "duplicate_target_events", "target_events"))
        and counts["cold_user_events"] == counts["new_user_events"] + counts["insufficient_history_events"],
        "排除数量与相关事件不守恒。")
    axes = {}
    for key, labels in AXES.items():
        axes[key] = []
        for index, label in enumerate(labels):
            group = [u for u in users if ref.profiles[u]["groups"][key] == index]
            axes[key].append(dict(index=index, label=label, **summarize(group, models, len(ref.catalog))))
    return dict(counts=counts, catalog=len(ref.catalog), groups=axes, minimum=MIN_INTERVAL_USERS,
                failures=failure_breakdown(ref, models),
                overall=summarize(users, models, len(ref.catalog)))


def bpr_reasons(package, user, ranking, plan):
    """Only show score components if the saved factors reproduce the displayed list."""
    entry = next((file for file in package.get("files", []) if file["name"] == "model.npz"), None)
    if not entry:
        return {}
    path = experiment_artifacts.artifact_directory(package["experiment"]["id"]) / "model.npz"
    data = path.read_bytes()
    require(experiment_artifacts.digest(data) == entry["sha256"], "模型文件指纹已改变。")
    with np.load(io.BytesIO(data), allow_pickle=False) as saved:
        items = saved["items"].tolist()
        positions = np.flatnonzero(saved["users"] == user)
        require(tuple(items) == plan.catalog and len(positions) == 1, "模型用户或目录与实验不一致。")
        factors = saved["user_factors"][positions[0]]
        affinity = np.einsum("ij,j->i", saved["item_factors"], factors, optimize=False)
        bias = saved["item_bias"]
    scores = affinity + bias
    require(np.isfinite(scores).all(), "模型分数不可用。")
    index = {item: i for i, item in enumerate(items)}
    scores[[index[item] for item in plan.seen[user]]] = -np.inf
    order = ranking_models.top_indices(scores, len(ranking))
    if [items[i] for i in order] != ranking:
        return {}
    return {items[i]: dict(method="bpr_score", affinity=float(affinity[i]), bias=float(bias[i]),
                           score=float(scores[i])) for i in order}


def knn_reasons(ref, user, ranking):
    # Reconstruct actual neighbor contributions only when the complete replay matches.
    if ref.neighbors is None:
        ref.neighbors = recommendation.Recommender(ref.plan.train, "itemknn")
    model = ref.neighbors
    replay = model.rank(user, len(ranking))
    if [item["video_id"] for item in replay] != ranking:
        return {}
    reasons = {}
    for entry in replay:
        video = entry["video_id"]
        reason = dict(method=entry["method"])
        if entry["similarity_score"]:
            score, source = max((weight, item) for item in model.context_items(user)
                                for neighbor, weight in model.nearest(item) if neighbor == video)
            reason.update(source=source, contribution=score)
        reasons[video] = reason
    return reasons


def cases(ref, models, packages, focus):
    def matches(user):
        if focus.q not in user:
            return False
        if focus.axis and ref.profiles[user]["groups"][focus.axis] != focus.group:
            return False
        if focus.outcome in ("gain", "loss", "tie"):
            return outcome(models[0][user], models[1][user], focus.metric) == focus.outcome
        if focus.outcome in ("gap_a", "gap_b"):
            return ranking_gap(models[int(focus.outcome == "gap_b")][user]) > 0
        hits = [model[user]["hit_count"] > 0 for model in models]
        return {"all": True, "hit": any(hits), "miss": not any(hits), "different": len(set(hits)) > 1}[focus.outcome]

    users = [user for user in ref.plan.users["test"] if matches(user)]
    result = dict(total=len(users), page=focus.page, item=None)
    if focus.page > len(users):
        return result
    user = users[focus.page - 1]
    rows = [model[user] for model in models]
    targets = rows[0]["target_ids"]
    ranks = [{item: i for i, item in enumerate(row["ranking"], 1)} for row in rows]
    lists = []
    for index, (package, row) in enumerate(zip(packages, rows, strict=True)):
        algorithm = package["experiment"]["algorithm"]
        reasons = {}
        if algorithm == "itemknn":
            reasons = knn_reasons(ref, user, row["ranking"])
        elif algorithm == "bpr":
            try:
                reasons = bpr_reasons(package, user, row["ranking"], ref.plan)
            except (zipfile.BadZipFile, EOFError) as exc:
                raise ValueError("无法读取 BPR 模型文件。") from exc
        method = "unverified" if algorithm in ("bpr", "itemknn") else algorithm
        entries = []
        for video in row["ranking"]:
            other = ranks[1 - index].get(video) if len(rows) == 2 else None
            entries.append(dict(video_id=video, hit=video in targets, other_rank=other,
                                reason=reasons.get(video, dict(method=method)), **ref.catalog[video]))
        lists.append(dict(hit_count=row["hit_count"], recall=row["recall"], ndcg=row["ndcg"], precision=score(row, "precision"),
                          ranking_gap=ranking_gap(row), entries=entries))
    result["item"] = dict(user_id=user, profile=ref.profiles[user], lists=lists,
                          targets=[dict(video_id=v, ranks=[r.get(v) for r in ranks], **ref.catalog[v]) for v in targets])
    return result
