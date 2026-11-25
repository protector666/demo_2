"""Execute one preregistered content baseline without writing online SQL."""
import json
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    from app.content_benchmark import current_snapshot, execute
    frame, dataset, path = current_snapshot()
    manifest = execute(frame, dataset, path, progress=lambda value: print(json.dumps(value), flush=True))
    print(json.dumps({"status": manifest["status"], "version": manifest["version"], "results": manifest["results"]}), flush=True)
