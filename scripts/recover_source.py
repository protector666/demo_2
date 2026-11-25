"""Reconstruct a separate Gemini CSV artifact; the source is always read-only."""
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.source_recovery import RECIPE, recover_source, scan_physical_source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT.parent / "数据集" / "Gemini_job" / "interaction_filtered.csv")
    parser.add_argument("--output", type=Path, default=ROOT / "backend" / "data" / "versions" / "source-recovery")
    parser.add_argument("--recipe", choices=[RECIPE], required=True)
    parser.add_argument("--scan-only", action="store_true")
    parser.add_argument("--max-lines", type=int, default=100000)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    started = time.monotonic()
    try:
        if args.scan_only:
            result = scan_physical_source(args.source, args.max_lines)
        else:
            def progress(values):
                print(json.dumps({**values, "seconds": round(time.monotonic() - started, 1)}), flush=True)
            result = recover_source(args.source, args.output, recipe=args.recipe, progress=progress, overwrite=args.overwrite)
        print(json.dumps(result, ensure_ascii=True, indent=2), flush=True)
    except (ValueError, OSError) as error:
        parser.exit(2, f"Recovery stopped: {error}\n")


if __name__ == "__main__":
    main()
