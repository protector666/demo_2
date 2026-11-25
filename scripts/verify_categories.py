"""Independent exact-fraction CSV recount and read-only category API/export QA.

No application or research imports. Does not train, import, switch versions or
write report history. Refuses to overwrite verification evidence.
"""
import argparse
import csv
import hashlib
import io
import json
import math
import sqlite3
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
ACTIONS = ("liked", "commented", "shared", "followed", "collected", "disliked")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def recount(events, roots):
    sums = defaultdict(lambda: defaultdict(Fraction))
    unknown = partial = memberships = 0
    for event in events:
        ids = json.loads(event["root_ids"])
        confirmed = sorted(set(value for value in ids if value in roots))
        uncertain = any(value not in roots for value in ids) or not confirmed
        unknown += not confirmed
        partial += uncertain
        labels = confirmed + (["__unknown__"] if uncertain else [])
        weight = Fraction(1, len(labels))
        require(weight * len(labels) == 1, "event contribution does not conserve")
        memberships += len(labels)
        known = json.loads(event["known_fields"])
        for label in labels:
            totals = sums[label]
            totals["event_count"] += 1
            totals["contribution"] += weight
            for action in ACTIONS:
                if known.get(action) is True:
                    totals[f"{action}_known_events"] += 1
                    totals[f"{action}_known_weight"] += weight
                    if event[action].lower() in ("true", "1", "1.0"):
                        totals[f"{action}_positive_events"] += 1
                        totals[f"{action}_positive_weight"] += weight
    rows = {}
    for label, totals in sums.items():
        values = {key: float(value) for key, value in totals.items()}
        values.update(coverage_rate=float(totals["event_count"] / len(events)), contribution_share=float(totals["contribution"] / len(events)))
        for action in ACTIONS:
            count, weight = totals[f"{action}_known_events"], totals[f"{action}_known_weight"]
            values.update({f"{action}_known_events": float(count), f"{action}_known_weight": float(weight),
                f"{action}_positive_events": float(totals[f"{action}_positive_events"]), f"{action}_positive_weight": float(totals[f"{action}_positive_weight"]),
                f"{action}_unknown_events": float(totals["event_count"] - count), f"{action}_unknown_weight": float(totals["contribution"] - weight),
                f"{action}_event_rate": float(totals[f"{action}_positive_events"] / count) if count else None,
                f"{action}_weighted_rate": float(totals[f"{action}_positive_weight"] / weight) if weight else None})
        rows[label] = values
    require(sum(totals["contribution"] for totals in sums.values()) == len(events), "global exact conservation failed")
    return rows, {"events": len(events), "membership_count": memberships, "contribution_sum": len(events), "fully_unknown_events": unknown, "unresolved_events": partial}


def compare(expected, actual):
    for key, value in expected.items():
        observed = actual.get(key)
        if value is None:
            require(observed in (None, ""), "undefined denominator became a value: " + key)
        else:
            tolerance = 1e-7 if "weight" in key or key in ("contribution", "contribution_sum") else 1e-12
            require(observed is not None and math.isclose(float(observed), value, rel_tol=0, abs_tol=tolerance), "count/weight/rate mismatch: " + key)


def fetch(base, path, params):
    request = urllib.request.Request(base + path + "?" + urllib.parse.urlencode(params))
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read(), {key.lower(): value for key, value in response.headers.items()}


def verify(base):
    parsed = urllib.parse.urlsplit(base)
    require(parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost") and not parsed.username and parsed.path in ("", "/"), "use a loopback application URL")
    with sqlite3.connect((ROOT / "backend/data/pulselens.db").as_uri() + "?mode=ro", uri=True) as connection:
        version = connection.execute("SELECT version FROM dataset_info WHERE id='shortvideo'").fetchone()[0]
    snapshot = ROOT / "backend/data/versions/shortvideo" / version / "data.csv"
    baseline = json.loads((ROOT / "docs/release-baseline.json").read_text(encoding="utf-8"))
    expected_hash = next(row["sha256"] for row in baseline["files"] if row["path"] == snapshot.relative_to(ROOT).as_posix())
    require(sha256(snapshot) == expected_hash, "accepted event snapshot changed")
    dictionary = ROOT.parent / "数据集/Gemini_job/categories_cn_en.csv"
    audit = json.loads((ROOT / "docs/gemini-source-catalog.json").read_text(encoding="utf-8"))
    dictionary_hash = sha256(dictionary)
    require(dictionary_hash == audit["inputs"]["categories"]["sha256"], "audited taxonomy changed")
    with dictionary.open(encoding="utf-8-sig", newline="") as stream:
        roots = {row["category_id"] for row in csv.DictReader(stream) if row["category_level"] == "1" and row["root_id"] == row["category_id"]}
    with snapshot.open(encoding="utf-8-sig", newline="") as stream:
        events = list(csv.DictReader(stream))
    cases = [({}, events), ({"start": "2022-09-16", "end": "2022-09-16"}, [row for row in events if row["period"] == "2022-09-16"]),
        ({"category": events[0]["category"]}, [row for row in events if row["category"] == events[0]["category"]]),
        ({"start": "2099-01-01"}, [])]
    results = []
    for filters, selected in cases:
        expected, summary = recount(selected, roots)
        raw, _ = fetch(base, "/api/analysis/categories", filters)
        payload = json.loads(raw)
        require(payload["dataset"]["version"] == version and payload["taxonomy_sha256"] == dictionary_hash, "wrong version/taxonomy")
        compare(summary, payload["summary"])
        require({row["category_id"] for row in payload["rows"]} == set(expected), "category bucket set differs")
        for row in payload["rows"]:
            compare(expected[row["category_id"]], row)
        downloads = {}
        for format in ("csv", "xlsx"):
            raw, headers = fetch(base, "/api/analysis/categories/export", {**filters, "format": format, "expected_version": version})
            require("attachment" in headers.get("content-disposition", ""), "export is not an attachment")
            if format == "csv":
                records = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
                metadata = {key.removeprefix("meta_"): value for key, value in records[0].items() if key.startswith("meta_")}
                records = records[1:]
            else:
                book = load_workbook(io.BytesIO(raw), data_only=False)
                values = list(book["根分类统计"].values)
                records = [dict(zip(values[0], row)) for row in values[1:]] if values else []
                metadata = dict(list(book["口径与来源"].values)[1:])
                book.close()
            require(metadata["dataset_version"] == version and int(metadata["events"]) == len(selected), "export metadata mismatch")
            require(metadata["mode"] == "root_multi_1_over_m" and metadata["taxonomy_sha256"] == dictionary_hash, "export definitions missing")
            require(len(records) == len(expected), "export bucket count mismatch")
            for row in records:
                compare(expected[row["category_id"]], row)
            downloads[format] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
        results.append({"filters": filters, **summary, "buckets": len(expected), "exports": downloads})
    for path in ("/api/analysis/categories", "/api/analysis/categories/export"):
        try:
            fetch(base, path, {"dataset_id": "vk_lsvd"})
            raise ValueError("VK classification should be unsupported")
        except urllib.error.HTTPError as error:
            require(error.code == 422, "VK capability error is not explicit")
    return {"base_url": base, "version": version, "snapshot_sha256": expected_hash, "taxonomy_sha256": dictionary_hash, "cases": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    target = args.output.resolve()
    require(target.suffix == ".json" and any(target.is_relative_to(ROOT / folder) for folder in (".runtime", "docs")), "use a new JSON evidence file under .runtime or docs")
    require(not args.output.exists(), "refusing to overwrite evidence")
    result = verify(args.base_url.rstrip("/"))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"schema": "root-category-independent-verification-v1", "status": "passed",
        "checked_at": datetime.now(timezone.utc).isoformat(), "verifier_sha256": sha256(Path(__file__)), **result}, ensure_ascii=False, indent=2), encoding="utf-8")
    print("PASSED: exact-fraction snapshot recount, 4 filter cases, CSV/XLSX and VK capability checks")


if __name__ == "__main__":
    main()
