"""Rank a user's observed random exposures using models fit on earlier standard logs."""
import hashlib
import io
import json
import math
import os
import platform
import re
import sqlite3
import zipfile
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from . import artifact_paths, evaluation, kuairand_ingestion as kuai, pipeline, storage

SCHEMA = "kuairand-random-ranking-v1"
K = 10
PRIOR = 20
SAMPLES = 1000
CUTOFF_DAY = "2022-04-22"
CUTOFF_MS = int(datetime.fromisoformat(CUTOFF_DAY + "T00:00:00+08:00").timestamp()) * 1000
VERSION_PATTERN = r"kr1-[0-9a-f]{24}"
MODEL_LABELS = {"item_rate": "平滑视频有效观看率", "category_affinity": "分类偏好加权"}
SOURCES = {path.name: path.read_bytes() for path in
           (Path(__file__), Path(evaluation.__file__), Path(pipeline.__file__), Path(kuai.__file__))}
MEMBERS = {"recipe.json", "candidates.json", "rankings.json", *("source-" + name for name in SOURCES)}


def root():
    return Path(os.getenv("PULSELENS_KUAIRAND_BENCHMARK_ROOT", str(storage.DATA / "kuairand-benchmarks")))


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False).encode("utf-8")


def current_snapshot():
    uri = (storage.DATA / "pulselens.db").resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        row = conn.execute("SELECT version, status FROM dataset_info WHERE id=?", (kuai.DATASET_ID,)).fetchone()
        if not row or row[1] != "ready":
            raise ValueError("快手数据尚未导入默认 SQLite 工作台。")
        record = conn.execute("SELECT manifest FROM dataset_version WHERE dataset_id=? AND version=?",
                              (kuai.DATASET_ID, row[0])).fetchone()
    if not record:
        raise ValueError("快手版本缺少登记的快照。")
    dataset = json.loads(record[0])
    path = pipeline.snapshot_directory(kuai.DATASET_ID, row[0]) / "data.csv"
    return dataset, path


def observations(frame):
    if frame.empty or len(frame) > 200000 or not frame.dataset_id.eq(kuai.DATASET_ID).all():
        raise ValueError("评估需要独立的快手版本，观测范围为 1 至 200,000 行。")
    work = frame[["user_id", "video_id", "category", "watch_time"]].copy()
    if (any(work[column].isna().any() or work[column].eq("").any() for column in ("user_id", "video_id"))
            or not np.isfinite(work.watch_time).all() or work.watch_time.lt(0).any()):
        raise ValueError("快手标识或观看时长非法。")
    coordinates = []
    for timestamp, locators in zip(frame.event_time, frame.source_row_ids):
        if not isinstance(locators, list) or len(locators) != 1 or not isinstance(locators[0], dict):
            raise ValueError("快手评估要求每条记录有唯一来源行。")
        entry = locators[0]
        file, row = entry["file"], entry["row"]
        context = entry["context"]
        ms, policy = context["time_ms"], context["exposure_policy"]
        if (entry.get("dataset") != kuai.DATASET_ID or not file.startswith(kuai.DATA_PREFIX)
                or kuai.LOGS.get(file.removeprefix(kuai.DATA_PREFIX)) != policy or policy not in {"standard", "random"}
                or type(row) is not int or row < 0 or type(ms) is not int or not math.isfinite(timestamp)
                or abs(timestamp * 1000 - ms) > 0.001):
            raise ValueError("快手来源文件、曝光方式或时间戳不一致。")
        coordinates.append((file, row, ms, policy))
    work[["file", "row", "time_ms", "policy"]] = pd.DataFrame(coordinates, index=work.index)
    if work.duplicated(["file", "row"]).any():
        raise ValueError("快手来源行重复。")
    work["positive"] = work.watch_time.gt(3)
    return work


def prepare(frame):
    work = observations(frame)
    before = work.time_ms.lt(CUTOFF_MS)
    train = work.loc[work.policy.eq("standard") & before]
    test = work.loc[work.policy.eq("random") & ~before]
    if train.empty or test.empty:
        raise ValueError("固定切点两侧需要常规训练记录和随机测试记录。")
    distinct = test.sort_values(["time_ms", "file", "row"]).drop_duplicates(["user_id", "video_id"])
    seen = {user: set(rows.video_id) for user, rows in train.groupby("user_id")}
    counts = Counter(dict(train_rows=len(train), train_users=len(seen), train_items=train.video_id.nunique(),
                          random_test_rows=len(test), random_test_users=test.user_id.nunique(), ignored_rows=len(work)-len(train)-len(test),
                          duplicate_random_rows=len(test)-len(distinct)))
    candidates = {}
    for user, group in distinct.groupby("user_id"):
        history = seen.get(user, set())
        if len(history) < 2:
            counts["excluded_history_users"] += 1
            continue
        unseen = group.loc[~group.video_id.isin(history)]
        counts["train_seen_candidates"] += len(group) - len(unseen)
        if len(unseen) <= K:
            counts["excluded_small_pool_users"] += 1
        elif not 0 < unseen.positive.sum() < len(unseen):
            counts["excluded_single_label_users"] += 1
        else:
            candidates[user] = unseen[["video_id", "positive", "file", "row", "time_ms"]].sort_values("video_id").to_dict("records")
    if not candidates:
        raise ValueError("该快手版本没有足够候选和正负反馈的用户。")
    items = {row["video_id"] for pool in candidates.values() for row in pool}
    counts.update(evaluated_users=len(candidates), candidates=sum(map(len, candidates.values())),
        targets=sum(row["positive"] for pool in candidates.values() for row in pool),
        candidate_items=len(items), cold_candidate_items=len(items - set(train.video_id)))
    return train, candidates, {key: int(counts[key]) for key in (
        "train_rows", "train_users", "train_items", "random_test_rows", "random_test_users", "ignored_rows",
        "duplicate_random_rows", "excluded_history_users", "train_seen_candidates", "excluded_small_pool_users",
        "excluded_single_label_users", "evaluated_users", "candidates", "targets", "candidate_items", "cold_candidate_items")}


def rank(train, candidates, fingerprint):
    global_rate = float(train.positive.mean())
    item_counts = train.groupby("video_id").positive.agg(["sum", "size"])
    item_rates = ((item_counts["sum"] + PRIOR * global_rate) / (item_counts["size"] + PRIOR)).to_dict()
    known = train.loc[train.category.ne("未分类") & train.category.ne("")]
    item_categories = known[["video_id", "category"]].drop_duplicates()
    if item_categories.video_id.duplicated().any():
        raise ValueError("训练期视频分类不唯一。")
    categories = item_categories.set_index("video_id").category.to_dict()
    category_rate = known.groupby("category").positive.mean()
    personal = known.groupby(["user_id", "category"]).positive.agg(["sum", "size"])
    prior = personal.index.get_level_values("category").map(category_rate)
    lift = ((personal["sum"] + PRIOR * prior) / (personal["size"] + PRIOR) - prior).to_dict()
    outputs = {model: [] for model in MODEL_LABELS}
    discounts = [1 / math.log2(i + 2) for i in range(K)]
    for user, pool in candidates.items():
        items = [row["video_id"] for row in pool]
        targets = [row["video_id"] for row in pool if row["positive"]]
        target_set = set(targets)
        ideal = sum(discounts[:len(targets)])
        for model in MODEL_LABELS:
            scores = {item: item_rates.get(item, global_rate) for item in items}
            if model == "category_affinity":
                scores = {item: score + lift.get((user, categories.get(item)), 0.0) for item, score in scores.items()}
            ranking = sorted(items, key=lambda item: (-scores[item], item))[:K]
            flags = [item in target_set for item in ranking]
            outputs[model].append({"user_id": user, "target_ids": targets, "candidate_count": len(items), "ranking": ranking,
                "recall": sum(flags) / len(targets), "ndcg": sum(weight for weight, hit in zip(discounts, flags) if hit) / ideal})
    catalog = {row["video_id"] for pool in candidates.values() for row in pool}
    return {model: {"split": "random_test", "top_k": K, "protocol_fingerprint": fingerprint, "per_user": rows,
        "metrics": {**{key: float(np.mean([row[key] for row in rows])) for key in ("recall", "ndcg")},
            "coverage": len({item for row in rows for item in row["ranking"]}) / len(catalog)}}
                for model, rows in outputs.items()}


def execute(dataset, snapshot):
    expected = dataset.get("snapshot_sha256")
    if (dataset.get("dataset_id") != kuai.DATASET_ID or dataset.get("source_quality", {}).get("status") != "official_files_verified"
            or not isinstance(expected, str) or pipeline.sha256_file(snapshot) != expected):
        raise ValueError("需要字节核验通过的 KuaiRand-Pure 数据快照。")
    frame = pipeline.deserialize(pd.read_csv(snapshot, dtype=str, keep_default_na=False, nrows=200001))
    train, candidates, counts = prepare(frame)
    recipe = {"schema": SCHEMA, "dataset_version": dataset["version"], "snapshot_sha256": expected,
        "cutoff_day": CUTOFF_DAY, "timezone": "UTC+8", "cutoff_ms": CUTOFF_MS, "top_k": K,
        "prior_observations": PRIOR, "bootstrap_samples": SAMPLES, "bootstrap_seed": evaluation.BOOTSTRAP_SEED,
        "train": "常规推荐，时间戳早于切点", "test": "随机曝光，时间戳达到切点",
        "candidates": "每用户仅保留随机曝光过且训练期未见的视频，同一视频取首次测试曝光",
        "eligible": "至少两个不同的历史视频，测试候选超过10且含正负样本",
        "relevance": "观看时长严格超过3秒", "tie_break": "同分按视频 ID 字符串升序",
        "scores": {"item_rate": "(视频有效观看数 + 20 × 训练总体有效观看率) / (视频曝光数 + 20)",
            "category_affinity": "视频分 + 用户分类平滑有效观看率 − 训练总体分类有效观看率，分类只使用训练期关联"},
        "fallback": "冷视频回退训练总体率；缺少训练分类或个人分类历史时分类加成为0",
        "metrics": "按用户平均 Recall@10 和二元 NDCG@10。覆盖率为入榜视频数除以纳入用户候选视频的并集大小。",
        "candidate_sha256": evaluation.digest(candidates),
        "code_sha256": {name: hashlib.sha256(data).hexdigest() for name, data in SOURCES.items()},
        "environment": {"python": platform.python_version(), "numpy": np.__version__, "pandas": pd.__version__}}
    fingerprint = evaluation.digest(recipe)
    version = "kr1-" + fingerprint[:24]
    target = root() / version
    if target.exists():
        return load(version)[1]
    results = rank(train, candidates, fingerprint)
    paired = evaluation.paired_comparison(results["item_rate"], results["category_affinity"], SAMPLES)
    manifest = {"schema": SCHEMA, "status": "completed", "version": version, "dataset_id": kuai.DATASET_ID,
        "dataset_version": dataset["version"], "snapshot_sha256": expected, "fingerprint": fingerprint, "recipe": recipe,
        "counts": counts, "models": [{"id": key, "name": name, **results[key]["metrics"]} for key, name in MODEL_LABELS.items()],
        "paired": paired, "limitations": ["候选限于当前样本里已获得随机曝光的未见视频，指标范围限于满足纳入规则的用户。",
            "评估描述固定候选集中的离线排序效果。不同数据源或候选协议的指标分别解读，线上收益需要独立验证。"]}
    if (pipeline.sha256_file(snapshot) != expected
            or any(Path(__file__).with_name(name).read_bytes() != data for name, data in SOURCES.items())):
        raise ValueError("快手快照或冻结源码在计算期间发生变更。")
    target.parent.mkdir(parents=True, exist_ok=True)
    stage = artifact_paths.staging_directory(target.parent, ".kuairand-")
    try:
        files = {"recipe.json": json_bytes(recipe), "candidates.json": json_bytes(candidates),
            "rankings.json": json_bytes(results), **{"source-" + key: value for key, value in SOURCES.items()}}
        for name, data in files.items():
            (stage / name).write_bytes(data)
        manifest["files"] = [{"name": name, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
                             for name, data in sorted(files.items())]
        (stage / "manifest.json").write_bytes(json_bytes(manifest))
        try:
            stage.rename(target)
        except OSError:
            if target.is_dir():
                return load(version)[1]
            raise
    finally:
        if stage.exists():
            for file in stage.iterdir():
                file.unlink()
            stage.rmdir()
    return manifest


def load(version):
    if not re.fullmatch(VERSION_PATTERN, version):
        raise ValueError("快手评估版本非法。")
    folder = root() / version
    if folder.resolve().parent != root().resolve():
        raise ValueError("快手评估目录越界。")
    path = folder / "manifest.json"
    if path.resolve().parent != folder.resolve():
        raise ValueError("快手评估清单路径越界。")
    manifest = json.loads(path.read_bytes())
    recipe = manifest["recipe"]
    if (manifest["version"] != version or manifest["schema"] != SCHEMA or manifest["status"] != "completed"
            or manifest["dataset_id"] != kuai.DATASET_ID or evaluation.digest(recipe) != manifest["fingerprint"]
            or recipe["dataset_version"] != manifest["dataset_version"] or recipe["snapshot_sha256"] != manifest["snapshot_sha256"]
            or version != "kr1-" + manifest["fingerprint"][:24]):
        raise ValueError("快手评估清单与冻结配方不一致。")
    names = [item["name"] for item in manifest["files"]]
    if len(names) != len(MEMBERS) or set(names) != MEMBERS:
        raise ValueError("快手评估缺少固定证据成员。")
    for item in manifest["files"]:
        member = folder / item["name"]
        if (member.resolve().parent != folder.resolve() or member.stat().st_size != item["bytes"]
                or pipeline.sha256_file(member) != item["sha256"]):
            raise ValueError("快手评估证据文件校验失败。")
    scores = json.loads((folder / "rankings.json").read_bytes())
    expected_models = [{"id": key, "name": name, **scores[key]["metrics"]} for key, name in MODEL_LABELS.items()]
    if (manifest["models"] != expected_models or manifest["paired"]["protocol_fingerprint"] != manifest["fingerprint"]
            or any(entry["protocol_fingerprint"] != manifest["fingerprint"] for entry in scores.values())):
        raise ValueError("快手评估摘要与榜单证据不一致。")
    return folder, manifest


def bundle(version):
    folder, manifest = load(version)
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in ("manifest.json", *(item["name"] for item in manifest["files"])):
            archive.write(folder / name, name)
    return stream.getvalue()
