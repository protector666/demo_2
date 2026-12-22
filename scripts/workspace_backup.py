"""Offline SQLite + artifact backup. Stop all writers first. Never restores in place."""
import argparse
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import sys


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app import artifact_paths

if __package__:
    from .verify_acceptance import TABLES, canonical, connect_readonly, require, sha256
else:
    from verify_acceptance import TABLES, canonical, connect_readonly, require, sha256

SCHEMA = "pulselens-workspace-v1"
DATABASE = "pulselens.db"
TAXONOMY = "categories_cn_en.csv"
CATALOG = Path(__file__).resolve().parents[1] / "docs/gemini-source-catalog.json"
FOLDERS = ("versions", "experiments", "studies", "report-receipts", "analysis",
           "content-benchmarks", "kuairand-benchmarks", "kuairand-controls")
CONFIG_ROOTS = ("VERSION", "EXPERIMENT", "STUDY", "REPORT", "ANALYSIS", "CONTENT", "KUAIRAND_BENCHMARK")
# Exactly the nine pre-receipt records of the frozen 1.31.0 release, including column order.
LEGACY_REPORTS = "9e933e52812b03ed234913f62c2a686590d5ffd8a2c82fe0db2107f56e6108c6"


def regular(path):
    info = path.lstat()
    require(not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0)
            & stat.FILE_ATTRIBUTE_REPARSE_POINT, "Linked paths are not supported.")
    require(stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode), "Unexpected special file.")
    return info


def inventory(root, *, package=False):
    regular(root)
    result = {}

    def visit(path):
        info = regular(path)
        if stat.S_ISDIR(info.st_mode):
            for item in path.iterdir():
                visit(item)
        else:
            result[path.relative_to(root).as_posix()] = (info.st_size, info.st_mtime_ns, info.st_ino)

    for entry in root.iterdir():
        if entry.name in FOLDERS:
            require(stat.S_ISDIR(regular(entry).st_mode), "Expected an artifact directory.")
            visit(entry)
        elif entry.name in (DATABASE, TAXONOMY):
            require(stat.S_ISREG(regular(entry).st_mode), "Expected a regular data file.")
            visit(entry)
        elif package:
            raise ValueError("Unexpected entry in backup data.")
    require(DATABASE in result, "Missing pulselens.db.")
    return result


def file_hashes(root, entries):
    return {name: dict(bytes=stamp[0], sha256=sha256(root / name)) for name, stamp in entries.items()}


def inspect_data(root, files):
    """Validate database references against an inventory derived from real files only."""
    def checked(name, digest=None):
        require(name in files, "Missing referenced artifact: " + name)
        if digest is not None:
            require(files[name]["sha256"] == digest, "Artifact fingerprint mismatch: " + name)
        return json.loads((root / name).read_bytes())

    def check_children(folder, manifest):
        for child in manifest.get("files", []):
            name = folder + "/" + child["name"]
            require(files.get(name) == dict(bytes=child["bytes"], sha256=child["sha256"]),
                    "Model or study file mismatch: " + name)

    with connect_readonly(root / DATABASE) as db:
        require(db.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "SQLite integrity failure.")
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        require(tables - {"sqlite_sequence", "sqlite_stat1", "sqlite_stat4"} == set(TABLES),
                "Expected the seven PulseLens tables.")
        counts = {name: db.execute(f"SELECT count(*) FROM {name}").fetchone()[0] for name in TABLES}
        require(not db.execute("SELECT 1 FROM experiment_job WHERE status IN ('queued','running','cancelling')").fetchone(),
                "Finish running jobs before backup.")
        versions = set()
        for row in db.execute("SELECT dataset_id, version, manifest FROM dataset_version"):
            dataset, version, raw = row
            manifest = json.loads(raw)
            folder = f"versions/{dataset}/{version}"
            require(checked(folder + "/manifest.json") == manifest and
                    manifest["dataset_id"] == dataset and manifest["version"] == version,
                    "Snapshot manifest differs from database.")
            require(files.get(folder + "/data.csv", {}).get("sha256") == manifest["snapshot_sha256"],
                    "Snapshot missing or changed: " + folder)
            versions.add((dataset, version))
        observed = dict(db.execute("SELECT dataset_id,count(*) FROM behavior_log GROUP BY dataset_id"))
        for dataset, status, version, rows in db.execute("SELECT id,status,version,rows FROM dataset_info"):
            require(observed.pop(dataset, 0) == rows, "Active dataset row count differs.")
            if status == "ready":
                require((dataset, version) in versions, "Active dataset has no registered snapshot.")
        require(not observed, "Logs reference an unknown dataset.")
        models = 0
        for key, config in db.execute("SELECT id,config FROM model_experiment"):
            artifact = json.loads(config).get("artifact")
            if artifact is None:
                continue
            folder = "experiments/" + key
            package = checked(folder + "/artifact.json", artifact["sha256"])
            require(package["experiment"]["id"] == key, "Experiment ID mismatch.")
            check_children(folder, package)
            models += 1
        for key, digest in db.execute("SELECT id,manifest_sha256 FROM research_study"):
            folder = "studies/" + key
            study = checked(folder + "/study.json", digest)
            require(study["id"] == key, "Study ID mismatch.")
            check_children(folder, study)
        records = db.execute("SELECT * FROM report_record ORDER BY id")
        missing = hashlib.sha256(canonical([item[0] for item in records.description]) + b"\n")
        receipts = 0
        for row in records:
            name = "report-receipts/" + row["id"] + ".json"
            if name not in files:
                missing.update(canonical(list(row)) + b"\n")
                continue
            receipt = checked(name)
            require(files[name]["sha256"][:32] == row["id"] and receipt["schema"] == 1 and
                    receipt["record"] == {k: row[k] for k in row.keys() if k != "id"},
                    "Report receipt mismatch.")
            receipts += 1
        require(receipts == counts["report_record"] or missing.hexdigest() == LEGACY_REPORTS,
                "Missing report receipts outside the frozen legacy set.")
    reports = 0
    for name, info in files.items():
        if name.startswith("report-receipts/analysis-v1/"):
            report = checked(name)
            dataset = report["analysis"]["source"]["dataset_id"]
            require(report["schema"] == 1 and name == f"report-receipts/analysis-v1/{dataset}/{info['sha256']}.json",
                    "Saved analysis fingerprint mismatch.")
            reports += 1
    extras = {}
    if TAXONOMY in files:
        expected = json.loads(CATALOG.read_bytes())["inputs"]["categories"]["sha256"]
        require(files[TAXONOMY]["sha256"] == expected, "Category dictionary differs from the audited catalog.")
        extras["category_sha256"] = expected
    return dict(tables=counts, snapshots=len(versions), verified_experiments=models,
                experiments_without_artifacts=counts["model_experiment"] - models, receipts=receipts,
                legacy_reports=counts["report_record"] - receipts, analyses=reports, **extras)


@contextmanager
def new_directory(source, output):
    require(not os.path.lexists(output), "Destination must not exist.")
    require(not output.resolve().is_relative_to(source.resolve()), "Destination is inside the source.")
    output.parent.mkdir(parents=True, exist_ok=True)
    # Publish a direct sibling so Windows inherits the destination parent's ACL.
    parent = output.parent.resolve()
    staged = artifact_paths.staging_directory(parent, ".workspace-")
    try:
        yield staged
        require(not os.path.lexists(output), "Destination already exists.")
        staged.rename(output)
    except BaseException:
        if staged.resolve().parent == parent:
            shutil.rmtree(staged, ignore_errors=True)
        raise


def copy_files(source, target, names):
    for name in names:
        dst = target / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source / name, dst)


def create(source, output, category_file=None):
    before = inventory(source)
    with new_directory(source, output) as staging:
        data = staging / "data"
        data.mkdir()
        uri = (source / DATABASE).resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            version = db.execute("PRAGMA data_version").fetchone()[0]
            with closing(sqlite3.connect(data / DATABASE)) as dest:
                db.backup(dest)
            others = {k: v for k, v in before.items() if k != DATABASE}
            copy_files(source, data, others)
            if category_file is not None:
                require(stat.S_ISREG(regular(category_file).st_mode), "Expected a category dictionary file.")
                if TAXONOMY in others:
                    require(sha256(category_file) == sha256(data / TAXONOMY), "Conflicting category dictionaries.")
                else:
                    shutil.copy2(category_file, data / TAXONOMY)
            files = file_hashes(data, inventory(data, package=True))
            require(all(files[name] == info for name, info in file_hashes(source, others).items()),
                    "Artifact changed during backup.")
            summary = inspect_data(data, files)
            require(before == inventory(source) and version == db.execute("PRAGMA data_version").fetchone()[0],
                    "Source changed during backup. Stop writers and retry.")
        # Gemini and Parquet freshness checks use original nanosecond mtimes as well as size.
        # Record them separately so even transport that resets timestamps can be recovered.
        modified = {name: stamp[1] for name, stamp in others.items()}
        if category_file is not None and TAXONOMY not in modified:
            modified[TAXONOMY] = category_file.stat().st_mtime_ns
        manifest = dict(schema=SCHEMA, created_at=datetime.now(timezone.utc).isoformat(),
                        files=files, modified_ns=modified, summary=summary)
        path = staging / "manifest.json"
        path.write_bytes(canonical(manifest))
        digest = sha256(path)
    return dict(sha256=digest, files=len(files), **summary)


def verify(bundle, expected, output=None):
    regular(bundle)
    path = bundle / "manifest.json"
    regular(path)
    require(bool(re.fullmatch("[a-f0-9]{64}", expected)), "Invalid manifest SHA-256.")
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == expected, "Wrong backup manifest SHA-256.")
    manifest = json.loads(raw)
    require(manifest["schema"] == SCHEMA, "Unknown backup schema.")
    data = bundle / "data"
    entries = inventory(data, package=True)
    require(set(entries) == set(manifest["files"]), "Backup file set changed.")
    modified = manifest["modified_ns"]
    require(set(modified) == set(entries) - {DATABASE}, "Incomplete artifact timestamps.")

    def confirm(root):
        files = file_hashes(root, inventory(root, package=True))
        require(files == manifest["files"], "Backup bytes differ from manifest.")
        require(inspect_data(root, files) == manifest["summary"], "Database reference check failed.")

    if output is None:
        confirm(data)
    else:
        with new_directory(bundle, output) as staging:
            copy_files(data, staging, entries)
            confirm(staging)
            for name in entries:
                if name != DATABASE:
                    path = staging / name
                    ns = modified[name]
                    if path.stat().st_mtime_ns != ns:
                        os.utime(path, ns=(path.stat().st_atime_ns, ns))
                    require(path.stat().st_mtime_ns == ns, "Target cannot preserve artifact timestamps.")
    return dict(sha256=expected, files=len(entries), **manifest["summary"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    backup = commands.add_parser("create")
    backup.add_argument("--data", type=Path, required=True)
    backup.add_argument("--output", type=Path, required=True)
    backup.add_argument("--category-file", type=Path, help="Include the audited Gemini category dictionary")
    for command in ("verify", "restore"):
        sub = commands.add_parser(command)
        sub.add_argument("--bundle", type=Path, required=True)
        sub.add_argument("--sha256", required=True)
        if command == "restore":
            sub.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "create":
            require(not any(os.getenv("PULSELENS_" + key + "_ROOT") for key in CONFIG_ROOTS),
                    "External artifact roots configured. Assemble the standard data layout first.")
            result = create(args.data, args.output, args.category_file)
        else:
            result = verify(args.bundle, args.sha256, getattr(args, "output", None))
        print(json.dumps(result, indent=2))
    except (ValueError, OSError, KeyError, TypeError, sqlite3.Error) as error:
        print("Workspace backup failed:", error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
