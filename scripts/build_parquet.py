"""Build the immutable full-source analysis layer without online imports."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.parquet_build import build


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chunk-rows", type=int, default=10000)
    parser.add_argument("--max-records", type=int, default=5000000)
    args = parser.parse_args()
    last = {"phase": None, "mark": -1}
    def progress(value):
        (ROOT / ".runtime/parquet-build-progress.json").write_text(json.dumps(value), encoding="utf-8")
        mark = value.get("processed_expanded", value.get("rows", 0)) // 100000
        if value["phase"] != last["phase"] or mark != last["mark"]:
            print(json.dumps(value), flush=True)
            last.update(phase=value["phase"], mark=mark)
    result = build(chunk_rows=args.chunk_rows, max_records=args.max_records, progress=progress)
    print(json.dumps({"status": result["status"], "version": result["version"], "counts": result["counts"]}), flush=True)


if __name__ == "__main__":
    main()
