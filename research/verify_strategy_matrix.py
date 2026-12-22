"""Replay a browser export against local snapshot files and SQLite experiment receipts."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app import experiment_artifacts, pipeline, ranking_diagnostics, ranking_matrix
from app.ranking_diagnostics import require


DIRECTIONS = dict(ndcg=1, recall=1, precision=1, coverage=1, diversity=1, seconds=-1)


def frontier(rows, keys, same_environment):
    """Independently replay the browser's dominance test in oriented coordinates."""
    require(keys and keys[0] in ranking_diagnostics.ACCURACY and len(keys) == len(set(keys))
            and set(keys[1:]) <= {"coverage", "diversity", "seconds"}, "目标组合无效。")
    vectors = {r["id"]: [DIRECTIONS[k] * r[k] for k in keys] for r in rows
               if all(r[k] is not None for k in keys) and ("seconds" not in keys or same_environment)}
    enough = len(keys) >= 2 and len(vectors) >= 2
    results = []
    for row in rows:
        key = row["id"]
        by = []
        if key not in vectors:
            status = "missing"
        elif not enough:
            status = "insufficient"
        else:
            target = vectors[key]
            by = [i for i, point in vectors.items() if point != target
                  and all(a >= b for a, b in zip(point, target, strict=True))]
            status = "dominated" if by else "front"
        results.append(dict(id=key, status=status, by=by))
    return dict(keys=keys, enough=enough, eligible=len(vectors),
                front=sum(r["status"] == "front" for r in results), results=results)


def verify(report, database):
    ids = report["experiment_ids"]
    require(report["schema"] == "pulselens-matrix-v1" and report["dataset_id"] == "shortvideo"
            and 1 <= len(ids) <= 64 and len(ids) == len(set(ids))
            and ids[0] == report["baseline"] and report["comparison"] in [None, *ids[1:]], "来源或对照无效。")
    version = report["version"]
    manifest = json.loads((pipeline.snapshot_directory("shortvideo", version) / "manifest.json").read_bytes())
    require(manifest["dataset_id"] == "shortvideo" and manifest["version"] == version, "快照版本无效。")
    dataset = {**manifest, "id": "shortvideo"}
    packages = []
    with closing(sqlite3.connect(Path(database).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for key, receipt in zip(ids, report["evidence"], strict=True):
            record = db.execute("SELECT config FROM model_experiment WHERE id=? AND dataset_id='shortvideo' "
                                "AND status='completed'", (key,)).fetchone()
            require(record, "缺少已完成的实验。")
            config = json.loads(record[0])
            digest = config.pop("artifact")["sha256"]
            require(receipt == dict(id=key, sha256=digest), "导出凭证与数据库不一致。")
            package = experiment_artifacts.load_artifact(key, digest)
            require(package["experiment"]["config"] == config and package["experiment"]["dataset_id"] == "shortvideo"
                    and config["dataset_version"] == version and config["snapshot_sha256"] == dataset["snapshot_sha256"]
                    and config["seed"] == report["seed"], "配置、版本或种子不一致。")
            packages.append(package)
    ref = ranking_diagnostics.SnapshotReader().load(dataset, packages[0]["experiment"]["config"])
    models = [ranking_diagnostics.verified_rows(ref.plan, package) for package in packages]
    expected = ranking_matrix.matrix(ref, models, packages)
    expected.update(fingerprint=ref.plan.fingerprint, top_k=ref.plan.protocol["top_k"], directions=DIRECTIONS)
    expected["frontier"] = frontier(expected["rows"], report["objectives"], expected["same_environment"])
    for key, value in expected.items():
        require(report[key] == value, f"复算不一致，字段 {key}")
    return dict(fingerprint=ref.plan.fingerprint, seed=report["seed"], users=expected["users"],
                experiments=len(ids), front=expected["frontier"]["front"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="核验策略矩阵数值和帕累托关系，需已保存的 SQLite 实验及配套文件")
    parser.add_argument("report", type=Path)
    parser.add_argument("--data", type=Path, default=Path("backend/data"))
    args = parser.parse_args()
    os.environ["PULSELENS_EXPERIMENT_ROOT"] = str(args.data / "experiments")
    os.environ["PULSELENS_VERSION_ROOT"] = str(args.data / "versions")
    try:
        print(json.dumps(verify(json.loads(args.report.read_bytes()), args.data / "pulselens.db")))
    except (OSError, sqlite3.Error, KeyError, ValueError, TypeError, AttributeError, IndexError) as exc:
        parser.error(str(exc))
