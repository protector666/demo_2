"""Local report and background-task endpoints for frozen subgroup diagnostics."""
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select

from . import ablation_study, robustness_study, storage

router = APIRouter()
DatasetId = Literal['shortvideo','vk_lsvd']


class RobustnessInput(BaseModel):
    dataset_id: DatasetId = 'shortvideo'
    top_k: Literal[10] = 10


@router.get('/api/robustness-studies')
def studies(request: Request, dataset_id: DatasetId='shortvideo'):
    with request.app.state.engine.connect() as conn:
        rows = conn.execute(select(storage.studies.c.summary).where(storage.studies.c.dataset_id==dataset_id)
            .order_by(storage.studies.c.created_at.desc())).scalars()
        return [row for row in rows if row.get('schema')==robustness_study.SCHEMA]


@router.get('/api/robustness-studies/{study_id}')
def detail(request: Request, study_id: str):
    try:
        return JSONResponse(robustness_study.load(request.app.state.engine,study_id))
    except (ValueError,OSError) as exc:
        raise HTTPException(409,str(exc)) from exc


@router.get('/api/robustness-studies/{study_id}/report')
def report(request: Request, study_id: str):
    try:
        robustness_study.load(request.app.state.engine,study_id)
        payload = (ablation_study.directory(study_id)/'report.html').read_bytes()
        return HTMLResponse(payload,headers={'Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'",
            'X-Content-Type-Options':'nosniff'})
    except (ValueError,OSError) as exc:
        raise HTTPException(409,str(exc)) from exc


@router.get('/api/robustness-studies/{study_id}/bundle')
def bundle(request: Request, study_id: str):
    try:
        stream = robustness_study.bundle_stream(request.app.state.engine,study_id)
    except (ValueError,OSError) as exc:
        raise HTTPException(409,str(exc)) from exc
    def chunks():
        try:
            while block:=stream.read(1024*1024):
                yield block
        finally:
            stream.close()
    return StreamingResponse(chunks(),media_type='application/zip',
        headers={'Content-Disposition':f'attachment; filename="robustness-study-{study_id}.zip"'})


@router.post('/api/robustness-study-jobs',status_code=202)
def submit(request: Request, body: RobustnessInput):
    try:
        with request.app.state.lock:
            dataset = storage.get_dataset(request.app.state.engine,body.dataset_id)
            if not dataset or dataset['status']!='ready':
                raise HTTPException(409,'数据集尚未导入。')
            if not dataset['capabilities'].get('precise_time'):
                raise HTTPException(422,'此分析需要精确时间下的固定评价协议。')
            return request.app.state.experiment_jobs.submit(dataset,'robustness_study',body.top_k,42,kind='robustness_study')
    except (ValueError,OSError) as exc:
        raise HTTPException(422,str(exc)) from exc


def require_job(request,job_id):
    try:
        job = request.app.state.experiment_jobs.get(job_id)
    except ValueError as exc:
        raise HTTPException(404,str(exc)) from exc
    if job['config'].get('kind')!='robustness_study':
        raise HTTPException(404,'分组分析任务不存在。')
    return job


@router.get('/api/robustness-study-jobs/{job_id}')
def status(request: Request,job_id: str):
    return require_job(request,job_id)


@router.post('/api/robustness-study-jobs/{job_id}/cancel')
def cancel(request: Request,job_id: str):
    require_job(request,job_id)
    return request.app.state.experiment_jobs.cancel(job_id)
