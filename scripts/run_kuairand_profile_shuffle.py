"""Reproduce the frozen KuaiRand benchmark and publish a matched profile-shuffle control."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app import kuairand_shuffle


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", help="父实验的冻结版本 kr1-…")
    args = parser.parse_args()
    try:
        result = kuairand_shuffle.execute(args.version)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, f"快手偏好打乱对照未完成：{error}\n")
    print(json.dumps({"control_sha256": result["control_sha256"], **result["summary"]}, ensure_ascii=False))
