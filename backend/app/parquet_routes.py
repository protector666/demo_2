from typing import Annotated, Literal

from fastapi import Depends, HTTPException, Query, Request

from . import parquet_layer


def register_routes(application, filters_dependency):
    Filters = Annotated[dict, Depends(filters_dependency)]

    def supported(dataset_id):
        if dataset_id != "shortvideo":
            raise HTTPException(422, "此独立全量分析层仅适用于 ShortVideo；VK 继续使用官方周次数据。")

    @application.get("/api/analysis/parquet/status")
    def status(dataset_id: Literal["shortvideo", "vk_lsvd"] = "shortvideo"):
        supported(dataset_id)
        return parquet_layer.status()

    @application.get("/api/analysis/parquet/query")
    def query(request: Request, filters: Filters,
              version: str | None = Query(None, pattern=r"^pq1-[0-9a-f]{24}$")):
        supported(filters["dataset_id"])
        if "cohort" in filters:
            raise HTTPException(422, "全量分析层不能复用工作台样本群体。")
        if filters["week"] is not None or (filters["start"] and filters["end"] and filters["start"] > filters["end"]):
            raise HTTPException(422, "全量分析使用东八区曝光日期；请检查日期范围，不支持周次筛选。")
        try:
            return parquet_layer.query(version, start=str(filters["start"]) if filters["start"] else None,
                end=str(filters["end"]) if filters["end"] else None, category=filters["category"], threshold=filters["completion_threshold"])
        except (OSError, ValueError, KeyError) as error:
            raise HTTPException(409, "全量分析层不可用，请核对已发布清单、文件与查询预算。") from error
