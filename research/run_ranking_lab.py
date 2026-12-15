"""Reproduce the ShortVideo ranking and duration study without a database."""
import argparse
from functools import lru_cache
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app import evaluation, pipeline, ranking_models, recommendation
from research.duration_calibration import DurationCalibrator, known_positive


def load_plan(folder, seed):
    manifest = json.loads((folder / "manifest.json").read_bytes())
    csv = folder / "data.csv"
    if (manifest["dataset_id"] != "shortvideo" or manifest["version"] != folder.name
            or pipeline.sha256_file(csv) != manifest["snapshot_sha256"]):
        raise ValueError("ShortVideo 快照或版本与清单不一致。")
    frame = pipeline.deserialize(pd.read_csv(csv, dtype=str, keep_default_na=False))
    if len(frame) != manifest["rows"]:
        raise ValueError("快照行数不一致。")
    source = dict(id="shortvideo", version=folder.name, quality=manifest["quality"],
                  snapshot_sha256=manifest["snapshot_sha256"])
    return evaluation.prepare_protocol(frame, source, top_k=10, seed=seed)


def calibration(train, threshold):
    duration = pd.to_numeric(train.duration, errors="coerce").to_numpy(float)
    valid = np.isfinite(duration) & (duration > 0)
    mask = evaluation.relevant(train).to_numpy(copy=True)
    if valid.any():
        subset = train.loc[valid]
        ranks = DurationCalibrator(subset).transform(subset)
        mask[valid] = ((subset.watch_time.to_numpy(float) > 3) & (ranks >= threshold)) | known_positive(subset, "liked")
    return mask


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8")


def run(snapshot, output, seed):
    plan = load_plan(snapshot, seed)
    if not all(plan.users[s] for s in ("valid", "test")):
        raise ValueError("需要有可评价用户的验证集与测试集。")
    output.mkdir(parents=True, exist_ok=False)
    print(plan.fingerprint, len(plan.train), len(plan.catalog), len(plan.users["test"]), flush=True)
    save(output / "protocol.json", plan.protocol)
    models = [("popularity", None), ("itemknn", None), ("hybrid", None), ("diverse", None),
              ("lightgbm_rank", None), ("hybrid", .5), ("hybrid", .75), ("hybrid", .9), ("diverse", .75)]
    results = {}
    for name, threshold in models:
        key = name if threshold is None else f"{name}_q{int(threshold * 100)}"
        mask = calibration(plan.train, threshold) if threshold else None
        if name in {"popularity", "itemknn"}:
            model = recommendation.Recommender(plan.train, name)
            config = {"history_items": 50, "neighbors": 50} if name == "itemknn" else {}
        else:
            model, config = ranking_models.fit(plan, name, seed, mask=mask)
        # Both partitions have identical frozen histories and candidate sets.
        model.rank = lru_cache(maxsize=None)(model.rank)
        result = {s: evaluation.evaluate_rankings(plan, model, split=s) for s in ("valid", "test")}
        result.update(config=config, threshold=threshold, seed=seed,
                      positives=int((evaluation.relevant(plan.train) if mask is None else mask).sum()))
        results[key] = result
        save(output / f"{key}.json", result)
        model.rank.cache_clear()
        print(key, result["test"]["metrics"]["ndcg"], flush=True)
    from research.ranking_report import summarize
    save(output / "summary.json", summarize(plan, results))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--seed", default=42, type=int)
    run(**vars(parser.parse_args()))
