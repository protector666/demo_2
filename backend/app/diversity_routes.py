"""Local HTTP boundary for reproducible diversity reranking studies."""
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select

from . import diversity_study, storage

router = APIRouter()
DatasetId = Literal['shortvideo', 'vk_lsvd']


class DiversityInput(BaseModel):
    dataset_id: DatasetId = 'shortvideo'
    top_k: Literal[10] = 10


@router.get('/api/diversity-studies')
def studies(request: Request, dataset_id: DatasetId = 'shortvideo'):
    with request.app.state.engine.connect() as conn:
        rows = conn.execute(select(storage.studies.c.summary).where(storage.studies.c.dataset_id == dataset_id)
            .order_by(storage.studies.c.created_at.desc())).scalars()
        return [row for row in rows if row.get('schema') == diversity_study.SCHEMA]


@router.get('/api/diversity-studies/{study_id}')
def detail(request: Request, study_id: str):
    try:
        return JSONResponse(diversity_study.load(request.app.state.engine, study_id))
    except (ValueError, OSError) as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get('/api/diversity-studies/{study_id}/bundle')
def bundle(request: Request, study_id: str):
    try:
        stream = diversity_study.bundle_stream(request.app.state.engine, study_id)
    except (ValueError, OSError) as exc:
        raise HTTPException(409, str(exc)) from exc

    def chunks():
        try:
            while block := stream.read(1024*1024):
                yield block
        finally:
            stream.close()
    return StreamingResponse(chunks(), media_type='application/zip',
        headers={'Content-Disposition': f'attachment; filename="diversity-study-{study_id}.zip"'})


@router.post('/api/diversity-study-jobs', status_code=202)
def submit(request: Request, body: DiversityInput):
    try:
        with request.app.state.lock:
            dataset = storage.get_dataset(request.app.state.engine, body.dataset_id)
            if not dataset or dataset['status'] != 'ready':
                raise HTTPException(409, '数据集尚未导入。')
            if not dataset['capabilities'].get('precise_time'):
                raise HTTPException(422, '此研究需要精确时间下的固定评价协议。')
            return request.app.state.experiment_jobs.submit(dataset, 'diversity_study', body.top_k, 42, kind='diversity_study')
    except (ValueError, OSError) as exc:
        raise HTTPException(422, str(exc)) from exc


def require_job(request, job_id):
    try:
        job = request.app.state.experiment_jobs.get(job_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    if job['config'].get('kind') != 'diversity_study':
        raise HTTPException(404, '多样性重排任务不存在。')
    return job


@router.get('/api/diversity-study-jobs/{job_id}')
def status(request: Request, job_id: str):
    return require_job(request, job_id)


@router.post('/api/diversity-study-jobs/{job_id}/cancel')
def cancel(request: Request, job_id: str):
    require_job(request, job_id)
    return request.app.state.experiment_jobs.cancel(job_id)
