"""Read-only replay of a PulseLens exploration JSON against an explicit snapshot."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app import exploration


def verify(report_path, snapshot_dir):
    report = json.loads(Path(report_path).read_text(encoding="utf-8"))
    base = Path(snapshot_dir)
    manifest = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
    if manifest["dataset_id"] != "shortvideo" or report.get("rules", {}).get("schema") != exploration.SCHEMA:
        raise ValueError("数据源或协议不匹配。")
    with (base / "data.csv").open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if manifest["snapshot_sha256"] != digest or report["source"]["snapshot_sha256"] != digest:
            raise ValueError("快照与清单、报告指纹不符。")
        stream.seek(0)
        frame = pd.read_csv(stream, dtype=str, keep_default_na=False, usecols=exploration.FIELDS,
                            nrows=exploration.MAX_EVENTS + 1)
    if len(frame) != manifest["rows"]:
        raise ValueError("快照行数与清单不符。")
    expected = {"available": True, **exploration.study(frame, manifest["version"], digest)}
    # JSON arrays replace tuples and the browser may serialize 1.0 as 1.
    if json.loads(json.dumps(expected, allow_nan=False)) != report:
        raise ValueError("报告与重新评估的结果不一致。")
    return {"fingerprint": expected["fingerprint"], "windows": len(expected["windows"]),
            "runs": sum(len(c["models"]) for w in expected["windows"] for c in w["cells"])}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="使用本地版本目录复算冷启动与长尾报告")
    parser.add_argument("report", type=Path)
    parser.add_argument("snapshot", type=Path, help="包含 manifest.json 和 data.csv 的快照目录")
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.report, args.snapshot)))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.error(str(exc))
