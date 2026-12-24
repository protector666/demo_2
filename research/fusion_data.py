"""Locked VK cohort, two independent retrievers and exposure-limited ranking."""
from collections import Counter
from hashlib import sha256
import json
from math import floor

from research.cadence_data import ROOT, evaluation, pipeline, prior, require, vk, weekly_routes

PLAN_SHA = "d661b0edc2a3e5f88fe14cc24d13493370c0873966551b3e2cfe84ea33b15552"


def locked_plan():
    path = ROOT / "docs/fusion-plan.json"
    require(pipeline.sha256_file(path) == PLAN_SHA, "融合方案已改变。")
    return json.loads(path.read_bytes())


def cohort(data, source, plan, *, exclude_fusion=False, exclude_budget=False, exclude_retrieval=False, exclude_quota=False,
           exclude_rerank=False):
    exclude_quota = exclude_quota or exclude_rerank
    exclude_retrieval = exclude_retrieval or exclude_quota
    reports = [weekly_routes.weekly_report(), weekly_routes.refresh_report(), weekly_routes.cadence_report()]
    if exclude_fusion or exclude_budget or exclude_retrieval:
        reports.append(weekly_routes.fusion_report())
    if exclude_budget or exclude_retrieval:
        reports.append(weekly_routes.budget_report())
    if exclude_retrieval:
        reports.append(weekly_routes.retrieval_report())
    if exclude_quota:
        reports.append(weekly_routes.quota_report())
    if exclude_rerank:
        reports.append(weekly_routes.rerank_report())
    require(evaluation.digest(reports[-1]) == plan["previous_sha256"], "前期样本凭证不符。")
    pool = set(vk.read_weeks(source, plan["history"]).user_id)
    old = vk.verify_inputs(data, source, plan)
    sizes = [len(old)]
    for report in reports:
        ids = vk.allocate(pool, old, report["plan"]["sample"])
        receipt = report["sample"] if "sample" in report else report["history"]
        require(report["plan"]["history"] == plan["history"] and
                evaluation.digest(sorted(ids)) == receipt["users_sha256"], "排除样本不符。")
        sizes.append(len(ids))
        old.update(ids)
    selected = vk.allocate(pool, old, plan["sample"])
    initial = vk.freeze_history(vk.read_weeks(source, plan["history"], selected), plan)
    require(selected.isdisjoint(old) and set(initial.seen) == selected, "样本重叠或不完整。")
    return initial, dict(pool=len(pool), exclusions=sizes, overlap=0, selected=len(selected),
                         users_sha256=evaluation.digest(sorted(selected)), warm=len(initial.users),
                         warm_sha256=evaluation.digest(initial.users), rows=len(initial.train))


def author_map(source, catalog):
    items = vk.vk_ingestion._metadata(source, "items", {int(x) for x in catalog}, 65536)
    authors = {str(v):r["author_id"] for v,r in items.items()}
    require(set(catalog) == set(authors) and None not in authors.values(), "作者元数据不完整。")
    return authors


def prepare(frame, end):
    return prior.seen_before(frame, end), tuple(sorted(frame.video_id.unique()))


def heat_lists(frame, end, seen, catalog, users, depth):
    recent = frame.loc[frame.week.between(end-1, end)]
    counts = recent.loc[vk.relevant(recent)].groupby("video_id").user_id.nunique().to_dict()
    order = sorted(catalog, key=lambda v: (-counts.get(v, 0), v))
    output = {}
    for u in users:
        rows = []
        for v in order:
            if v not in seen[u]:
                rows.append(v)
                if len(rows) == depth:
                    break
        output[u] = rows
    return output


def fuse(heat, bpr, weight, offset, depth):
    scores = {v:weight/(offset+i) for i,v in enumerate(heat,1)}
    for i,v in enumerate(bpr,1):
        scores[v] = scores.get(v,0) + (1-weight)/(offset+i)
    return sorted(scores, key=lambda v:(-scores[v],v))[:depth]


def key(seed, u):
    return int.from_bytes(sha256(f"{seed}:{u}".encode()).digest(), "big")


def allocate(rows, authors, plan):
    limit = floor(len(rows)*plan["cap"])
    k = plan["top_k"]
    counts = Counter()
    result = {}
    for u in sorted(rows, key=lambda u:(key(21063,u),u)):
        pool = rows[u]
        require(len(pool) == plan["depth"] and len(set(pool)) == len(pool), "候选不足或重复。")
        used, chosen = set(), []
        start = key(21064,u) % len(pool)
        for items, stop in ((pool,k-1), (pool[start:]+pool[:start],k)):
            for v in items:
                if counts[v] < limit and authors[v] not in used:
                    chosen.append(v)
                    used.add(authors[v])
                    counts[v] += 1
                    if len(chosen) == stop:
                        break
            require(len(chosen) == stop, "无法在约束下填满榜单。")
        result[u] = chosen
    return result
