"""Prepare three independent chronological samples without registering or activating them."""
import argparse
import gc
import hashlib
import json
from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from app import evaluation, pipeline
from app.ranking_diagnostics import require
from research.reliability_data import excluded_users

PLAN_SHA = "b869de511600ab577d10ee0933a1b27b0549e65bb42f12fd98d79063efe80ca5"


def locked_plan():
    path = ROOT / "docs/window-plan.json"
    require(pipeline.sha256_file(path) == PLAN_SHA, "跨窗验证方案指纹不符。")
    return json.loads(path.read_bytes())


def assign(users, exclude, plan):
    size, seed = (plan["sample"][key] for key in ("per_window", "seed"))
    dates = plan["dates"]
    def key(u):
        return hashlib.sha256(f"{seed}:{u}".encode()).digest(), u
    eligible = sorted(set(users) - exclude, key=key)
    require(len(eligible) >= len(dates) * size, "独立样本不足，停止抽样。")
    return {day: set(eligible[i::len(dates)][:size]) for i, day in enumerate(dates)}


def selection(data, previous, recovery, plan):
    path = recovery / "recovered.csv"
    manifest = json.loads((recovery / "manifest.json").read_bytes())
    require(manifest["status"] == "completed" and
            pipeline.sha256_file(path) == manifest["recovered_sha256"] == plan["recovered_sha256"],
            "重建来源指纹不符。")
    earlier = excluded_users(data, plan)
    pool, = (previous / "pool/shortvideo").glob("*/data.csv")
    require(pipeline.sha256_file(pool) == plan["excluded_pool_sha256"], "第十六阶段抽样池指纹不符。")
    prior = set(pd.read_csv(pool, dtype=str, keep_default_na=False, usecols=["user_id"]).user_id)
    exclude = earlier | prior
    users = set()
    for chunk in pd.read_csv(path, dtype=str, usecols=["user_id"], chunksize=50000):
        users.update(chunk.user_id.dropna().str.strip())
    groups = assign(users, exclude, plan)
    selected = set.union(*groups.values())
    require(len(selected) == len(groups)*plan["sample"]["per_window"] and not selected & exclude, "用户交叉。")
    audit = dict(plan_sha256=PLAN_SHA, source_users=len(users), earlier=len(earlier), prior_pool=len(prior),
                 excluded=len(exclude), eligible=len(users-exclude), excluded_sha256=evaluation.digest(sorted(exclude)),
                 selected=len(selected), selected_sha256=evaluation.digest(sorted(selected)), overlap=0)
    return groups, audit


def prepare(data, previous, recovery, output):
    plan = locked_plan()
    output.mkdir(parents=True, exist_ok=False)
    groups, audit = selection(data, previous, recovery, plan)
    print("selection", audit, flush=True)
    snapshots = {}
    for day, group in groups.items():
        frame, quality, _ = pipeline.merge_recovered_cohort(recovery / "recovered.csv", group, 10000, 200000, True)
        require(set(frame.user_id) == group, "清洗后用户缺失，禁止换样。")
        path = output / (day + ".csv")
        with path.open("x", encoding="utf8", newline="") as out:
            for i in range(0, len(frame), pipeline.SNAPSHOT_BATCH):
                chunk = pipeline.csv_frame(frame.iloc[i:i + pipeline.SNAPSHOT_BATCH], ordered=True)
                chunk.to_csv(out, index=False, header=i == 0, lineterminator="\n", float_format="%.17g")
        snapshots[day] = dict(users=len(group), events=len(frame), users_sha256=evaluation.digest(sorted(group)),
                              snapshot_sha256=pipeline.sha256_file(path), quarantined=quality["quarantine_events"])
        print(day, snapshots[day], flush=True)
        del frame, chunk
        gc.collect()
    require(pipeline.sha256_file(recovery / "recovered.csv") == plan["recovered_sha256"], "读取期间源文件改变。")
    receipt = dict(**audit, snapshots=snapshots)
    (output / "receipt.json").write_text(json.dumps(receipt, indent=2), encoding="utf8")


def load_frame(folder, day, group, record):
    path = folder / (day + ".csv")
    require(pipeline.sha256_file(path) == record["snapshot_sha256"], "跨窗样本文件改变。")
    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    require(len(frame) == record["events"] and set(frame.dataset_id) == {"shortvideo"}
            and set(frame.user_id) == group and len(group) == record["users"]
            and evaluation.digest(sorted(group)) == record["users_sha256"], "日期或留出用户错配。")
    frame["event_time"] = pd.to_numeric(frame.event_time, errors="raise")
    require(not frame.duplicated(pipeline.SORT_KEYS).any(), "存在重复曝光。")
    return frame


def inputs():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("data", "previous", "recovery"):
        parser.add_argument("--" + name, type=Path, required=True)
    return parser


if __name__ == "__main__":
    parser = inputs()
    parser.add_argument("--output", type=Path, required=True)
    prepare(**vars(parser.parse_args()))
