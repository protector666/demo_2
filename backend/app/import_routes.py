"""Short-lived import drafts. Only an explicit publish can replace active rows."""
import logging
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, File, Form, HTTPException, Request, Response, UploadFile
from starlette.concurrency import run_in_threadpool

from . import import_review, pipeline, storage
from .analysis_scope import UploadDatasetId
from .upload_files import upload_stream
from .task_metrics import TaskMeter

router = APIRouter(prefix="/api/import")
logger = logging.getLogger(__name__)


class Cancelled(Exception):
    pass


class Drafts:
    """One pending draft per source. Idle data expires even when the tab closes."""
    def __init__(self):
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="import-review")
        self.lock = threading.RLock()
        self.items = {}

    def close(self):
        with self.lock:
            for item in self.items.values():
                item["timer"].cancel()
                item["job"].cancel()
            self.items.clear()
        self.pool.shutdown(wait=True)

    def discard(self, token):
        with self.lock:
            item = self.items.get(token)
            if item is not None and item["info"]["stage"] != "publishing":
                item["timer"].cancel()
                item["job"].cancel()
                del self.items[token]

    def get(self, token):
        if token not in self.items:
            raise HTTPException(404, "预览已取消或过期，请重新选择文件。")
        return self.items[token]

    def submit(self, dataset, stream, filename, limit, mapping, policy):
        token = uuid.uuid4().hex
        with self.lock:
            for key, item in list(self.items.items()):
                if item["info"]["dataset_id"] == dataset["id"]:
                    if item["info"]["stage"] not in ("failed", "ready"):
                        raise HTTPException(409, "该来源正在处理导入，请稍后重试。")
                    self.discard(key)
            info = dict(id=token, stage="reading", dataset_id=dataset["id"], base_version=dataset["version"],
                        filename=filename, processed=0, total=0)
            timer = threading.Timer(1800, self.discard, args=(token,))
            timer.daemon = True
            # The worker acquires this lock at its first checkpoint. Queued
            # cancellations must close the upload even when run() never starts.
            job = self.pool.submit(self.run, token, stream, filename, dataset["id"], limit, mapping, policy)
            job.add_done_callback(lambda future: stream.close() if future.cancelled() else None)
            self.items[token] = dict(info=info, timer=timer, meter=TaskMeter(), job=job)
            timer.start()
            return {**info, **self.items[token]["meter"].sample()}

    def run(self, token, stream, *args):
        def checkpoint(stage, processed=0, total=0):
            with self.lock:
                if token not in self.items:
                    raise Cancelled()
                self.items[token]["info"].update(stage=stage, processed=processed, total=total)
        try:
            with stream:
                checkpoint("reading")
                summary, csv, prepared = import_review.preview(stream, *args, checkpoint)
            with self.lock:
                if token in self.items:
                    item = self.items[token]
                    item.update(csv=csv, prepared=prepared)
                    item["info"].update(stage="ready", summary=summary)
                    item["meter"].finish()
        except Cancelled:
            return
        except Exception as exc:
            message = str(exc) if isinstance(exc, (ValueError, UnicodeError)) else "文件处理失败，请核对内容与格式。"
            with self.lock:
                if token in self.items:
                    self.items[token]["info"].update(stage="failed", error=message)
                    self.items[token]["meter"].finish()


@router.post("/inspect")
async def inspect_upload(file: UploadFile = File(...)):
    stream = await upload_stream(file)
    try:
        return await run_in_threadpool(import_review.inspect, stream, file.filename)
    except (ValueError, UnicodeError, OSError) as exc:
        raise HTTPException(422, f"无法预览文件：{exc}") from exc


@router.post("/drafts", status_code=202)
async def create_draft(request: Request, file: UploadFile = File(...), dataset_id: UploadDatasetId = Form(...),
                       limit: int = Form(100000, ge=1, le=200000), mapping: str = Form("{}"),
                       policy: Literal["isolate", "strict"] = Form("isolate")):
    state = request.app.state
    try:
        fields = import_review.parse_mapping(mapping)
    except ValueError as exc:
        raise HTTPException(422, f"映射无效：{exc}") from exc
    dataset = await run_in_threadpool(storage.get_dataset, state.engine, dataset_id)
    stream = await upload_stream(file)
    try:
        return state.drafts.submit(dataset, stream, Path(file.filename).name, limit, fields, policy)
    except BaseException:
        stream.close()
        raise


@router.get("/drafts/{token}")
def status(request: Request, token: str, response: Response):
    response.headers["Cache-Control"] = "no-store"
    drafts = request.app.state.drafts
    with drafts.lock:
        item = drafts.get(token)
        return {**item["info"], **item["meter"].sample()}


@router.get("/drafts/{token}/issues.csv")
def download_issues(request: Request, token: str):
    drafts = request.app.state.drafts
    with drafts.lock:
        item = drafts.get(token)
        if "csv" not in item:
            raise HTTPException(409, "请等待检查完成。")
        return Response(item["csv"], media_type="text/csv", headers={
            "Content-Disposition": 'attachment; filename="excluded-records.csv"', "Cache-Control": "no-store"})


@router.post("/drafts/{token}/cancel")
def cancel(request: Request, token: str):
    drafts = request.app.state.drafts
    with drafts.lock:
        if drafts.get(token)["info"]["stage"] == "publishing":
            raise HTTPException(409, "已进入事务写入阶段，完成后可从版本列表恢复。")
        drafts.discard(token)
    return {"status": "cancelled"}


@router.post("/drafts/{token}/publish")
def publish(request: Request, token: str):
    state = request.app.state
    drafts = state.drafts
    with drafts.lock:
        item = drafts.get(token)
        info = item["info"]
        if info["stage"] != "ready" or info["summary"]["blocked"]:
            raise HTTPException(409, "预览尚未通过，不能激活。")
        item["meter"] = TaskMeter()
        info.update(stage="publishing", phase="prepare", processed=0, total=0)

    def progress(phase, processed, total):
        with drafts.lock:
            info.update(phase=phase, processed=processed, total=total)

    key = info["dataset_id"]
    try:
        with state.lock:
            if storage.get_dataset(state.engine, key)["version"] != info["base_version"]:
                raise HTTPException(409, "当前版本已变更，请重新检查文件。")
            frame, quality, capabilities = item["prepared"]
            result = pipeline.publish_frame(state.engine, frame, key, f"上传 {info['filename']}", quality, capabilities,
                                            progress=progress)
            result["publication"] = item["meter"].finish()
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception as exc:
        logger.exception("Import publication failed for %s", key)
        raise HTTPException(500, "版本写入失败，原版本保持不变。") from exc
    finally:
        with drafts.lock:
            info["stage"] = "finished"
            drafts.discard(token)
    return result
