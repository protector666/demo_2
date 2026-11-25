"""Build a new read-only Gemini bundle audit; refuses to overwrite an existing report."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app import gemini_source, pipeline


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New JSON evidence file")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Output already exists; use a new filename and review changes before publication.")
    audit = gemini_source.build_audit(gemini_source.SOURCE_ROOT, pipeline.version_root() / "source-recovery")
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(audit, stream, ensure_ascii=False, indent=2, allow_nan=False)
    print(json.dumps({"output": str(args.output), "taxonomy": audit["taxonomy"]["counts"],
        "conflicts": len(audit["taxonomy"]["conflicts"]), "undocumented": audit["dictionary"]["undocumented_columns"]}))


if __name__ == "__main__":
    main()
