"""Self-contained analysis reports, kept apart from CSV download receipts."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from fastapi import HTTPException

from . import report_history


def directory(dataset_id):
    # dataset_id is a validated DatasetId, never a filename supplied by the client.
    return report_history.root() / "analysis-v1" / dataset_id


def save(result, title, template):
    report = dict(schema=1, title=title, template=template,
                  saved_at=datetime.now(timezone.utc).isoformat(), analysis=result)
    raw = json.dumps(report, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()
    key = hashlib.sha256(raw).hexdigest()
    parent = directory(result["source"]["dataset_id"])
    parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=parent, delete=False) as stream:
        temp = Path(stream.name)
    try:
        temp.write_bytes(raw)
        temp.replace(parent / (key + ".json"))
    finally:
        temp.unlink(missing_ok=True)
    return dict(id=key, **report)


def load(dataset_id, key):
    if not re.fullmatch("[a-f0-9]{64}", key):
        raise HTTPException(404, "找不到分析报告。")
    path = directory(dataset_id) / (key + ".json")
    try:
        if path.is_symlink():
            raise ValueError
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != key:
            raise ValueError
        report = json.loads(raw)
        if report["schema"] != 1 or report["analysis"]["source"]["dataset_id"] != dataset_id:
            raise ValueError
        return dict(id=key, **report)
    except FileNotFoundError as exc:
        raise HTTPException(404, "找不到分析报告。") from exc
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise HTTPException(409, "分析报告完整性校验失败，请检查本地存档。") from exc


def catalog(dataset_id):
    items, damaged = [], 0
    for path in directory(dataset_id).glob("*.json"):
        try:
            report = load(dataset_id, path.stem)
            analysis = report["analysis"]
            items.append(dict(id=report["id"], title=report["title"], template=report["template"],
                              saved_at=report["saved_at"], version=analysis["source"]["version"],
                              metric=analysis["metric"]))
        except (HTTPException, KeyError, TypeError):
            damaged += 1
    return dict(items=sorted(items, key=lambda row: row["saved_at"], reverse=True), damaged=damaged)
