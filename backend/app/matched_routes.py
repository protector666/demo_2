"""HTTP boundary for per-user positive-pair matched studies."""
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select

from . import matched_study, storage

router = APIRouter()
DatasetId = Literal['shortvideo', 'vk_lsvd']


class MatchedInput(BaseModel):
    dataset_id: DatasetId = 'shortvideo'
    top_k: Literal[10] = 10


@router.get('/api/matched-studies')
def studies(request: Request, dataset_id: DatasetId = 'shortvideo'):
    with request.app.state.engine.connect() as conn:
        summaries = conn.execute(select(storage.studies.c.summary).where(storage.studies.c.dataset_id == dataset_id)
            .order_by(storage.studies.c.created_at.desc())).scalars()
        return [row for row in summaries if row.get('schema') == matched_study.SCHEMA]


@router.get('/api/matched-studies/{study_id}')
def details(request: Request, study_id: str):
    try:
        return JSONResponse(matched_study.load(request.app.state.engine, study_id))
    except (ValueError, OSError) as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get('/api/matched-studies/{study_id}/bundle')
def bundle(request: Request, study_id: str):
    try:
        stream = matched_study.bundle_stream(request.app.state.engine, study_id)
    except (ValueError, OSError) as exc:
        raise HTTPException(409, str(exc)) from exc

    def chunks():
        try:
            while block := stream.read(1024 * 1024):
                yield block
        finally:
            stream.close()
    return StreamingResponse(chunks(), media_type='application/zip',
        headers={'Content-Disposition': f'attachment; filename="matched-study-{study_id}.zip"'})


@router.post('/api/matched-study-jobs', status_code=202)
def submit(request: Request, body: MatchedInput):
    try:
        with request.app.state.lock:
            dataset = storage.get_dataset(request.app.state.engine, body.dataset_id)
            if not dataset or dataset['status'] != 'ready':
                raise HTTPException(409, '数据集尚未导入。')
            if not dataset['capabilities'].get('precise_time'):
                raise HTTPException(422, '固定时间研究需要精确曝光时间。')
            return request.app.state.experiment_jobs.submit(dataset, 'matched_study', body.top_k, 42, kind='matched_study')
    except (ValueError, OSError) as exc:
        raise HTTPException(422, str(exc)) from exc


def require_job(request, job_id):
    try:
        job = request.app.state.experiment_jobs.get(job_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    if job['config'].get('kind') != 'matched_study':
        raise HTTPException(404, '匹配研究任务不存在。')
    return job


@router.get('/api/matched-study-jobs/{job_id}')
def status(request: Request, job_id: str):
    return require_job(request, job_id)


@router.post('/api/matched-study-jobs/{job_id}/cancel')
def cancel(request: Request, job_id: str):
    require_job(request, job_id)
    return request.app.state.experiment_jobs.cancel(job_id)
