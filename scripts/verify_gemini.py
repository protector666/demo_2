"""Independently verify the Gemini catalog using csv records, without importing the app."""
import argparse
import csv
import hashlib
import json
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify(base_url=None):
    report = ROOT / "docs/gemini-source-catalog.json"
    audit = json.loads(report.read_text(encoding="utf-8"))
    original = ROOT.parent / "数据集/Gemini_job"
    recovered = ROOT / "backend/data/versions/source-recovery"
    files = {"interactions": original / "interaction_filtered.csv", "categories": original / "categories_cn_en.csv",
        "dictionary": original / "字段描述.xlsx", "recovered": recovered / "recovered.csv",
        "recovery_manifest": recovered / "manifest.json"}
    assert audit["schema"] == "gemini-source-catalog-v1" and audit["upstream_verified"] is False
    hashes = {key: digest(path) for key, path in files.items()}
    assert hashes == {key: value["sha256"] for key, value in audit["inputs"].items()}
    manifest = json.loads(files["recovery_manifest"].read_text(encoding="utf-8"))
    assert hashes["interactions"] == manifest["source_sha256"] and hashes["recovered"] == manifest["recovered_sha256"]
    with files["categories"].open(encoding="utf-8-sig", newline="") as stream:
        categories = [{key: value.strip() for key, value in row.items()} for row in csv.DictReader(stream)]
    by_id = defaultdict(list)
    for row in categories:
        by_id[row["category_id"]].append(row)
    allowed = {(r["category_id"], r["category_level"], r["parent_id"], r["root_id"]) for r in categories}
    counts = Counter()
    levels = Counter()
    unknown = Counter()
    with files["recovered"].open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        header = next(reader)
        positions = [header.index(field) for field in ("category_id", "category_level", "parent_id", "root_id")]
        for row in reader:
            key = tuple(row[i] for i in positions)
            counts["total_rows"] += 1
            levels[key[1]] += 1
            if key[0] not in by_id:
                counts["unknown_category_rows"] += 1; unknown[key[0]] += 1
            else:
                counts["known_category_rows"] += 1
                counts["hierarchy_matching_rows" if key in allowed else "hierarchy_mismatch_rows"] += 1
    assert counts["total_rows"] == manifest["row_count"]
    assert {key: counts[key] for key in audit["taxonomy"]["counts"]} == audit["taxonomy"]["counts"]
    assert dict(levels) == audit["taxonomy"]["observed_levels"]
    assert [{"category_id": key, "rows": count} for key, count in sorted(unknown.items())] == audit["taxonomy"]["unknown_ids"]
    conflicts = []
    for key, rows in sorted(by_id.items()):
        fields = [field for field in ("category_name_cn", "category_name_en", "category_level", "parent_id", "root_id")
            if len({r[field] for r in rows}) > 1]
        if fields:
            conflicts.append({"category_id": key, "fields": fields, "entries": rows})
    assert conflicts == audit["taxonomy"]["conflicts"]
    assert (len(categories), len(by_id), sum(len(rows) > 1 for rows in by_id.values())) == (
        audit["taxonomy"]["rows"], audit["taxonomy"]["unique_ids"], audit["taxonomy"]["duplicate_ids"])
    with files["interactions"].open(encoding="utf-8-sig", newline="") as stream:
        raw_fields = next(csv.reader(stream))
    workbook = load_workbook(files["dictionary"], read_only=True, data_only=True)
    try:
        described = {str(row[0]).strip() for row in workbook.worksheets[0].iter_rows(min_row=2, values_only=True) if row[0]}
    finally:
        workbook.close()
    assert sorted(set(raw_fields) - described) == audit["dictionary"]["undocumented_columns"]
    assert sorted(described - set(raw_fields)) == audit["dictionary"]["dictionary_only_fields"]
    assert (len(raw_fields), len(described)) == (audit["dictionary"]["source_columns"], audit["dictionary"]["described_fields"])
    if base_url:
        def get(path):
            with urllib.request.urlopen(base_url.rstrip("/") + path, timeout=30) as response:
                return json.load(response)
        live = get("/api/source/gemini")
        active = next(row for row in get("/api/datasets") if row["id"] == "shortvideo")
        assert live["audit"] == audit and live["audit_sha256"] == digest(report)
        assert live["freshness"]["mode"] == "metadata_only" and live["freshness"]["inputs_match"] is True
        assert live["active"]["lineage_matches"] is True and live["active"]["version"] == active["version"]
        for key in ("rows", "users", "items"):
            assert live["active"][key] == active[key]
    return {"status": "passed", "schema": "gemini-catalog-independent-verification-v1",
        "checked_at": datetime.now(timezone.utc).isoformat(), "audit_sha256": digest(report),
        "verifier_sha256": digest(Path(__file__)), "input_sha256": hashes,
        "reconstructed_rows_checked": counts["total_rows"], "taxonomy_counts": dict(counts),
        "translation_conflicts": len(conflicts), "raw_columns": len(raw_fields), "described_fields": len(described),
        "live_api_checked": bool(base_url), "new_imports": 0, "new_training_runs": 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Output exists; use a new evidence filename.")
    result = verify(args.base_url)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
    print(f"PASSED: {result['reconstructed_rows_checked']} expanded rows; five source hashes; dictionary; {args.output}")


if __name__ == "__main__":
    main()
