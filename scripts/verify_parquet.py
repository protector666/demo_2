"""Independent complete expanded-row comparison, cohort hashes and API recount.

No application imports; uses a bounded heap merge of ordered Parquet partitions.
All source and output file hashes are checked. Existing evidence is not replaced.
"""
import argparse
import csv
import hashlib
import heapq
import json
import math
import sqlite3
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
ACTIONS = ("liked", "commented", "shared", "followed", "collected", "disliked")
JSON_FIELDS = {"category_ids", "category_paths", "root_ids", "known_fields", "quality_flags", "source_row_ids"}
FLOATS = {"watch_time", "duration", "watch_ratio", "event_time", "author_fans_count", "age", "mod_price", "raw_p_hour"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def normalized(row):
    values = {}
    for key, value in row.items():
        if key in JSON_FIELDS:
            values[key] = json.loads(value)
        elif key in FLOATS:
            values[key] = float(value) if value not in ("", None) else None
        elif key in ACTIONS:
            values[key] = str(value).lower() in ("true", "1", "1.0")
        else:
            values[key] = value or ""
    return values


def key(row):
    return row["user_id"], row["video_id"], float(row["event_time"])


def row_hash(row):
    return hashlib.sha256(json.dumps(normalized(row), sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()).digest()


def records(path):
    for batch in pq.ParquetFile(path).iter_batches(batch_size=512, use_threads=False):
        yield from batch.to_pylist()


def fetch(base, path, params=None):
    url = base + path + ("?" + urllib.parse.urlencode(params) if params else "")
    with urllib.request.urlopen(url, timeout=120) as response:
        return json.load(response)


def verify(base, progress):
    parsed = urllib.parse.urlsplit(base)
    require(parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost") and not parsed.username, "loopback URL required")
    status = fetch(base, "/api/analysis/parquet/status")
    require(status["available"], "analysis layer unavailable")
    folder = ROOT / "backend/data/analysis/shortvideo" / status["version"]
    require(folder.resolve().parent == (ROOT / "backend/data/analysis/shortvideo").resolve(), "version path escape")
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    require(sha(folder / "manifest.json") == status["manifest_sha256"], "wrong manifest")
    recovery = ROOT / "backend/data/versions/source-recovery"
    inputs = {"original": ROOT.parent / "数据集/Gemini_job/interaction_filtered.csv", "recovered": recovery / "recovered.csv",
        "recovery_manifest": recovery / "manifest.json", "quarantine": recovery / "quarantine.jsonl",
        "taxonomy": ROOT.parent / "数据集/Gemini_job/categories_cn_en.csv"}
    require(all(sha(path) == manifest["recipe"]["inputs"][name] for name, path in inputs.items()), "source SHA mismatch")
    layers = {"expanded": [], "events": []}
    for item in manifest["files"]:
        path = (folder / item["path"]).resolve()
        require(path.is_relative_to(folder.resolve()) and path.is_file() and path.stat().st_size == item["bytes"] and sha(path) == item["sha256"], "output file mismatch")
        for layer in layers:
            if item["path"].startswith(layer + "/"):
                require(pq.ParquetFile(path).metadata.num_rows == item["rows"], "Parquet row count mismatch")
                layers[layer].append(path)
    require(all(len(files) <= 64 for files in layers.values()), "independent merge file budget exceeded")
    expanded = heapq.merge(*(records(path) for path in layers["expanded"]), key=lambda row: row["recovered_row"])
    count = 0
    with inputs["recovered"].open(encoding="utf-8-sig", newline="") as stream:
        for count, expected in enumerate(csv.DictReader(stream), 1):
            actual = next(expanded)
            require(actual.pop("recovered_row") == count and actual == expected, "expanded source row differs: " + str(count))
            if count % 500000 == 0:
                progress({"phase": "lossless_expanded_comparison", "rows": count})
    require(next(expanded, None) is None and count == manifest["counts"]["expanded_rows"], "expanded dataset length mismatch")
    require(sha(folder / "source-quarantine.jsonl") == sha(inputs["quarantine"]), "original quarantine changed")
    with sqlite3.connect((ROOT / "backend/data/pulselens.db").as_uri() + "?mode=ro", uri=True) as connection:
        cohort_version = connection.execute("SELECT version FROM dataset_info WHERE id='shortvideo'").fetchone()[0]
    with (ROOT / "backend/data/versions/shortvideo" / cohort_version / "data.csv").open(encoding="utf-8-sig", newline="") as stream:
        expected_cohort = {key(row): row_hash(row) for row in csv.DictReader(stream)}
    with inputs["taxonomy"].open(encoding="utf-8-sig", newline="") as stream:
        roots = {row["category_id"] for row in csv.DictReader(stream) if row["category_level"] == "1" and row["category_id"] == row["root_id"]}
    cases = [({}, lambda row: True), ({"start": "2022-09-16", "end": "2022-09-16"}, lambda row: row["period"] == "2022-09-16"),
        ({"category": "生活"}, lambda row: row["category"] == "生活"), ({"start": "2099-01-01"}, lambda row: False)]
    summaries = [{"events": 0, "users": set(), "videos": set(), "effective": 0, "completion": 0,
        "feedback": {action: {"known": 0, "positive": 0} for action in ACTIONS}, "roots": defaultdict(lambda: [0, Fraction(0)] )} for _ in cases]
    matched, previous, total = 0, None, 0
    for row in heapq.merge(*(records(path) for path in layers["events"]), key=key):
        identity = key(row)
        require(previous is None or previous < identity, "duplicate or unordered complete event")
        previous = identity
        total += 1
        if identity in expected_cohort:
            require(row_hash(row) == expected_cohort[identity], "cohort complete-field mismatch: " + str(identity))
            matched += 1
        fields = normalized(row)
        ids = fields["root_ids"]
        labels = set(value for value in ids if value in roots)
        if not labels or any(value not in roots for value in ids):
            labels.add("__unknown__")
        weight = Fraction(1, len(labels))
        for index, (_, include) in enumerate(cases):
            if not include(row):
                continue
            summary = summaries[index]
            summary["events"] += 1
            summary["users"].add(row["user_id"])
            summary["videos"].add(row["video_id"])
            summary["effective"] += row["watch_time"] > 3
            summary["completion"] += row["watch_ratio"] >= .9
            for action in ACTIONS:
                if fields["known_fields"].get(action) is True:
                    summary["feedback"][action]["known"] += 1
                    summary["feedback"][action]["positive"] += fields[action]
            for label in labels:
                summary["roots"][label][0] += 1
                summary["roots"][label][1] += weight
    require(total == manifest["counts"]["events"] and matched == len(expected_cohort), "event or cohort membership mismatch")
    checks = []
    for (filters, _), expected in zip(cases, summaries):
        actual = fetch(base, "/api/analysis/parquet/query", {"version": status["version"], **filters})
        n = expected["events"]
        require(actual["summary"]["events"] == n and actual["summary"]["users"] == len(expected["users"]) and actual["summary"]["videos"] == len(expected["videos"]), "filtered distinct counts differ")
        for action, value in expected["feedback"].items():
            require(all(actual["feedback"][action][key] == item for key, item in value.items()) and actual["feedback"][action]["unknown"] == n - value["known"], "known feedback denominator differs")
        rows = {row["category_id"]: row for row in actual["categories"]}
        require(set(rows) == set(expected["roots"]), "root bucket set differs")
        for category, (events, contribution) in expected["roots"].items():
            require(rows[category]["event_count"] == events and math.isclose(rows[category]["contribution"], float(contribution), abs_tol=1e-7, rel_tol=0), "root weight/count mismatch")
        require(sum(value[1] for value in expected["roots"].values()) == n and math.isclose(actual["summary"]["contribution_sum"], n, abs_tol=1e-7, rel_tol=0), "event mass not conserved")
        checks.append({"filters": filters, "events": n, "users": len(expected["users"]), "videos": len(expected["videos"]), "buckets": len(rows)})
    return {"status": "passed", "version": status["version"], "manifest_sha256": status["manifest_sha256"],
        "expanded_rows_compared_all_fields": count, "full_unique_events_checked": total,
        "cohort_version": cohort_version, "cohort_events_compared_all_fields": matched, "files_hashed": len(manifest["files"]), "api_cases": checks}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    require(args.output.suffix == ".json" and not args.output.exists() and any(args.output.resolve().is_relative_to(ROOT / name) for name in (".runtime", "docs")), "use a new JSON evidence path")
    result = verify(args.base_url.rstrip("/"), lambda value: print(json.dumps(value), flush=True))
    args.output.write_text(json.dumps({"schema": "parquet-independent-verification-v1", "checked_at": datetime.now(timezone.utc).isoformat(),
        "verifier_sha256": sha(Path(__file__)), **result}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
