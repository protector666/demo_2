"""Independent read-only verification of the downloaded VK-LSVD small subset.

Only source files are read. Bounded temporary pair indexes live under .runtime;
no application modules, business databases, models or snapshots are imported.
An official match means equality with a pinned repository LFS SHA256, not a
claim that platform feedback is unbiased or that upstream business truth was
independently observed.
"""
import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
import urllib.request
import uuid
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "deepvk/VK-LSVD"
SUBSET = "ur0.01_ir0.01"
PREFIX = "subsamples/" + SUBSET
DEFAULT_SOURCE = ROOT.parent / "数据集/Gemini_job/VK-LSVD"
INTERACTION_SCHEMA = {"user_id": "uint32", "item_id": "uint32", "place": "uint8", "platform": "uint8",
    "agent": "uint8", "timespent": "uint8", "like": "bool", "dislike": "bool", "share": "bool",
    "bookmark": "bool", "click_on_author": "bool", "open_comments": "bool"}
USER_SCHEMA = {"user_id": "uint32", "age": "uint8", "gender": "uint8", "geo": "uint8", "train_interactions_rank": "uint32"}
ITEM_SCHEMA = {"item_id": "uint32", "author_id": "uint32", "duration": "uint8", "train_interactions_rank": "uint32"}
BOOL_FIELDS = ("like", "dislike", "share", "bookmark", "click_on_author", "open_comments")


class VerificationError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise VerificationError(message)


def expected_files():
    return [f"{PREFIX}/train/week_{week:02}.parquet" for week in range(25)] + [
        f"{PREFIX}/validation/week_25.parquet", f"{PREFIX}/test/week_26.parquet",
        "metadata/items_metadata.parquet", "metadata/users_metadata.parquet"]


def file_hash(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def parquet_magic(path):
    size = path.stat().st_size
    require(size >= 12, "Parquet file is too short: " + path.name)
    with path.open("rb") as stream:
        start = stream.read(4)
        stream.seek(-8, 2)
        footer = stream.read(8)
    require(start == b"PAR1" and footer[-4:] == b"PAR1", "Not a complete Parquet file: " + path.name)
    length = int.from_bytes(footer[:4], "little")
    require(0 < length <= size - 12, "Parquet footer length exceeds file: " + path.name)
    return length


def fetch_json(url):
    require(url.startswith("https://huggingface.co/api/datasets/deepvk/VK-LSVD"), "Unexpected metadata endpoint")
    request = urllib.request.Request(url, headers={"User-Agent": "PulseLens-independent-source-verifier"})
    with urllib.request.urlopen(request, timeout=30) as response:
        payload = response.read(4 * 1024 * 1024 + 1)
        require(len(payload) <= 4 * 1024 * 1024, "Official metadata response exceeds limit")
        require(not response.headers.get("Link"), "Official listing is paginated; refusing an incomplete manifest")
    return json.loads(payload)


def official_catalog(revision=None):
    if revision is None:
        revision = fetch_json("https://huggingface.co/api/datasets/deepvk/VK-LSVD")["sha"]
    require(isinstance(revision, str) and re.fullmatch("[a-f0-9]{40}", revision), "Invalid official repository revision")
    files, urls = {}, []
    for prefix in (PREFIX, "metadata"):
        url = f"https://huggingface.co/api/datasets/{REPOSITORY}/tree/{revision}/{prefix}?recursive=true&expand=false"
        urls.append(url)
        for item in fetch_json(url):
            if item.get("type") != "file" or item.get("path") not in expected_files():
                continue
            lfs = item.get("lfs") or {}
            sha = lfs.get("oid")
            require(isinstance(sha, str) and re.fullmatch("[a-f0-9]{64}", sha), "Official file has no LFS SHA256: " + item["path"])
            require(type(item.get("size")) is int and item["size"] == lfs.get("size"), "Official file size evidence differs")
            files[item["path"]] = {"bytes": item["size"], "sha256": sha}
    require(set(files) == set(expected_files()), "Official manifest does not contain all 29 expected files")
    return {"repository": REPOSITORY, "revision": revision, "hash_kind": "git-lfs content SHA256; not Xet chunk hash",
            "files": files, "metadata_urls": urls, "retrieved_at": datetime.now(timezone.utc).isoformat()}


class UInt32Set:
    """Exact segmented bitset: dense 20M IDs need about 2.5 MB, not 20M objects."""
    def __init__(self, max_bytes=128 * 1024 * 1024):
        self.parts, self.count, self.duplicates, self.max_bytes = {}, 0, 0, max_bytes

    def add(self, value):
        require(type(value) is int and 0 <= value <= 0xFFFFFFFF, "Identity is not uint32")
        upper, lower = value >> 16, value & 0xFFFF
        part = self.parts.get(upper)
        if part is None:
            require((len(self.parts) + 1) * 8192 <= self.max_bytes, "Identity bitmap budget exceeded; no sampled downgrade")
            part = self.parts[upper] = bytearray(8192)
        index, mask = lower >> 3, 1 << (lower & 7)
        if part[index] & mask:
            self.duplicates += 1
            return False
        part[index] |= mask
        self.count += 1
        return True

    def __contains__(self, value):
        part = self.parts.get(value >> 16)
        lower = value & 0xFFFF
        return bool(part and part[lower >> 3] & (1 << (lower & 7)))


def schema_check(parquet, expected, name):
    actual = {field.name: str(field.type) for field in parquet.schema_arrow}
    require(actual == expected, "Parquet field names/types differ: " + name + " (" + json.dumps(actual, sort_keys=True) + ")")
    return actual


def add_ranges(ranges, name, array, pc):
    if len(array) == array.null_count:
        return
    values = pc.min_max(array).as_py()
    old = ranges.get(name)
    ranges[name] = {"min": min(old["min"], values["min"]) if old else values["min"],
                    "max": max(old["max"], values["max"]) if old else values["max"]}


def inspect_source(source_root, catalog=None, expected_rows=4_044_900):
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    source_root = Path(source_root).resolve()
    require(source_root.is_dir(), "Source folder does not exist")
    paths = expected_files()
    actual_paths = {path.relative_to(source_root).as_posix() for path in source_root.rglob("*.parquet")}
    require(actual_paths == set(paths), "Missing or unexpected Parquet files: " + json.dumps(sorted(actual_paths ^ set(paths))))
    files, signatures = [], {}
    for relative in paths:
        path = (source_root / relative).resolve()
        require(path.is_relative_to(source_root) and path.is_file(), "Source path escaped source directory")
        stat = path.stat()
        sha = file_hash(path)
        entry = {"path": relative, "bytes": stat.st_size, "sha256": sha, "footer_bytes": parquet_magic(path)}
        signatures[relative] = (stat.st_size, stat.st_mtime_ns)
        if catalog is not None:
            require(entry["sha256"] == catalog["files"][relative]["sha256"] and entry["bytes"] == catalog["files"][relative]["bytes"],
                    "Official file content differs: " + relative)
        parquet = pq.ParquetFile(path, page_checksum_verification=True)
        kind = USER_SCHEMA if relative.endswith("users_metadata.parquet") else ITEM_SCHEMA if relative.endswith("items_metadata.parquet") else INTERACTION_SCHEMA
        entry.update(schema=schema_check(parquet, kind, relative), rows=parquet.metadata.num_rows,
                     row_groups=parquet.metadata.num_row_groups)
        files.append(entry)

    users, items, train_users, train_items = UInt32Set(), UInt32Set(), UInt32Set(), UInt32Set()
    counts, ranges, nulls, positives, known = Counter(), {}, Counter(), Counter(), Counter()
    pairs = duplicate_pairs = 0
    runtime = ROOT / ".runtime/vk-source-audit"
    runtime.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=runtime, prefix="pairs-") as temporary:
        with closing(sqlite3.connect(Path(temporary) / "pairs.sqlite")) as index:
            index.execute("PRAGMA journal_mode=OFF")
            index.execute("PRAGMA synchronous=OFF")
            index.execute("PRAGMA cache_size=-16384")
            index.execute("CREATE TABLE pair (user_id INTEGER, item_id INTEGER, PRIMARY KEY(user_id,item_id)) WITHOUT ROWID")
            for entry in files[:27]:
                split = entry["path"].split("/")[-2]
                week = int(Path(entry["path"]).stem.split("_")[-1])
                rows = 0
                parquet = pq.ParquetFile(source_root / entry["path"], page_checksum_verification=True)
                for batch in parquet.iter_batches(batch_size=65536):
                    columns = dict(zip(batch.schema.names, batch.columns))
                    for name, array in columns.items():
                        nulls[name] += array.null_count
                    for name in ("user_id", "item_id", "timespent", "place", "platform", "agent"):
                        add_ranges(ranges, name, columns[name], pc)
                    for name in BOOL_FIELDS:
                        known[name] += len(columns[name]) - columns[name].null_count
                        positives[name] += int(pc.sum(columns[name]).as_py() or 0)
                    counts["timespent_255"] += int(pc.sum(pc.equal(columns["timespent"], 255)).as_py() or 0)
                    counts["effective_gt_3"] += int(pc.sum(pc.greater(columns["timespent"], 3)).as_py() or 0)
                    user_ids, item_ids = columns["user_id"].to_pylist(), columns["item_id"].to_pylist()
                    require(not columns["user_id"].null_count and not columns["item_id"].null_count, "Interaction identity is null")
                    before = index.total_changes
                    index.executemany("INSERT OR IGNORE INTO pair VALUES (?,?)", zip(user_ids, item_ids))
                    duplicate_pairs += len(user_ids) - (index.total_changes - before)
                    for user, item in zip(user_ids, item_ids):
                        users.add(user); items.add(item)
                        if split == "train":
                            train_users.add(user); train_items.add(item)
                    rows += batch.num_rows
                require(rows == entry["rows"], "Decoded row count differs from footer: " + entry["path"])
                entry.update(split=split, week=week, decoded_rows=rows)
                counts[split + "_rows"] += rows
                pairs += rows
    require(pairs == expected_rows, f"Interaction count differs: expected {expected_rows}, decoded {pairs}")
    require(not any(nulls.values()), "Interaction fields have missing values: " + json.dumps(dict(nulls)))

    metadata = {}
    duration_lookup = {}
    for name, primary, references in (("items", "item_id", items), ("users", "user_id", users)):
        relative = "metadata/" + name + "_metadata.parquet"
        parquet = pq.ParquetFile(source_root / relative, page_checksum_verification=True)
        seen, matched = UInt32Set(), UInt32Set()
        metanulls, metaranges, metacounts = Counter(), {}, Counter()
        rows = 0
        for batch in parquet.iter_batches(batch_size=65536):
            columns = dict(zip(batch.schema.names, batch.columns))
            for field, array in columns.items():
                metanulls[field] += array.null_count
                add_ranges(metaranges, field, array, pc)
            require(not columns[primary].null_count, "Metadata identity is null")
            identities = columns[primary].to_pylist()
            if name == "items":
                durations = columns["duration"].to_pylist()
                metacounts["duration_zero_items"] += int(pc.sum(pc.equal(columns["duration"], 0)).as_py() or 0)
                metacounts["duration_255_items"] += int(pc.sum(pc.equal(columns["duration"], 255)).as_py() or 0)
                for identity, duration in zip(identities, durations):
                    seen.add(identity)
                    if identity in references:
                        matched.add(identity)
                        duration_lookup[identity] = duration
                        metacounts["referenced_duration_zero_items"] += int(duration == 0)
                        metacounts["referenced_duration_255_items"] += int(duration == 255)
            else:
                metacounts["age_outside_declared_18_70"] += int(pc.sum(pc.or_(pc.less(columns["age"], 18), pc.greater(columns["age"], 70))).as_py() or 0)
                for identity in identities:
                    seen.add(identity)
                    if identity in references:
                        matched.add(identity)
            rows += batch.num_rows
        require(seen.duplicates == 0, "Metadata primary keys are not unique: " + name)
        require(not any(metanulls.values()), "Metadata contains missing fields: " + name)
        require(rows == parquet.metadata.num_rows, "Metadata decoded row count differs")
        metadata[name] = {"rows": rows, "unique_primary_keys": seen.count, "duplicate_primary_keys": seen.duplicates,
                          "referenced_ids": references.count, "matched_ids": matched.count,
                          "missing_referenced_ids": references.count - matched.count,
                          "null_counts": dict(metanulls), "ranges": metaranges, "counts": dict(metacounts)}

    joined = Counter({name: 0 for name in ("rows", "missing_duration_rows", "zero_duration_rows",
        "positive_duration_rows", "watch_exceeds_duration_rows", "duration_255_rows")})
    for entry in files[:27]:
        parquet = pq.ParquetFile(source_root / entry["path"], page_checksum_verification=True)
        for batch in parquet.iter_batches(batch_size=65536, columns=["item_id", "timespent"]):
            for item, seconds in zip(batch.column(0).to_pylist(), batch.column(1).to_pylist()):
                duration = duration_lookup.get(item)
                joined["rows"] += 1
                if duration is None:
                    joined["missing_duration_rows"] += 1
                elif duration == 0:
                    joined["zero_duration_rows"] += 1
                else:
                    joined["positive_duration_rows"] += 1
                    joined["watch_exceeds_duration_rows"] += int(seconds > duration)
                    joined["duration_255_rows"] += int(duration == 255)
    require(joined["rows"] == pairs, "Joined audit skipped interaction rows")
    # Full rehash detects a source change during the entire scan, not only while
    # its first hash was being computed. Original bytes are never rewritten.
    for entry in files:
        path = source_root / entry["path"]
        stat = path.stat()
        require((stat.st_size, stat.st_mtime_ns) == signatures[entry["path"]] and file_hash(path) == entry["sha256"],
                "Source changed during verification: " + entry["path"])
    issues = []
    if duplicate_pairs:
        issues.append("Repeated user-item pairs contradict the dataset card's uniqueness description; preserve rows and investigate.")
    if any(value["missing_referenced_ids"] for value in metadata.values()):
        issues.append("Some interaction identities lack metadata; import must retain explicit missingness or quarantine with counts.")
    if joined["zero_duration_rows"]:
        issues.append("Zero-duration interactions cannot produce a completion ratio; do not divide by zero or silently drop rows.")
    return {"files": files, "total_bytes": sum(entry["bytes"] for entry in files),
            "interactions": {"rows": pairs, "unique_users": users.count, "unique_items": items.count,
                "train_users": train_users.count, "train_items": train_items.count,
                "unique_user_item_pairs": pairs - duplicate_pairs, "duplicate_pair_rows": duplicate_pairs,
                "counts": dict(counts), "ranges": ranges, "null_counts": dict(nulls),
                "feedback": {name: {"positive": positives[name], "known": known[name], "unknown": pairs - known[name]} for name in BOOL_FIELDS}},
            "metadata": metadata, "joined_duration": dict(joined), "source_bytes_unchanged": True, "issues": issues}


def validate_output(output, source_root):
    output = Path(output).resolve()
    source_root = Path(source_root).resolve()
    require(output.suffix.lower() == ".json" and not output.is_relative_to(source_root), "Report must be JSON outside the source directory")
    require(output.is_relative_to((ROOT / "docs").resolve()) or output.is_relative_to((ROOT / ".runtime/vk-reports").resolve()),
            "Report must be under docs or .runtime/vk-reports")
    baseline = ROOT / "docs/release-baseline.json"
    protected = {baseline.resolve(), Path(__file__).resolve()}
    if baseline.exists():
        document = json.loads(baseline.read_text(encoding="utf8"))
        protected.update((ROOT / entry["path"]).resolve() for entry in document["files"])
    require(output not in protected, "Report would overwrite a pinned input")
    return output


def verify(source_root, *, catalog=None, expected_rows=4_044_900):
    import pyarrow
    started = time.perf_counter()
    result = inspect_source(source_root, catalog=catalog, expected_rows=expected_rows)
    return {"schema": "pulselens-vk-source-verification-v1", "status": "passed" if catalog else "passed_local_only",
            "checked_at": datetime.now(timezone.utc).isoformat(), "repository": REPOSITORY, "subset": SUBSET,
            "source_root": str(Path(source_root).resolve()), "official_bytes_verified": catalog is not None,
            "official": catalog, **result, "seconds": round(time.perf_counter() - started, 3),
            "runtime": {"python": sys.version.split()[0], "pyarrow": pyarrow.__version__, "batch_rows": 65536,
                        "per_identity_bitmap_max_bytes": 128 * 1024 * 1024, "pair_index": "temporary SQLite exact primary key"},
            "verifier_sha256": file_hash(Path(__file__)), "source_content_fingerprint": hashlib.sha256(
                json.dumps([{key: item[key] for key in ("path", "bytes", "sha256")} for item in result["files"]],
                           sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
            "limitations": ["Official byte equality does not certify unbiased feedback or independently observed platform truth.",
                "No exact timestamps are provided; only official week/file/row ordering can be preserved.",
                "255-second uint8 boundary is reported; it is not automatically interpreted as an exact uncensored duration.",
                "No application database, model fitting, recommendation inference or source file modification was performed."]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=ROOT / ".runtime/vk-reports/latest-source.json")
    parser.add_argument("--revision", help="official 40-character repository commit; defaults to resolved main")
    parser.add_argument("--offline", action="store_true", help="local structural/content audit only; never claim upstream SHA equality")
    args = parser.parse_args(argv)
    try:
        output = validate_output(args.output, args.source_root)
        catalog = None if args.offline else official_catalog(args.revision)
        result = verify(args.source_root, catalog=catalog)
    except Exception as error:
        print("VK source verification failed (" + type(error).__name__ + "): " + str(error), file=sys.stderr)
        return 1
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name("." + output.name + "-" + uuid.uuid4().hex + ".tmp")
    try:
        with temporary.open("x", encoding="utf8") as stream:
            json.dump(result, stream, ensure_ascii=False, indent=2)
        os.replace(temporary, output)
    finally:
        temporary.unlink(missing_ok=True)
    print(json.dumps({"status": result["status"], "files": len(result["files"]),
                      "interaction_rows": result["interactions"]["rows"], "official_bytes_verified": result["official_bytes_verified"],
                      "issues": result["issues"], "output": str(output)}, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
