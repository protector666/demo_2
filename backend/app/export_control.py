"""Coordinate cancellation and the point of publication within one workbench process."""
from collections import deque
from contextlib import contextmanager
from threading import Event, Lock

from fastapi import HTTPException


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
            self.active[token] = stop

        def checkpoint():
            if stop.is_set():
                raise HTTPException(409, "导出已取消，未新增记录。")

        try:
            yield checkpoint
        finally:
            with self.lock:
                if self.active.pop(token, None) is not None:
                    self.finished.append(token)

    def cancel(self, token):
        with self.lock:
            stop = self.active.get(token)
            if stop is not None:
                stop.set()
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
