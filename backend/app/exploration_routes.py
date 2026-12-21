"""Read-only, version-scoped ShortVideo experiments on the immutable CSV."""
import hashlib
import threading
from typing import Literal

import pandas as pd
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from . import evaluation, exploration, pipeline, recommendation, storage

router = APIRouter()


class ExplorationReader:
    """One result per workbench. Check bytes before reusing a computed report."""

    def __init__(self):
        self.lock = threading.Lock()
        self.cached = None

    def read(self, dataset):
        version, expected = dataset["version"], dataset["snapshot_sha256"]
        path = pipeline.snapshot_directory("shortvideo", version) / "data.csv"
        with self.lock, path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise HTTPException(409, "快照内容与清单不一致，请在数据管理中核对版本。")
            key = (version, expected, evaluation.digest(exploration.RULES))
            if self.cached and self.cached[0] == key:
                return self.cached[1]
            stream.seek(0)
            frame = pd.read_csv(stream, dtype=str, keep_default_na=False, usecols=exploration.FIELDS,
                                nrows=exploration.MAX_EVENTS + 1)
            if len(frame) != dataset["rows"]:
                raise HTTPException(409, "快照行数与当前版本不一致，请刷新数据源。")
            try:
                result = {"available": True, **exploration.study(frame, version, expected)}
            except ValueError as exc:
                return {"available": False, "reason": str(exc)}
            self.cached = (key, result)
            return result


@router.get("/api/exploration-study")
def exploration_study(request: Request, dataset_id: Literal["shortvideo"] = "shortvideo",
                      expected_version: str | None = Query(None, max_length=80)):
    state = request.app.state
    dataset = storage.get_dataset(state.engine, dataset_id)
    if not dataset or dataset["status"] != "ready" or not dataset["capabilities"].get("precise_time"):
        return {"available": False, "reason": "需要已导入且具备精确曝光时间的 ShortVideo 样本。"}
    if expected_version and dataset["version"] != expected_version:
        raise HTTPException(409, "当前数据版本已改变，请刷新后重新读取。")
    if dataset["rows"] > exploration.MAX_EVENTS or dataset["users"] > exploration.MAX_USERS:
        return {"available": False, "reason": "请使用不超过 20 万行、3,000 位用户的有界样本。"}
    try:
        source = recommendation.snapshot_dataset(state.engine, dataset)
        result = state.exploration_reader.read(source)
    except (OSError, ValueError, KeyError) as exc:
        raise HTTPException(409, "无法核验 ShortVideo 快照，请检查版本清单和快照文件。") from exc
    current = storage.get_dataset(state.engine, dataset_id)
    if not current or current["version"] != dataset["version"] or current["status"] != "ready":
        raise HTTPException(409, "计算期间数据版本已改变，请刷新后重新读取。")
    return JSONResponse(result, headers={"Cache-Control": "no-store"})
