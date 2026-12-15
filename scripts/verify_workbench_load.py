"""Exercise the upload boundary and concurrent reads in a disposable workbench."""
import argparse
import csv
import io
import json
import math
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median
import sys
import tempfile
import time
from unittest.mock import patch

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

from app.main import create_app
from app import storage
from benchmark_workbench import checksum, memory_mib


def require(condition, message):
    if not condition:
        raise ValueError(message)


def wait(client, path, deadline):
    seen = []
    while time.monotonic() < deadline:
        response = client.get(path)
        response.raise_for_status()
        job = response.json()
        if not seen or seen[-1] != job["stage"]:
            seen.append(job["stage"])
        if job["stage"] == "ready":
            return job["summary"], seen
        require(job["stage"] != "failed", "Draft validation failed")
        time.sleep(.1)
    raise TimeoutError("Draft did not finish within the verification window")


def concurrent_reads(client, total, workers):
    def read(i):
        page = (1, 2, math.ceil(total / 25))[i % 3]
        start = time.monotonic()
        r = client.get("/api/behaviors", params={"page": page, "page_size": 25, "sort": "watch_time"})
        r.raise_for_status()
        payload = r.json()
        require(payload["total"] == total, "Changed row count")
        require(len(payload["items"]) == min(25, total - 25 * (page - 1)), "Incomplete page")
        return page, checksum(payload), (time.monotonic() - start) * 1000

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(read, range(workers * 6)))
    digests = {}
    times = []
    for page, digest, elapsed in results:
        require(digests.setdefault(page, digest) == digest, "Inconsistent repeated page")
        times.append(elapsed)
    return {"workers": workers, "requests": len(times), "median_ms": round(median(times), 1),
            "p95_ms": round(sorted(times)[math.ceil(.95 * len(times)) - 1], 1), "stable_pages": len(digests)}


def export_check(client, version, rows):
    start = time.monotonic()
    response = client.get("/api/reports/export", params={"kind": "behaviors", "format": "csv",
                          "dataset_version": version, "fields": "video_id,watch_time"})
    response.raise_for_status()
    require(len(response.content) == int(response.headers["content-length"]), "Truncated CSV")
    seen = bytearray(rows)
    with io.TextIOWrapper(io.BytesIO(response.content), encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        header = next(reader)
        require(header[:2] == ["video_id", "watch_time"], "Column order changed")
        index = header.index("meta_dataset_version")
        for row in reader:
            item = int(row[0])
            require(0 <= item < rows and item % 100 != 0 and not seen[item], "Unexpected video ID")
            require(row[index] == version and float(row[1]) == 7, "Value or provenance mismatch")
            seen[item] = 1
    saved = client.get("/api/reports").json()
    total = rows - math.ceil(rows / 100)
    require(sum(seen) == total and len(saved) == 1 and saved[0]["row_count"] == total, "Export count mismatch")
    return dict(rows=total, bytes=len(response.content), export_and_readback_s=round(time.monotonic() - start, 2))


def run(rows=200000, workers=4):
    if not (1000 <= rows <= 200000 and 1 <= workers <= 8):
        raise ValueError("rows must be 1000..200000 and workers must be 1..8")
    with tempfile.TemporaryDirectory(prefix="pulselens-load-") as tmp:
        root = Path(tmp)
        synthetic = "uid,pid,watch_time,duration,period,liked\n" + "".join(
            f"{i % 200:04d},{i},{7 if i % 100 else -1},10,2023-12-01,1\n" for i in range(rows + 1))
        environment = {"PULSELENS_VERSION_ROOT": str(root / "versions"),
                       "PULSELENS_REPORT_ROOT": str(root / "receipts")}
        with patch.dict(os.environ, environment), TestClient(create_app("sqlite:///" + str(root / "load.db"))) as client:
            def version():
                return storage.get_dataset(client.app.state.engine, "shortvideo")["version"]

            def launch():
                response = client.post("/api/import/drafts", files={"file": ("synthetic.csv", synthetic)},
                                       data={"dataset_id": "shortvideo", "limit": rows})
                response.raise_for_status()
                return "/api/import/drafts/" + response.json()["id"]

            old = version()
            first = launch()
            client.post(first + "/cancel").raise_for_status()
            require(client.post(first + "/publish").status_code == 404 and version() == old,
                    "Cancelled draft affected the active version")
            start = time.monotonic()
            draft = launch()
            summary, stages = wait(client, draft, start + 480)
            count = rows - math.ceil(rows / 100)
            require(summary["truncated"] and summary["excluded"] == rows - count and summary["clean_rows"] == count,
                    "Truncation or exclusion counts do not reconcile")
            require(version() == old, "Preview published the dataset")
            preview = time.monotonic()
            client.post(draft + "/publish").raise_for_status()
            published = time.monotonic()
            current = version()
            require(current != old, "Publish did not change version")
            require(client.post(draft + "/publish").status_code == 404, "Duplicate publish accepted")
            print(f"Verified {count} rows, checking concurrent reads and CSV", flush=True)
            reads = concurrent_reads(client, count, workers)
            export = export_check(client, current, rows)
            return dict(scope="Synthetic upload, isolated SQLite, TestClient including client buffers",
                        input_rows=rows + 1, inspected=rows, truncated=1, excluded=rows-count, published=count,
                        cancel_verified=True, replay_rejected=True, stages=stages, preview_s=round(preview-start, 2),
                        publish_s=round(published-preview, 2), reads=reads, export=export, peak_mib=memory_mib())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=200000)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a new output file")
    result = run(args.rows, args.workers)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
    print(json.dumps(result))
