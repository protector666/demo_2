"""Publish the fixed KuaiRand randomized-exposure benchmark from the active SQLite snapshot."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    from app.kuairand_benchmark import current_snapshot, execute

    try:
        result = execute(*current_snapshot())
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, f"快手评估未完成：{error}\n")
    print(json.dumps({key: result[key] for key in ("version", "counts", "models", "paired")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
