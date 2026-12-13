"""Identify and verify the local UI without changing the archived release."""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VERSION = json.loads((ROOT / "frontend/package.json").read_bytes())["version"]


def digest(root, files):
    h = hashlib.sha256()
    for path in sorted(files):
        if path.is_file():
            h.update(path.relative_to(root).as_posix().encode() + b"\0")
            h.update(hashlib.sha256(path.read_bytes()).digest())
    return h.hexdigest()


def source_id(root):
    ui = root / "frontend"
    files = [ui / name for name in ("index.html", "package.json", "package-lock.json", "vite.config.js")]
    for directory in ("src", "public"):
        files.extend((ui / directory).rglob("*"))
    return digest(ui, files)


def active(root, source):
    cache = (root / ".runtime/ui").resolve()
    try:
        ref = json.loads((cache / "current.json").read_bytes())
        dist = (cache / ref["directory"]).resolve()
        if (ref["source"] == source and dist.parent == cache and dist.name.startswith("app-")
                and (dist / "index.html").is_file() and digest(dist, dist.rglob("*")) == ref["assets"]):
            return dist, ref["assets"]
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return None, ""


def build(root, source):
    npm = shutil.which("npm.cmd") or shutil.which("npm")
    if not npm or not (root / "frontend/node_modules/vite").exists():
        raise RuntimeError("UI dependencies missing. Install Node.js and run setup.cmd.")
    cache = root / ".runtime/ui"
    cache.mkdir(exist_ok=True, parents=True)
    dist = Path(tempfile.mkdtemp(prefix="app-", dir=cache))
    subprocess.run([npm, "--prefix", "frontend", "run", "build", "--", "--outDir", str(dist)],
                   cwd=root, stdout=sys.stderr, check=True)
    if not (dist / "index.html").is_file() or source_id(root) != source:
        raise RuntimeError("Build incomplete or sources changed. Retry start.cmd.")
    assets = digest(dist, dist.rglob("*"))
    pointer = dist.with_suffix(".json")
    pointer.write_text(json.dumps(dict(directory=dist.name, source=source, assets=assets)), encoding="utf8")
    pointer.replace(cache / "current.json")
    return dist, assets


def identify(root=ROOT, *, ensure=False):
    source = source_id(root)
    dist, assets = active(root, source)
    if ensure and not dist:
        dist, assets = build(root, source)
    api = digest(root, (root / "backend/app").rglob("*.py"))
    # A rebuilt directory can have identical bytes. A running service still
    # holds the old (possibly damaged) mount and must be restarted.
    mount = dist.name if dist else ""
    identity = hashlib.sha256((api + source + assets + mount).encode()).hexdigest()[:20]
    return dist, {"version": VERSION, "build_id": identity, "ui_ready": bool(dist)}


if __name__ == "__main__":
    print(json.dumps(identify(ensure=True)[1]))
