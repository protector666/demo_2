"""Local API timings. Always use a disposable SQLite snapshot, including exports."""
import argparse
import hashlib
import json
import os
import platform
import sqlite3
import statistics
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def memory_mib():
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("faults", wintypes.DWORD),
                        ("peak", ctypes.c_size_t), ("working", ctypes.c_size_t),
                        ("other", ctypes.c_size_t * 6)]

        values = Counters()
        values.size = ctypes.sizeof(values)
        if not ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(-1), ctypes.byref(values), values.size):
            raise ctypes.WinError()
        return round(values.peak / 2**20, 1)
    import resource
    unit = 2**20 if sys.platform == "darwin" else 1024
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / unit, 1)


def normalize(value):
    if isinstance(value, float):
        return round(value, 9)
    if isinstance(value, list):
        return [normalize(v) for v in value]
    if isinstance(value, dict):
        return {key: normalize(v) for key, v in value.items()}
    return value


def checksum(value):
    return hashlib.sha256(json.dumps(normalize(value), sort_keys=True).encode()).hexdigest()


def measure(client, dataset, url, repeat):
    samples = []
    hashes = set()
    for _ in range(repeat + 1):
        start = time.perf_counter()
        params = {"dataset_id": dataset}
        if url == "overview":
            params["include_actions"] = "true"
        response = client.get("/api/" + url, params=params)
        response.raise_for_status()
        samples.append(round((time.perf_counter() - start) * 1000, 2))
        hashes.add(checksum(response.json()))
    if len(hashes) != 1:
        raise RuntimeError(f"Unstable response for {dataset} {url}")
    return {"first_ms": samples[0], "warm_median_ms": statistics.median(samples[1:]),
            "all_ms": samples, "digest": hashes.pop(), "process_peak_mib": memory_mib()}


def run(args):
    from contextlib import closing
    from fastapi.testclient import TestClient
    from app.main import create_app
    info = {"python": platform.python_version(), "os": platform.system(), "sqlite": sqlite3.sqlite_version,
            "cpu_count": os.cpu_count(), "datasets": {}, "scope": "TestClient, first request then warm, OS cache retained"}
    endpoints = ["behaviors", "users", "overview"]
    roots = {}
    if getattr(args, "analysis", False):
        endpoints.extend(["behavior-insights", "change-analysis"])
        roots["PULSELENS_VERSION_ROOT"] = str(args.database.resolve().parent / "versions")
    with tempfile.TemporaryDirectory() as tmp, patch.dict(
        os.environ, {**roots, "PULSELENS_REPORT_ROOT": str(Path(tmp) / "receipts")}
    ):
        db = Path(tmp) / "measure.db"
        with closing(sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True)) as src, \
                closing(sqlite3.connect(db)) as dest:
            src.backup(dest)
        with TestClient(create_app("sqlite:///" + str(db))) as client:
            info["openapi"] = checksum(client.get("/openapi.json").json())
            for source in client.get("/api/datasets").json():
                key = source["id"]
                if source["status"] != "ready" or (args.dataset and args.dataset != key):
                    continue
                row = info["datasets"][key] = {"rows": source["rows"], "version": source["version"]}
                if args.export:
                    start = time.perf_counter()
                    params = {"dataset_id": key, "kind": "behaviors", "format": "csv"}
                    response = client.get("/api/reports/export", params=params)
                    response.raise_for_status()
                    row["csv"] = {
                        "ms": round((time.perf_counter() - start) * 1000, 2),
                        "bytes": len(response.content),
                        "digest": hashlib.sha256(response.content).hexdigest(),
                        "process_peak_mib": memory_mib(),
                    }
                    del response
                else:
                    for name in endpoints:
                        row[name] = measure(client, key, name, args.repeat)
                        print(key, name, row[name]["warm_median_ms"], flush=True)
            if not info["datasets"]:
                raise ValueError("No matching ready datasets")
    return info


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=ROOT / "backend/data/pulselens.db")
    parser.add_argument("--repeat", type=int, default=3, choices=range(1, 101))
    parser.add_argument("--dataset")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--analysis", action="store_true", help="Include insights and comparisons using versions/ beside the database")
    mode.add_argument("--export", action="store_true", help="Measure full CSV separately, client buffers included")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new output path")
    args.output.parent.mkdir(exist_ok=True, parents=True)
    result = run(args)
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
