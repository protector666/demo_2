"""Coordinate cancellation and the point of publication within one workbench process."""
from collections import deque
from contextlib import contextmanager
from threading import Event, Lock

from fastapi import HTTPException

from .task_metrics import TaskMeter


class ExportControl:
    def __init__(self):
        self.lock = Lock()
        self.active = {}
        self.finished = deque(maxlen=512)

    @contextmanager
    def start(self, token):
        stop = Event()
        with self.lock:
            if token in self.active or token in self.finished:
                raise HTTPException(409, "该次导出已提交或已取消，请核对导出记录。")
            item = dict(stop=stop, meter=TaskMeter(), processed=0)
            self.active[token] = item

        def checkpoint(processed=None):
            if processed is not None:
                with self.lock:
                    item["processed"] = processed
            if stop.is_set():
                raise HTTPException(409, "导出已取消，未新增记录。")

        try:
            yield checkpoint
        finally:
            with self.lock:
                if self.active.pop(token, None) is not None:
                    self.finished.append(token)

    def status(self, token):
        with self.lock:
            item = self.active.get(token)
            if item is None:
                return {"stage": "finished" if token in self.finished else "pending"}
            return {"stage": "cancelling" if item["stop"].is_set() else "writing",
                    "processed": item["processed"], **item["meter"].sample()}

    def cancel(self, token):
        with self.lock:
            item = self.active.get(token)
            if item is not None:
                item["stop"].set()
                return {"status": "cancelling"}
            if token not in self.finished:
                # A cancellation can arrive ahead of the request it refers to.
                self.finished.append(token)
                return {"status": "cancelled"}
            return {"status": "finished"}

    def publish(self, token, checkpoint, save):
        with self.lock:
            checkpoint()
            self.active.pop(token)
            self.finished.append(token)
        # Once publication starts, a late cancellation may stop the client
        # download but must not undo an already committed database row.
        return save()
