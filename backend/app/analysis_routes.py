"""Analysis endpoints for all three datasets."""
from collections import Counter
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request

from . import analytics, behavior_insights, behavior_query, profile_insights, storage
from .analysis_scope import DatasetId, Filters, filtered
from .analysis_service import action_counts, capability_values, overview_payload


router = APIRouter()


@router.get("/api/actions")
def action_summary(request: Request, filters: Filters):
    _, frame = filtered(request, filters)
    return action_counts(frame, filters, include_source_actions=True)


@router.get("/api/overview")
def overview(request: Request, filters: Filters, include_actions: bool = False):
    dataset, frame = filtered(request, filters, projection="overview")
    payload = overview_payload(request, dataset, frame, filters)
    if include_actions:
        payload["actions"] = action_counts(frame, filters)["actions"]
    return payload


@router.get("/api/behavior-insights")
def insights(request: Request, filters: Filters, comparison: Literal["halves", "previous"] = "halves"):
    # Keep the source, category and exposure scope when looking back before the window.
    scope = {**filters, "start": None, "end": None, "week": None}
    dataset, frame = filtered(request, scope, projection="insights")
    behavior_query.validate(dataset, filters["start"], filters["end"], filters["category"], filters["week"])
    return behavior_insights.describe(dataset, frame, filters, comparison)


@router.get("/api/behaviors")
def behavior_list(request: Request, filters: Filters, page: int = Query(1, ge=1),
                  page_size: int = Query(20, ge=1, le=100), q: str = Query("", max_length=150),
                  sort: behavior_query.SortField = "time", direction: behavior_query.Direction = "desc"):
    dataset, (frame, total) = filtered(request, filters, keyword=q, ordered=True, page=(page, page_size),
                                       sort=sort, direction=direction)
    return {"items": behavior_query.records(frame, dataset), "total": total, "page": page, "page_size": page_size}


@router.get("/api/users")
def users(request: Request, filters: Filters, page: int = Query(1, ge=1),
          page_size: int = Query(20, ge=1, le=100), q: str = Query("", max_length=150)):
    dataset, frame = filtered(request, filters, user_search=q, projection="users")
    rows = analytics.user_rows(frame, filters["completion_threshold"])
    segments = Counter(row["segment"] for row in rows)
    return capability_values({"items": rows[(page - 1) * page_size:page * page_size], "total": len(rows), "matched_rows": len(frame),
        "page": page, "page_size": page_size, "segments": [{"name": k, "value": v} for k, v in segments.items()]}, dataset)


@router.get("/api/profile-insights")
def profile_statistics(request: Request, filters: Filters, user_id: str = Query(..., min_length=1, max_length=150)):
    dataset, frame = filtered(request, filters, projection="profile")
    result = profile_insights.describe(dataset, frame, user_id, filters["completion_threshold"])
    if result is None:
        raise HTTPException(404, "当前筛选中没有该匿名用户。")
    return result


@router.get("/api/user-profile")
def profile(request: Request, filters: Filters, user_id: str = Query(..., min_length=1, max_length=150)):
    # Dot segments and slashes in an opaque ID cannot be round-tripped in a URL path.
    return user_detail(request, user_id, filters)


@router.get("/api/users/{user_id}")
def user_detail(request: Request, user_id: str, filters: Filters):
    dataset, group = filtered(request, filters, user_id=user_id)
    if group.empty:
        raise HTTPException(404, "当前筛选中没有该匿名用户。")
    row = analytics.user_rows(group, filters["completion_threshold"])[0]
    # VK periods are canonical week_00–week_26 values. The row ID only breaks ties.
    history_axis = "period" if not dataset["capabilities"].get("precise_time") else "event_time"
    row.update(history=behavior_query.records(group.sort_values([history_axis, "id"], ascending=False).head(50), dataset))
    if dataset["capabilities"].get("category") is False:
        row.update(categories=[], top_category=None)
    else:
        row["categories"] = [{"name": key, "value": int(count)} for key, count in group.category.value_counts().items()]
    if filters["dataset_id"] == "vk_lsvd":
        row["duration_bands"] = analytics.viewing_duration_distribution(group)
    return capability_values(row, dataset)


@router.get("/api/bias")
def bias(request: Request, filters: Filters):
    dataset, frame = filtered(request, filters, projection="bias")
    return capability_values(analytics.bias(frame, filters["completion_threshold"]), dataset)


@router.get("/api/metrics")
def metrics(request: Request, dataset_id: DatasetId = "shortvideo", completion_threshold: float = Query(0.9, ge=0.5, le=1)):
    dataset = storage.get_dataset(request.app.state.engine, dataset_id)
    return analytics.metric_definitions(dataset["capabilities"], completion_threshold)
