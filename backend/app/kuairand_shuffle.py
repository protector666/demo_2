"""Compare a user's own category profile with other profiles in matched activity blocks."""
import hashlib
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from . import artifact_paths, evaluation, kuairand_benchmark as benchmark, pipeline


SCHEMA = "kuairand-profile-shuffle-v1"
BLOCK_SIZE = 8
SHUFFLES = 1000
BOOTSTRAPS = 2000
SEED = 1729


def matched_blocks(candidates, history):
    users = sorted(candidates, key=lambda user: (history[user], user))
    if len(users) < 2:
        raise ValueError("至少需要两位可交换偏好的评估用户。")
    count = math.ceil(len(users) / BLOCK_SIZE)
    size, extra = divmod(len(users), count)
    blocks = []
    start = 0
    for index in range(count):
        members = users[start:start + size + int(index < extra)]
        blocks.append({"users": members, "training_videos": [int(history[u]) for u in members]})
        start += len(members)
    return blocks


def score_blocks(train, candidates, parent, frozen, blocks):
    original = benchmark.rank(train, candidates, parent["fingerprint"])
    if original != frozen:
        raise ValueError("原配模型或视频基线与冻结榜单不一致。")
    baseline = {row["user_id"]: row for row in original["item_rate"]["per_user"]}
    own = {row["user_id"]: row for row in original["category_affinity"]["per_user"]}
    for block in blocks:
        users = block["users"]
        block["item_rate"] = [baseline[u]["ndcg"] for u in users]
        block["ndcg"] = [[own[u]["ndcg"] if u == donor else None for donor in users] for u in users]

    # Rotate every possible donor onto each recipient once. Only the profile lookup ID changes.
    for offset in range(1, max(len(b["users"]) for b in blocks)):
        pools, destinations = {}, {}
        for block in blocks:
            users = block["users"]
            if offset >= len(users):
                continue
            for i, user in enumerate(users):
                j = (i + offset) % len(users)
                donor = users[j]
                pools[donor] = candidates[user]
                destinations[donor] = (block, i, j, user)
        scored = benchmark.rank(train, pools, parent["fingerprint"])
        for base, profile in zip(scored["item_rate"]["per_user"], scored["category_affinity"]["per_user"], strict=True):
            block, i, j, user = destinations[profile["user_id"]]
            if {**base, "user_id": user} != baseline[user]:
                raise ValueError("交换偏好时，接收方的候选、标签或视频基线发生变化。")
            block["ndcg"][i][j] = profile["ndcg"]


def derangement(rng, positions):
    while True:
        donors = rng.permutation(positions)
        if np.all(donors != positions):
            return donors


def summarize(blocks):
    rng = np.random.default_rng(SEED)
    draws = np.zeros(SHUFFLES)
    own_total = shuffled_total = baseline_total = 0.
    differences, sizes = [], []
    for block in blocks:
        scores = np.asarray(block["ndcg"], dtype=float)
        n = len(scores)
        positions = np.arange(n)
        own = scores.diagonal()
        other = (scores.sum(axis=1) - own) / (n - 1)
        own_total += own.sum()
        shuffled_total += other.sum()
        baseline_total += sum(block["item_rate"])
        differences.append((own - other).sum())
        sizes.append(n)
        for i in range(SHUFFLES):
            draws[i] += scores[positions, derangement(rng, positions)].sum()
    users = sum(sizes)
    draws /= users
    # Resample whole matched blocks, then divide by the number of users actually drawn.
    ci = [None, None]
    if len(blocks) >= 2:
        indices = np.random.default_rng(SEED + 1).integers(len(blocks), size=(BOOTSTRAPS, len(blocks)))
        means = np.array(differences)[indices].sum(axis=1) / np.array(sizes)[indices].sum(axis=1)
        ci = np.quantile(means, [.025, .975]).tolist()
    lower, upper = np.quantile(draws, [.025, .975])
    return {"users": users, "blocks": len(blocks), "min_block_size": min(sizes), "max_block_size": max(sizes),
            "item_rate": baseline_total / users, "own": own_total / users, "shuffled": shuffled_total / users,
            "difference": sum(differences) / users, "ci_lower": ci[0], "ci_upper": ci[1],
            "shuffle_lower": lower, "shuffle_upper": upper}, draws.tolist()


def evidence_folder(version):
    # Callers pass a version already validated by benchmark.load().
    return benchmark.root().parent / "kuairand-controls" / SCHEMA / version


def load(parent, manifest_sha):
    path = evidence_folder(parent["version"]) / "result.json"
    if not path.exists():
        return None
    record = json.loads(path.read_bytes())
    digest = record.pop("control_sha256")
    if (digest != evaluation.digest(record) or record["schema"] != SCHEMA
            or record["parent_version"] != parent["version"] or record["parent_manifest_sha256"] != manifest_sha
            or record["snapshot_sha256"] != parent["snapshot_sha256"]):
        raise ValueError("偏好打乱对照的内容或来源校验失败。")
    return {**record, "control_sha256": digest}


def execute(version):
    folder, parent = benchmark.load(version)
    manifest_sha = pipeline.sha256_file(folder / "manifest.json")
    snapshot = pipeline.snapshot_directory(parent["dataset_id"], parent["dataset_version"]) / "data.csv"
    if pipeline.sha256_file(snapshot) != parent["snapshot_sha256"]:
        raise ValueError("偏好对照需要原实验的冻结快照。")
    frame = pipeline.deserialize(pd.read_csv(snapshot, dtype=str, keep_default_na=False, nrows=200001))
    train, candidates, counts = benchmark.prepare(frame)
    if (counts != parent["counts"] or candidates != json.loads((folder / "candidates.json").read_bytes())
            or evaluation.digest(candidates) != parent["recipe"]["candidate_sha256"]):
        raise ValueError("重建的候选或标签与原实验不一致。")
    history = train.groupby("user_id").video_id.nunique().to_dict()
    blocks = matched_blocks(candidates, history)
    score_blocks(train, candidates, parent, json.loads((folder / "rankings.json").read_bytes()), blocks)
    summary, draws = summarize(blocks)
    record = {"schema": SCHEMA, "parent_version": version, "dataset_version": parent["dataset_version"],
              "snapshot_sha256": parent["snapshot_sha256"], "parent_manifest_sha256": manifest_sha,
              "code_sha256": pipeline.sha256_file(Path(__file__)), "ranking_code_sha256": hashlib.sha256(
                  benchmark.SOURCES["kuairand_benchmark.py"]).hexdigest(), "numpy_version": np.__version__,
              "protocol": {"max_block_size": BLOCK_SIZE, "shuffles": SHUFFLES, "shuffle_seed": SEED,
                           "bootstrap_samples": BOOTSTRAPS if len(blocks) > 1 else 0, "bootstrap_seed": SEED + 1,
                           "metric": "NDCG@10", "confidence_level": .95},
              "summary": summary, "blocks": blocks, "shuffle_means": draws}
    record["control_sha256"] = evaluation.digest(record)
    if pipeline.sha256_file(snapshot) != parent["snapshot_sha256"] or pipeline.sha256_file(folder / "manifest.json") != manifest_sha:
        raise ValueError("计算过程中冻结输入发生变化。")
    target = evidence_folder(version)
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        stage = artifact_paths.staging_directory(target.parent, ".shuffle-")
        try:
            (stage / "result.json").write_bytes(benchmark.json_bytes(record))
            try:
                stage.rename(target)
            except OSError:
                if not target.is_dir():
                    raise
        finally:
            if stage.exists():
                (stage / "result.json").unlink(missing_ok=True)
                stage.rmdir()
    if load(parent, manifest_sha) != record:
        raise ValueError("同版本已有不同的偏好对照凭证。")
    return record
