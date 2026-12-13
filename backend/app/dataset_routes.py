"""Dataset discovery, imports and version management."""
from pathlib import Path
from typing import Literal

import pandas as pd
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from . import ingestion, pipeline, storage, vk_ingestion
from .analysis_scope import DatasetId, UploadDatasetId
from .import_contracts import read_upload, validate_annotations


router = APIRouter()


class LocalImport(BaseModel):
    dataset_id: Literal["shortvideo"] = "shortvideo"
    limit: int = Field(default=100000, ge=100, le=1000000)


class RecoveredImport(BaseModel):
    dataset_id: Literal["shortvideo"] = "shortvideo"
    cohort_users: int = Field(1000, ge=1, le=10000)
    seed: int = Field(42, ge=0, le=2147483647)
    max_events: int = Field(200000, ge=100, le=200000)
    chunk_size: int = Field(10000, ge=100, le=50000)


class VKImport(BaseModel):
    cohort_users: int = Field(1000, ge=1, le=10000)
    seed: int = Field(42, ge=0, le=2147483647)
    max_events: int = Field(200000, ge=100, le=200000)


@router.get("/api/datasets")
def dataset_list(request: Request, include_categories: bool = False):
    with request.app.state.engine.connect() as conn:
        datasets = [dict(row) for row in conn.execute(select(storage.datasets)).mappings()]
        if not include_categories:
            return datasets
        c = storage.behaviors.c
        for dataset in datasets:
            if dataset["capabilities"].get("category"):
                dataset["categories"] = sorted(conn.scalars(select(c.category).distinct().where(
                    c.dataset_id == dataset["id"], c.category.is_not(None))))
        return datasets


@router.get("/api/source/recovery")
def source_recovery():
    try:
        return pipeline.recovery_status()
    except (OSError, ValueError) as exc:
        raise HTTPException(409, "恢复清单无法读取或尚未完成。") from exc


@router.get("/api/source/vk")
def vk_source():
    return vk_ingestion.source_status()


@router.get("/api/source/gemini")
def gemini_source_catalog(request: Request):
    from . import gemini_source
    try:
        with request.app.state.lock:
            dataset = storage.get_dataset(request.app.state.engine, "shortvideo")
        return gemini_source.status(dataset)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise HTTPException(409, "Gemini 文件目录无法读取，请检查离线审计报告。") from exc


@router.get("/api/source/gemini/download")
def gemini_source_download(request: Request):
    return JSONResponse(gemini_source_catalog(request), headers={
        "Content-Disposition": 'attachment; filename="Gemini_job_source_catalog.json"',
        "X-Content-Type-Options": "nosniff"})


@router.post("/api/import/vk")
def import_vk(request: Request, body: VKImport):
    try:
        with request.app.state.lock:
            return vk_ingestion.import_vk(request.app.state.engine, **body.model_dump())
    except (ValueError, OSError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/api/datasets/{dataset_id}/versions")
def version_list(request: Request, dataset_id: DatasetId):
    with request.app.state.lock:
        pipeline.preserve_current(request.app.state.engine, dataset_id)
        return pipeline.list_versions(request.app.state.engine, dataset_id)


@router.post("/api/datasets/{dataset_id}/versions/{version}/restore")
def version_restore(request: Request, dataset_id: DatasetId, version: str):
    try:
        with request.app.state.lock:
            return pipeline.restore_version(request.app.state.engine, dataset_id, version)
    except (ValueError, OSError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/api/import/local")
def import_local(request: Request, body: LocalImport):
    try:
        with request.app.state.lock:
            return ingestion.import_local(request.app.state.engine, body.limit)
    except (ValueError, pd.errors.ParserError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/api/import/recovered")
def import_recovered(request: Request, body: RecoveredImport):
    try:
        with request.app.state.lock:
            return pipeline.import_recovered(request.app.state.engine, **body.model_dump(exclude={"dataset_id"}))
    except (ValueError, OSError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/api/import/upload")
async def upload(request: Request, file: UploadFile = File(...), dataset_id: UploadDatasetId = Form("shortvideo"),
                 limit: int = Form(100000, ge=100, le=1000000)):
    if not file.filename or not file.filename.lower().endswith((".csv", ".parquet")):
        raise HTTPException(422, "请上传 UTF-8 CSV 或 Parquet 文件。")
    # Stream to a bounded spooled file; no user filename is used as a path.
    import tempfile
    total = 0
    with tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024) as stream:
        while chunk := await file.read(1024 * 1024):
            total += len(chunk)
            if total > 100 * 1024 * 1024:
                raise HTTPException(413, "上传上限为 100 MiB；大文件请使用本地导入或 CLI。")
            stream.write(chunk)
        stream.seek(0)
        try:
            if file.filename.lower().endswith(".parquet"):
                try:
                    import pyarrow.parquet as pq
                except ImportError as exc:
                    raise HTTPException(422, "Parquet 支持需要额外安装 pyarrow；也可先转换为 CSV。") from exc
                batch = pq.ParquetFile(stream).iter_batches(batch_size=limit)
                first = next(batch, None)
                frame = first.to_pandas() if first is not None else pd.DataFrame()
            else:
                frame = read_upload(stream, limit)
            validate_annotations(frame)
            with request.app.state.lock:
                return ingestion.import_frame(request.app.state.engine, frame, dataset_id,
                    f"上传 {Path(file.filename).name} 前 {limit:,} 行（真实数据样本）")
        except (ValueError, UnicodeError, pd.errors.ParserError) as exc:
            raise HTTPException(422, f"导入失败：{exc}") from exc
