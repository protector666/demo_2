"""Typed VK endpoints keep official-week benchmarks out of legacy studies."""
from typing import Literal

import pandas as pd
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select

from . import pipeline, recommendation, storage, vk_benchmark, vk_evaluation

router = APIRouter()


class Input(BaseModel):
    dataset_id: Literal['vk_lsvd'] = 'vk_lsvd'
    top_k: Literal[10] = 10


def current(request):
    dataset = storage.get_dataset(request.app.state.engine, 'vk_lsvd')
    if not dataset or dataset['status'] != 'ready':
        raise HTTPException(409, 'VK官方数据尚未导入。')
    if not dataset['capabilities'].get('official_splits'):
        raise HTTPException(422, '此VK版本没有经核验的官方split，不能使用官方划分评估。')
    return dataset


@router.get('/api/vk-evaluation-protocol')
def protocol(request: Request):
    try:
        with request.app.state.lock:
            dataset = recommendation.snapshot_dataset(request.app.state.engine, current(request))
            path = pipeline.snapshot_directory('vk_lsvd', dataset['version']) / 'data.csv'
            if pipeline.sha256_file(path) != dataset['snapshot_sha256']:
                raise ValueError('VK固定快照指纹不符。')
            plan = vk_evaluation.prepare(pipeline.deserialize(pd.read_csv(path, dtype=str, keep_default_na=False)), dataset)
        return {'protocol': plan.protocol, 'recipe': vk_benchmark.recipe(),
            'runnable': bool(plan.users['valid'] and plan.users['test'])}
    except (ValueError, OSError) as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get('/api/vk-benchmarks')
def studies(request: Request):
    with request.app.state.engine.connect() as conn:
        rows = conn.execute(select(storage.studies.c.summary, storage.studies.c.manifest_sha256).where(storage.studies.c.dataset_id == 'vk_lsvd')
            .order_by(storage.studies.c.created_at.desc())).mappings()
        return [{**row['summary'], 'manifest_sha256': row['manifest_sha256']} for row in rows
            if row['summary'].get('schema') == vk_benchmark.SCHEMA]


def detail(request, study_id):
    try:
        return vk_benchmark.load(request.app.state.engine, study_id)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        raise HTTPException(409, 'VK研究证据无法完整核验：' + str(exc)) from exc


@router.get('/api/vk-benchmarks/{study_id}')
def details(request: Request, study_id: str):
    return detail(request, study_id)


@router.get('/api/vk-benchmarks/{study_id}/report')
def report(request: Request, study_id: str):
    manifest = detail(request, study_id)
    return HTMLResponse(vk_benchmark.html_report(manifest), headers={
        'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'",
        'X-Content-Type-Options': 'nosniff'})


@router.get('/api/vk-benchmarks/{study_id}/bundle')
def bundle(request: Request, study_id: str):
    try:
        stream = vk_benchmark.bundle(request.app.state.engine, study_id)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        raise HTTPException(409, 'VK研究证据包无法完整核验。') from exc
    def chunks():
        try:
            while block := stream.read(1024*1024):
                yield block
        finally:
            stream.close()
    return StreamingResponse(chunks(), media_type='application/zip',
        headers={'Content-Disposition': f'attachment; filename="vk-benchmark-{study_id}.zip"'})


@router.post('/api/vk-benchmark-jobs', status_code=202)
def submit(request: Request, body: Input):
    try:
        with request.app.state.lock:
            dataset = current(request)
            with request.app.state.engine.connect() as conn:
                existing = conn.execute(select(storage.experiment_jobs.c.id).where(
                    storage.experiment_jobs.c.dataset_id == 'vk_lsvd', storage.experiment_jobs.c.dataset_version == dataset['version'],
                    storage.experiment_jobs.c.algorithm == 'vk_benchmark', storage.experiment_jobs.c.status.in_(['queued', 'running']))).scalar()
            if existing:
                return request.app.state.experiment_jobs.get(existing)
            return request.app.state.experiment_jobs.submit(dataset, 'vk_benchmark', 10, 42, kind='vk_benchmark')
    except (ValueError, OSError) as exc:
        raise HTTPException(422, str(exc)) from exc


def require_job(request, job_id):
    try:
        job = request.app.state.experiment_jobs.get(job_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    if job['config'].get('kind') != 'vk_benchmark':
        raise HTTPException(404, 'VK基线任务不存在。')
    return job


@router.get('/api/vk-benchmark-jobs/{job_id}')
def status(request: Request, job_id: str):
    return require_job(request, job_id)


@router.post('/api/vk-benchmark-jobs/{job_id}/cancel')
def cancel(request: Request, job_id: str):
    require_job(request, job_id)
    return request.app.state.experiment_jobs.cancel(job_id)
