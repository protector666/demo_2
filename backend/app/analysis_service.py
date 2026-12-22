"""Metric definitions that depend on source capabilities and exposure policy."""
from sqlalchemy import select

from . import analytics, storage


def capability_values(payload, dataset):
    if dataset["capabilities"].get("like"):
        return payload
    if isinstance(payload, list):
        return [capability_values(item, dataset) for item in payload]
    if isinstance(payload, dict):
        return {key: None if key == "like_rate" else capability_values(value, dataset) for key, value in payload.items()}
    return payload


def action_counts(frame, filters, *, include_source_actions=False):
    actions = []
    labels = {"liked": "点赞", "commented": "评论", "shared": "转发", "followed": "关注", "collected": "收藏", "disliked": "负反馈"}
    for key, label in labels.items():
        known = analytics.known_mask(frame, key)
        positive = int(frame.loc[known, key].fillna(False).sum())
        actions.append({"key": key, "label": label, "positive": positive, "known": int(known.sum()),
            "unknown": len(frame) - int(known.sum()), "rate": positive / int(known.sum()) if known.any() else None})
    if include_source_actions and filters["dataset_id"] == "vk_lsvd":
        records = analytics.behavior_records(frame)
        for key, label in [("opened_comments", "打开评论区"), ("clicked_author", "点击作者主页")]:
            values = [row.get(key) for row in records]
            known = sum(value is not None for value in values)
            positive = sum(value is True for value in values)
            actions.append({"key": key, "label": label, "positive": positive, "known": known,
                "unknown": len(frame) - known, "rate": positive / known if known else None})
    return {"actions": actions, "total_rows": len(frame)}

def overview_payload(request, dataset, frame, filters):
    with request.app.state.engine.connect() as conn:
        categories = sorted(conn.execute(select(storage.behaviors.c.category).where(storage.behaviors.c.dataset_id == dataset["id"]).distinct()).scalars()) if dataset["capabilities"].get("category", True) else []
    payload = analytics.overview(frame, dataset, filters["completion_threshold"],
        str(filters["start"]) if filters["start"] else None, str(filters["end"]) if filters["end"] else None, categories)
    if not dataset["capabilities"].get("precise_time"):
        payload["kpis"][0].update(label="已导入观测行数", description=(
            "逐行保留官方观测记录及来源索引，不按用户、视频和周次去重；不代表平台完整曝光。"
            if dataset["capabilities"].get("official_splits") else "缺少精确时间，逐行保留所导入记录；不代表完整曝光。"))
        payload["funnel"][0]["name"] = "已导入事件行数"
    payload["filters"]["week"] = filters["week"]
    if dataset["id"] == storage.KUAIRAND_DATASET_ID:
        policy = filters["exposure_policy"]
        payload["filters"]["exposure_policy"] = policy
        if policy is None:
            threshold = filters["completion_threshold"]
            payload["exposure_comparison"] = analytics.exposure_comparison(frame, threshold)
            payload["exposure_aligned"] = analytics.shared_exposures(frame, threshold)
            payload["exposure_daily"], payload["exposure_shared_window"] = analytics.daily_exposure_comparison(frame, threshold)
        else:
            label = "常规推荐" if policy == "standard" else "随机曝光"
            payload["kpis"][0]["description"] = f"当前筛选命中的 Pure 候选视频池{label}观测。"
    if not dataset["capabilities"].get("like"):
        payload["funnel"] = [row for row in payload["funnel"] if row["name"] != "点赞"]
        for kpi in payload["kpis"]:
            if kpi["key"] == "like_rate":
                kpi.update(value=None, numerator=None, denominator=None, description="该数据源未提供点赞字段。")
    return capability_values(payload, dataset)
