"""New VK cohort and strictly historical, common serving rules for the cadence study."""
import json
from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from research import refresh_data as prior
from research.refresh_data import evaluation, pipeline, require, vk, weekly_routes

PLAN_SHA = "4f39f8140607ee887592164b7e1d15b88dbb7f673dac5f269de1f480efd1851a"


def locked_plan():
    path = ROOT / "docs/cadence-plan.json"
    require(pipeline.sha256_file(path) == PLAN_SHA, "重训间隔方案已改变。")
    return json.loads(path.read_bytes())


def cohort(data, source, plan):
    report = weekly_routes.refresh_report()
    previous = weekly_routes.weekly_report()
    require(evaluation.digest(report) == plan["previous_sha256"] and
            plan["history"] == previous["plan"]["history"] == report["plan"]["history"], "前期研究不符。")
    excluded = vk.verify_inputs(data, source, plan)
    pool = set(vk.read_weeks(source, plan["history"]).user_id)
    sizes = [len(excluded)]
    for study in (previous, report):
        ids = vk.allocate(pool, excluded, study["plan"]["sample"])
        require(evaluation.digest(sorted(ids)) == study["history"]["users_sha256"], "排除人群不符。")
        excluded.update(ids)
        sizes.append(len(ids))
    selected = vk.allocate(pool, excluded, plan["sample"])
    require(selected.isdisjoint(excluded), "抽样人群发生重叠。")
    frame = vk.read_weeks(source, plan["history"], selected)
    initial = vk.freeze_history(frame, plan)
    require(set(initial.seen) == selected, "初始样本不完整。")
    receipt = dict(pool=len(pool), exclusions=sizes, overlap=0, selected=len(selected),
                   users_sha256=evaluation.digest(sorted(selected)), rows=len(frame), warm=len(initial.users),
                   warm_sha256=evaluation.digest(initial.users), candidates=len(initial.catalog),
                   catalog_sha256=evaluation.digest(initial.catalog))
    return initial, receipt


def history(initial, source, end):
    extra = vk.read_weeks(source, [13, end], set(initial.seen))
    return pd.concat([initial.train, extra], ignore_index=True)


def checkpoint(plan, policy, end):
    if policy == "recent":
        return None
    return max([plan["history"][1]] + [w for w in plan["policies"][policy] if w <= end])


def prepare(frame, end, original):
    seen = prior.seen_before(frame, end)
    recent = frame.loc[frame.week >= end - 1]
    counts = recent.loc[vk.relevant(recent)].groupby("video_id").user_id.nunique().to_dict()
    current = set(frame.video_id)
    fresh = sorted(current - set(original), key=lambda v: (-counts.get(v, 0), v))
    require(set(original) <= current and len(fresh) >= 2, "历史目录不完整。")
    return seen, fresh, counts


def refit(frame, end, seed, plan):
    require(frame.week.max() == end, "拟合时间边界不符。")
    expanded = vk.freeze_history(frame, {**plan, "history":[0, end]})
    return prior.train_model(expanded, seed, plan)


def serve(initial, model, prepared, plan):
    seen, fresh, counts = prepared
    k = plan["top_k"]
    if model is None:
        popular = sorted(initial.catalog, key=lambda v: (-counts.get(v, 0), v))
    else:
        view = prior.serving_view(model, initial.catalog, seen)
    result = {}
    for u in initial.users:
        if model is None:
            items = []
            for v in popular:
                if v not in seen[u]:
                    items.append(v)
                    if len(items) == k:
                        break
        else:
            items = view.rank(u, k)
        result[u] = prior.insert_fresh(items, fresh, seen[u], plan["slots"], k)
    return result
