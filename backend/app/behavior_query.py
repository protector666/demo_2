"""One SQL scope for pages, exports, profiles and analytical reads."""
from functools import lru_cache
from typing import Literal

import pandas as pd
from fastapi import HTTPException
from sqlalchemy import LargeBinary, Text, cast, func, literal, or_, select, type_coerce

from . import analytics, event_schema, storage


SortField = Literal["time", "duration", "watch_time", "watch_ratio"]
Direction = Literal["asc", "desc"]


def validate(dataset, start, end, category, week):
    if not dataset:
        raise HTTPException(404, "数据集不存在。")
    if dataset["status"] != "ready":
        raise HTTPException(409, "该数据集尚未导入，请前往数据管理上传真实数据。")
    if start and end and start > end:
        raise HTTPException(422, "开始日期不能晚于结束日期。")
    if dataset["time_granularity"] == "week" and (start or end):
        raise HTTPException(422, "此数据源仅提供周次，请使用 week 筛选，不能按精确日期筛选。")
    if week is not None and dataset["time_granularity"] != "week":
        raise HTTPException(422, "周次筛选仅适用于 VK-LSVD。")
    if category and dataset["capabilities"].get("category") is False:
        raise HTTPException(422, "此数据源未提供内容分类。")


def statement(engine, dataset_id, start, end, category, week, exposure_policy, *,
              keyword="", user_id=None, user_search="", order=None, direction="desc", cohort=None):
    behaviors = storage.behaviors
    c = behaviors.c
    stmt = select(behaviors).where(behaviors.c.dataset_id == dataset_id)
    if dataset_id == storage.KUAIRAND_DATASET_ID:
        policy = behaviors.c.source_row_ids[(0, "context", "exposure_policy")].as_string()
        stmt = stmt.add_columns(policy.label("exposure_policy"))
        if exposure_policy is not None:
            stmt = stmt.where(policy == exposure_policy)
    if start:
        stmt = stmt.where(behaviors.c.period >= start)
    if end:
        stmt = stmt.where(behaviors.c.period <= end)
    if category:
        stmt = stmt.where(behaviors.c.category == category)
    if week is not None:
        stmt = stmt.where(behaviors.c.period == f"week_{week:02d}")
    # INSTR treats %, _ and backslashes literally. MySQL may use a
    # case-insensitive collation, so compare binary values for identifiers.
    def exact(column):
        return cast(column, LargeBinary) if engine.dialect.name == "mysql" else column

    if cohort is not None:
        base = statement(engine, **cohort.population_filters())
        user_key = exact(c.user_id)
        stmt = stmt.where(user_key.in_(cohort.members(base, user_key, c.watch_ratio)))
    if keyword:
        stmt = stmt.where(or_(*(func.instr(exact(col), keyword) > 0 for col in (c.user_id, c.video_id, c.title))))
    if user_search:
        stmt = stmt.where(func.instr(exact(c.user_id), user_search) > 0)
    if user_id is not None:
        stmt = stmt.where(c.user_id == user_id)
        if engine.dialect.name == "mysql":
            # Bind a text literal first. Comparing LargeBinary to a Python str
            # directly would make PyMySQL treat the identifier as a byte array.
            stmt = stmt.where(exact(c.user_id) == exact(literal(user_id)))
    if order:
        column = c[order]
        # Portable nulls-last ordering on both SQLite and MySQL.
        stmt = stmt.order_by(column.is_(None), column.asc() if direction == "asc" else column.desc(), c.id.desc())
    return stmt


def summary(engine, stmt, projection):
    """Skip titles and nested source metadata. Keep the original WHERE predicates."""
    c = storage.behaviors.c
    columns = [c.user_id, c.watch_time, c.watch_ratio, c.liked,
               type_coerce(c.known_fields, Text).label("known_fields")]
    actions = ["liked"]
    if projection in ("overview", "insights", "profile"):
        if projection != "overview":
            columns.extend([c.video_id, c.event_time, c.duration])
        actions = list(event_schema.ACTIONS)
        columns.extend([c.category, c.period, *(c[key] for key in actions if key != "liked")])
        if projection == "overview" and "exposure_policy" in stmt.selected_columns:
            columns.append(stmt.selected_columns.exposure_policy)
    elif projection == "changes":
        columns.extend([c.id, c.video_id, c.period, c.duration, c.category])
        if "exposure_policy" in stmt.selected_columns:
            columns.append(stmt.selected_columns.exposure_policy)
        stmt = stmt.order_by(None).order_by(c.id)
    elif projection == "users":
        columns.append(c.category)
    elif projection == "bias":
        columns.append(c.duration)
        # The seeded scatter sample selects positions. Bind them to stable event IDs.
        stmt = stmt.order_by(None).order_by(c.id)
    else:
        raise ValueError(f"Unknown projection: {projection}")
    with engine.connect() as conn:
        frame = pd.read_sql(stmt.with_only_columns(*columns), conn)

    # Flags repeat across most rows. Share read-only masks only within this request.
    @lru_cache(maxsize=256)
    def decode_flags(value):
        return event_schema.parse_json(value, {})

    frame["known_fields"] = frame.known_fields.map(decode_flags)
    return event_schema.fill_known_fields(frame, actions)


def page(engine, stmt, number, size):
    # Sort only the primary keys. Decode JSON for the visible page alone.
    table = storage.behaviors
    ids = stmt.with_only_columns(table.c.id)
    with engine.connect() as conn:
        total = conn.scalar(select(func.count()).select_from(ids.order_by(None).subquery()))
        keys = conn.scalars(ids.limit(size).offset((number - 1) * size)).all() if (number - 1) * size < total else []
        frame = pd.read_sql(stmt.where(table.c.id.in_(keys)), conn)
    return storage.normalize_behaviors(frame), total


def records(frame, dataset):
    base = analytics.behavior_records(frame)
    extras = event_schema.defaults(frame)[event_schema.EXTRA_FIELDS].replace({float("nan"): None}).to_dict("records")
    precise = dataset["capabilities"].get("precise_time")
    for row, extra in zip(base, extras):
        row.update(extra)
        if not precise:
            row["event_time"] = None
    return base
