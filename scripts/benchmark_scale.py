"""Isolated HTTP import, pagination and streamed report benchmark. See docs/STAGE8.md."""
import argparse
from contextlib import contextmanager
import csv
import hashlib
import json
import math
import multiprocessing
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time


@contextmanager
def measure(results, step, **processes):
    import psutil

    sources = {name: psutil.Process(pid) for name, pid in processes.items()}
    peaks = {name: 0 for name in sources}
    stop = threading.Event()

    def sample():
        for name, proc in sources.items():
            peaks[name] = max(peaks[name], proc.memory_info().rss)

    def monitor():
        while not stop.wait(.02):
            sample()

    sample()
    thread = threading.Thread(target=monitor)
    thread.start()
    start = time.perf_counter()
    try:
        yield
    finally:
        elapsed = time.perf_counter() - start
        stop.set()
        thread.join()
        sample()
    results[step] = dict(seconds=round(elapsed, 3), **{
        name + "_peak_mib": round(size / 2**20, 1) for name, size in peaks.items()})
    print(step, results[step], flush=True)


def serve(folder, listener, stop):
    import uvicorn

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    for name in ("VERSION", "REPORT", "EXPERIMENT", "STUDY", "ANALYSIS"):
        os.environ[f"PULSELENS_{name}_ROOT"] = str(folder / name)
    from app.main import create_app

    server = uvicorn.Server(uvicorn.Config(create_app("sqlite:///" + str(folder / "load.db")), log_level="error"))

    def shutdown():
        stop.wait()
        server.should_exit = True

    threading.Thread(target=shutdown, daemon=True).start()
    server.run(sockets=[listener])


@contextmanager
def isolated_http(folder):
    import httpx

    ctx = multiprocessing.get_context("spawn")
    stop = ctx.Event()
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        base = "http://127.0.0.1:" + str(listener.getsockname()[1])
        process = ctx.Process(target=serve, args=(folder, listener, stop))
        process.start()
        try:
            with httpx.Client(base_url=base, trust_env=False, timeout=480) as client:
                deadline = time.monotonic() + 60
                while process.is_alive() and time.monotonic() < deadline:
                    try:
                        client.get("/api/health", timeout=1).raise_for_status()
                        break
                    except httpx.TransportError:
                        time.sleep(.1)
                else:
                    raise RuntimeError("Local server did not start")
                yield client, {"client": os.getpid(), "server": process.pid}
        finally:
            stop.set()
            process.join(30)
            if process.is_alive():
                process.terminate()
                process.join()


def verify_report(path, rows, version):
    seen = bytearray(rows)
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        header = next(reader)
        if header[:2] != ["video_id", "watch_time"]:
            raise ValueError("Unexpected column order")
        index = header.index("meta_dataset_version")
        for row in reader:
            i = int(row[0])
            if not 0 <= i < rows or i % 100 == 0 or seen[i] or float(row[1]) != 7 or row[index] != version:
                raise ValueError("Unexpected value, duplicate ID or stale version")
            seen[i] = 1
    if sum(seen) != rows - math.ceil(rows / 100):
        raise ValueError("Incomplete export")


def run(rows=200000):
    if not 1000 <= rows <= 200000:
        raise ValueError("Expected 1000..200000 rows")
    total = rows - math.ceil(rows / 100)
    results = {"input": rows + 1, "inspected": rows, "published": total, "sample_ms": 20}
    with tempfile.TemporaryDirectory(prefix="pulse-http-") as tmp:
        folder = Path(tmp)
        source = folder / "input.csv"
        with source.open("w", encoding="utf-8", newline="") as f:
            f.write("uid,pid,watch_time,duration,period,liked\n")
            for i in range(rows + 1):
                f.write(f"{i % 200:04d},{i},{7 if i % 100 else -1},10,2023-12-01,1\n")
        with isolated_http(folder) as (client, processes):
            with measure(results, "preview", **processes), source.open("rb") as f:
                job = client.post("/api/import/drafts", files={"file": ("input.csv", f)},
                                  data={"dataset_id": "shortvideo", "limit": rows}).raise_for_status().json()
                url = "/api/import/drafts/" + job["id"]
                deadline = time.monotonic() + 480
                while job["stage"] != "ready":
                    if job["stage"] == "failed" or time.monotonic() > deadline:
                        raise RuntimeError(job["stage"])
                    time.sleep(.15)
                    job = client.get(url).raise_for_status().json()
                summary = job["summary"]
                if not summary["truncated"] or summary["excluded"] != rows - total or summary["clean_rows"] != total:
                    raise ValueError("Preview mismatch")
            with measure(results, "publish", **processes):
                version = client.post(url + "/publish").raise_for_status().json()["version"]
            if client.post(url + "/publish").status_code != 404:
                raise ValueError("Duplicate publish accepted")
            results["version"] = version
            with measure(results, "three_pages", **processes):
                for page in (1, 2, math.ceil(total / 25)):
                    data = client.get("/api/behaviors", params={"page": page, "page_size": 25,
                                      "sort": "watch_time"}).raise_for_status().json()
                    if data["total"] != total or len(data["items"]) != min(25, total - 25 * (page - 1)):
                        raise ValueError("Pagination mismatch")
            path = folder / "report.csv"
            params = dict(kind="behaviors", format="csv", dataset_version=version, fields="video_id,watch_time")
            with measure(results, "export", **processes), client.stream("GET", "/api/reports/export", params=params) as r:
                r.raise_for_status()
                with path.open("wb") as f:
                    for block in r.iter_bytes():
                        f.write(block)
                if path.stat().st_size != int(r.headers["content-length"]):
                    raise ValueError("Truncated transfer")
            verify_report(path, rows, version)
            history = client.get("/api/reports").raise_for_status().json()
            if len(history) != 1 or history[0]["row_count"] != total:
                raise ValueError("Export history mismatch")
            results["verified_bytes"] = path.stat().st_size
    return results


def full_source(root):
    """Run in a dedicated invocation against a read-only copy of the analysis layer."""
    if not (root / "shortvideo").is_dir():
        raise ValueError("Expected analysis root containing shortvideo")
    os.environ["PULSELENS_ANALYSIS_ROOT"] = str(root.resolve())
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    from app import parquet_layer

    stats = {}
    version = parquet_layer.load()[1]["version"]
    cases = {"all": {}, "part": dict(start="2022-09-15", end="2022-09-18", threshold=.8),
             "users": dict(users={"1", "2", "3"})}
    for key, filters in cases.items():
        with measure(stats, key, worker=os.getpid()):
            payload = parquet_layer.query(version, **filters)
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()
        stats[key].update(version=version, events=payload["summary"]["events"],
                          result_sha256=hashlib.sha256(encoded).hexdigest())
    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--rows", type=int, default=200000)
    scope.add_argument("--analysis-root", type=Path, help="Run real Parquet checks instead of HTTP upload")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a new output file")
    result = full_source(args.analysis_root) if args.analysis_root else run(args.rows)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(result, out, indent=2)
