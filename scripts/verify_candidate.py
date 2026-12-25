"""Check the reviewed 1.32.0-rc.1 snapshot without replacing the released UI or inventory."""
import argparse
import json
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app import workbench
from scripts import verify_acceptance as checks


def inventory(baseline, lock):
    checks.require(checks.sha256(baseline) == lock["candidate_of_sha256"], "release baseline differs")
    checks.require(lock["version"] == workbench.VERSION, "candidate version differs")
    manifest = json.loads(baseline.read_bytes())
    rows = {row["path"]: row for row in manifest["files"]}
    for name in lock["retired"]:
        checks.require(name.startswith("frontend/dist/assets/") and name in rows, "unexpected retirement")
        del rows[name]
    for name, (size, digest) in lock["changes"].items():
        checks.require(not name.startswith("backend/data/"), "cannot change pinned data")
        rows[name] = dict(path=name, bytes=size, sha256=digest)
    for field in ("version", "purpose", "candidate_of_sha256", "candidate_date"):
        manifest[field] = lock[field]
    manifest["files"] = [rows[name] for name in sorted(rows)]
    return manifest


def stage(root, data, ui, target, manifest):
    # Only the isolated workbench build can stand in for the archived frontend/dist.
    sources = {"backend/data/": data, "frontend/dist/": ui}
    for row in manifest["files"]:
        name = row["path"]
        destination = checks.contained(target, name)
        source = next((checks.contained(base, name[len(prefix):]) for prefix, base in sources.items()
                       if name.startswith(prefix)), None)
        if source is None:
            source = checks.contained(root, name)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)


def verify(data, base_url):
    lock = json.loads((ROOT / "docs/candidate-lock.json").read_bytes())
    manifest = inventory(ROOT / "docs/release-baseline.json", lock)
    ui, assets = workbench.active(ROOT, workbench.source_id(ROOT))
    checks.require(ui and assets == lock["assets"], "candidate UI missing or changed; run backend/app/workbench.py")
    with tempfile.TemporaryDirectory(dir=ROOT / ".runtime", prefix="candidate-") as tmp:
        target = Path(tmp)
        stage(ROOT, data, ui, target, manifest)
        path = target / "manifest.json"
        path.write_bytes(json.dumps(manifest, ensure_ascii=False, indent=2).encode())
        checks.require(checks.sha256(path) == lock["manifest_sha256"], "candidate manifest differs")
        return checks.run(target, path, data / "pulselens.db", base_url)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True, help="Restored backend/data directory")
    parser.add_argument("--base-url", help="Also check the running loopback workbench")
    args = parser.parse_args()
    try:
        result = verify(args.data, args.base_url)
    except (ValueError, OSError, KeyError, TypeError, sqlite3.Error) as exc:
        print("Candidate check failed:", exc, file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(result["status"] != "passed")


if __name__ == "__main__":
    sys.exit(main())
