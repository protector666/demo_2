"""Version-bound definitions. Membership is recomputed in the selected evidence domain."""
from datetime import date
from typing import Literal

from fastapi import HTTPException
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import case, func


class Cohort(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    v: Literal[1]
    name: str = Field(min_length=1, max_length=40)
    dataset_id: Literal["shortvideo", "vk_lsvd", "kuairand_pure"]
    version: str = Field(min_length=1, max_length=80)
    start: date | None = None
    end: date | None = None
    week: int | None = Field(None, ge=0, le=26)
    category: str | None = Field(None, min_length=1, max_length=150)
    exposure_policy: Literal["standard", "random"] | None = None
    completion_threshold: float = Field(ge=.5, le=1)
    segment: Literal["all", "deep", "explore", "light"]
    min_views: int = Field(ge=1, le=200000)
    max_views: int | None = Field(None, ge=1, le=200000)

    @model_validator(mode="after")
    def validate_scope(self):
        if (self.max_views is not None and self.min_views > self.max_views
                or self.start and self.end and self.start > self.end):
            raise ValueError("Invalid cohort range")
        if (self.dataset_id == "vk_lsvd" and (self.start or self.end)
                or self.dataset_id != "vk_lsvd" and self.week is not None
                or self.dataset_id != "kuairand_pure" and self.exposure_policy):
            raise ValueError("Incompatible cohort filters")
        return self

    def population_filters(self):
        return self.model_dump(mode="json", include={"dataset_id", "start", "end", "week", "category", "exposure_policy"})

    def members(self, statement, user_key, ratio):
        """Group before applying the outer search, comparison window or pagination."""
        count = func.count()
        selected = statement.with_only_columns(user_key).correlate(None).group_by(user_key)
        selected = selected.having(count >= self.min_views)
        if self.max_views is not None:
            selected = selected.having(count <= self.max_views)
        if self.segment != "all":
            # Same precedence as analytics.user_rows. Unknown ratios do not enter the denominator.
            known = func.count(ratio)
            complete = func.sum(case((ratio >= self.completion_threshold, 1), else_=0))
            deep = (known > 0) & (complete * 5 >= known * 3)
            if self.segment == "deep":
                selected = selected.having(deep)
            else:
                selected = selected.having(~deep, count >= 50 if self.segment == "explore" else count < 50)
        return selected

    def training_members(self, train):
        """Only the verified ShortVideo training split may supply rows here."""
        if self.dataset_id != "shortvideo":
            raise ValueError("当前冻结评估仅支持清华训练快照。")
        rows = train
        if self.start:
            rows = rows[rows.period >= self.start.isoformat()]
        if self.end:
            rows = rows[rows.period <= self.end.isoformat()]
        if self.category:
            rows = rows[rows.category == self.category]
        ratio = pd.to_numeric(rows.watch_ratio, errors="coerce")
        views = rows.groupby("user_id").size()
        mask = views.ge(self.min_views)
        if self.max_views is not None:
            mask &= views.le(self.max_views)
        if self.segment != "all":
            valid = ratio.notna().groupby(rows.user_id).sum()
            hits = ratio.ge(self.completion_threshold).groupby(rows.user_id).sum()
            deep = valid.gt(0) & (hits * 5 >= valid * 3)
            if self.segment == "deep":
                mask &= deep
            else:
                mask &= ~deep & (views.ge(50) if self.segment == "explore" else views.lt(50))
        return set(views.index[mask])


def resolve(raw, dataset):
    try:
        rule = Cohort.model_validate_json(raw)
    except ValidationError as exc:
        raise HTTPException(422, "群体定义不完整或条件不适用于该来源，请重新选择。") from exc
    if rule.dataset_id != dataset["id"]:
        raise HTTPException(422, "用户群体不能跨数据源使用。")
    if rule.version != dataset["version"]:
        raise HTTPException(409, "群体所属数据版本已变化，请恢复原版本或退出群体。")
    if rule.category and not dataset["capabilities"].get("category"):
        raise HTTPException(422, "当前数据版本没有内容分类。")
    return rule
