"""VK refresh experiment: select solely on history, then rank before opening each window."""
from collections import Counter, defaultdict
from copy import copy
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from app import evaluation, pipeline, weekly_routes
from app.ranking_diagnostics import require
from research import weekly_data as vk
from research.run_reliability import fit

PLAN_SHA = "c3b29c2e8b552b82f17cb0e79fdd80795b6fe2b9c5bab7a3827377af59ffc129"


def locked_plan():
    path = ROOT / "docs/refresh-plan.json"
    require(pipeline.sha256_file(path) == PLAN_SHA, "动态更新方案已改变。")
    return json.loads(path.read_bytes())


def sample(data, source, plan):
    excluded = vk.verify_inputs(data, source, plan)
    previous = weekly_routes.weekly_report()
    require(evaluation.digest(previous) == plan["previous_sha256"] and
            previous["plan"]["history"] == plan["history"], "上轮用户方案不符。")
    pool = set(vk.read_weeks(source, plan["history"]).user_id)
    old = vk.allocate(pool, excluded, previous["plan"]["sample"])
    require(evaluation.digest(sorted(old)) == previous["history"]["users_sha256"], "上轮用户集合不符。")
    selected = vk.allocate(pool, old | excluded, plan["sample"])
    require(selected.isdisjoint(old | excluded), "与旧用户重叠。")
    frame = vk.read_weeks(source, plan["history"], selected)
    initial = vk.freeze_history(frame, plan)
    require(set(initial.seen) == selected, "训练用户不完整。")
    receipt = dict(pool=len(pool), workspace=len(excluded), previous=len(old), overlap=0,
                   selected=len(selected), users_sha256=evaluation.digest(sorted(selected)),
                   warm=len(initial.users), warm_sha256=evaluation.digest(initial.users),
                   rows=len(frame), candidates=len(initial.catalog), catalog_sha256=evaluation.digest(initial.catalog))
    return initial, receipt


def train_model(history, seed, plan):
    return fit(history.train, history.catalog, history.mask, "multi", seed, plan["bpr"])


def seen_before(frame, end):
    require(len(frame) and frame.week.min() == 0 and frame.week.max() == end, "训练周次不完整或含未来信息。")
    return frame.groupby("user_id").video_id.agg(frozenset).to_dict()


def prepare_additions(frame, old_catalog, end):
    added = set(frame.video_id) - set(old_catalog)
    recent = frame.loc[frame.week.between(end - 3, end)]
    rows = recent.loc[vk.relevant(recent) & recent.video_id.isin(added)]
    support = rows.groupby("video_id").user_id.nunique().to_dict()
    return sorted(added, key=lambda v: (-support.get(v, 0), v))


def insert_fresh(original, fresh, seen, slots, k):
    result = list(original)
    unseen = (v for v in fresh if v not in seen)
    for position in slots:
        item = next(unseen, None)
        if item is None:
            break
        result.insert(position - 1, item)
    return result[:k]


def serving_view(model, catalog, seen):
    """Restrict the scored item rows and mask current exposures without changing the fitted model."""
    view = copy(model)
    if model.catalog != catalog:
        indices = [model.item_index[v] for v in catalog]
        view.catalog = catalog
        view.item_index = {v: i for i, v in enumerate(catalog)}
        view.item_factors = model.item_factors[indices]
        view.item_bias = model.item_bias[indices]
    view.seen = {u: frozenset(v for v in vs if v in view.item_index) for u, vs in seen.items()}
    return view


def recommend(arm, initial, frozen, rolling, seen, fresh, plan):
    require(arm in plan["arms"], "更新策略不存在。")
    model = rolling if arm in ("model", "both") else frozen
    catalog = rolling.catalog if arm == "both" else initial.catalog
    view = serving_view(model, catalog, seen)
    k = plan["top_k"]
    results = {}
    for u in initial.users:
        items = view.rank(u, k)
        if arm == "catalog":
            items = insert_fresh(items, fresh, seen[u], plan["slots"], k)
        results[u] = items
    return results


def future_targets(frame, span, users, seen):
    require(frame.week.between(*span).all(), "目标周次不符。")
    eligible = set(users)
    positive = frame.loc[vk.relevant(frame)]
    counts = Counter(dict(cold_user=0, seen=0, duplicate=0, targets=0))
    targets = defaultdict(set)
    for row in positive.itertuples():
        u, v = row.user_id, row.video_id
        if u not in eligible:
            counts["cold_user"] += 1
        elif v in seen[u]:
            counts["seen"] += 1
        elif v in targets[u]:
            counts["duplicate"] += 1
        else:
            counts["targets"] += 1
            targets[u].add(v)
    require(targets and sum(counts.values()) == len(positive), "目标统计为空或无法闭合。")
    return {u: sorted(vs) for u, vs in targets.items()}, dict(rows=len(frame), positive=len(positive), **counts)
