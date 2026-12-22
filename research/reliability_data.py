"""Prepare a disjoint ShortVideo cohort in a new research directory, without activating it."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app import evaluation, pipeline, storage
from app.ranking_diagnostics import require

PLAN = ROOT / "docs/reliability-plan.json"
PLAN_SHA = "4b59bdfa605e7cf3e23c011985aab8ea0cc7fff28c7ab2f2c829c50a9832e515"


def locked_plan():
    require(pipeline.sha256_file(PLAN) == PLAN_SHA, "预先锁定的实验方案已改变。")
    return json.loads(PLAN.read_bytes())


@contextmanager
def alternate_root(name, path):
    previous = os.environ.get(name)
    os.environ[name] = str(path.resolve())
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop(name)
        else:
            os.environ[name] = previous


def excluded_users(data, plan):
    result = set()
    for version, digest in plan["exclude_snapshots"].items():
        path = data / "versions/shortvideo" / version / "data.csv"
        require(pipeline.sha256_file(path) == digest, "历史快照与排除清单不符。")
        result.update(pd.read_csv(path, dtype=str, keep_default_na=False, usecols=["user_id"]).user_id)
    return result


def reserve(pool, excluded, sample):
    def order(user):
        return hashlib.sha256(f"{sample['seed']}:{user}".encode()).digest(), user
    ordered = sorted(set(pool.user_id) - excluded, key=order)
    require(len(ordered) >= sample["users"], "排除旧样本后用户不足，不能更换种子补样。")
    selected = ordered[:sample["users"]]
    return pool.loc[pool.user_id.isin(selected)].copy()


def membership(frame, excluded, sample):
    users = set(frame.user_id)
    require(users.isdisjoint(excluded) and len(users) == sample["users"], "留出样本人数不符或包含开发用户。")
    require(set(frame.dataset_id) == {"shortvideo"} and not frame.duplicated(pipeline.SORT_KEYS).any(),
            "快照包含其他来源或重复事件。")
    return dict(users=len(users), events=len(frame), excluded_users=len(excluded), overlap=0,
                excluded_sha256=evaluation.digest(sorted(excluded)), users_sha256=evaluation.digest(sorted(users)))


def prepare(data, recovery, output):
    plan = locked_plan()
    excluded = excluded_users(data, plan)
    source = json.loads((recovery / "manifest.json").read_bytes())
    require(source["recovered_sha256"] == plan["recovered_sha256"], "重建输入与方案不符。")
    sample = plan["sample"]
    output.mkdir(parents=True, exist_ok=False)
    # The normal importer verifies the full source digest, merges events across
    # chunks, and keeps entire user histories. The registry exists only in RAM.
    with alternate_root("PULSELENS_VERSION_ROOT", output / "pool"):
        engine = storage.make_engine("sqlite://")
        try:
            result = pipeline.import_recovered(engine, cohort_users=sample["pool"], seed=sample["seed"],
                                               snapshot_only=True, source_path=recovery / "recovered.csv",
                                               recovery_manifest=source)
        finally:
            engine.dispose()
        path = pipeline.snapshot_directory("shortvideo", result["version"]) / "data.csv"
        pool = pd.read_csv(path, dtype=str, keep_default_na=False)
    frame = reserve(pool, excluded, sample)
    audit = membership(frame, excluded, sample)
    target = output / "data.csv"
    frame.to_csv(target, index=False, lineterminator="\n", encoding="utf8", mode="x")
    receipt = dict(**audit, plan_sha256=PLAN_SHA, pool_sha256=pipeline.sha256_file(path),
                   snapshot_sha256=pipeline.sha256_file(target))
    (output / "receipt.json").write_text(json.dumps(receipt, indent=2), encoding="utf8")
    return receipt


def load_cohort(data, directory, plan):
    receipt = json.loads((directory / "receipt.json").read_bytes())
    path = directory / "data.csv"
    require(receipt["plan_sha256"] == PLAN_SHA and pipeline.sha256_file(path) == receipt["snapshot_sha256"],
            "独立样本与回执不匹配。")
    pool_path, = (directory / "pool/shortvideo").glob("*/data.csv")
    require(pipeline.sha256_file(pool_path) == receipt["pool_sha256"], "抽样池指纹不匹配。")
    excluded = excluded_users(data, plan)
    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    pool = pd.read_csv(pool_path, dtype=str, keep_default_na=False)
    expected = reserve(pool, excluded, plan["sample"]).reset_index(drop=True)
    audit = membership(frame, excluded, plan["sample"])
    require(frame.equals(expected) and all(receipt[k] == v for k, v in audit.items()), "留出用户或完整历史不符。")
    dataset = dict(id="shortvideo", version="holdout-" + receipt["snapshot_sha256"][:24],
                   snapshot_sha256=receipt["snapshot_sha256"],
                   quality=dict(source_quality=dict(status="reconstructed", upstream_verified=False,
                                                   recovered_sha256=plan["recovered_sha256"])))
    protocol = evaluation.prepare_protocol(frame, dataset, top_k=plan["top_k"])
    require(protocol.users["test"] and protocol.protocol["schema"] == plan["protocol"], "没有可评估用户或协议不符。")
    return protocol, receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--recovery", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(prepare(args.data, args.recovery, args.output)))
