"""Immutable filter receipts keyed by their content. No change to the seven DB tables."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import uuid

from . import pipeline, storage


def root():
    return Path(os.environ.get("PULSELENS_REPORT_ROOT", pipeline.version_root().parent / "report-receipts"))


def publish(engine, dataset, kind, name, count, settings):
    record = dict(name=name, kind=kind, dataset_id=dataset["id"], row_count=count,
                  created_at=datetime.now(timezone.utc).isoformat())
    data = json.dumps(dict(schema=1, nonce=uuid.uuid4().hex, record=record, settings=settings),
                      ensure_ascii=False, allow_nan=False, sort_keys=True, default=str).encode()
    identity = hashlib.sha256(data).hexdigest()[:32]
    path = root() / (identity + ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    # Write before commit. Readers only resolve files for committed DB rows.
    stream = path.open("xb")
    try:
        with stream:
            stream.write(data)
        with engine.begin() as conn:
            conn.execute(storage.reports.insert().values(id=identity, **record))
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return identity


def with_settings(row):
    record = dict(row)
    identity = record["id"]
    result = dict(record, settings=None, reason="旧记录或条件文件缺失，无法恢复原筛选。")
    if not re.fullmatch("[a-f0-9]{32}", identity):
        return result
    path = root() / (identity + ".json")
    try:
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest()[:32] != identity:
            raise ValueError
        receipt = json.loads(data)
        if receipt["schema"] != 1 or receipt["record"] != {k: v for k, v in record.items() if k != "id"}:
            raise ValueError
        result.update(settings=receipt["settings"], reason="")
    except FileNotFoundError:
        pass
    except (OSError, ValueError, KeyError, TypeError):
        result["reason"] = "条件文件无法核验，请重新配置报表。"
    return result
