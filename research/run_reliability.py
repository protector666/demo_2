"""Re-fit the locked study on an isolated cohort. Export only aggregates and fingerprints."""
import argparse
from datetime import datetime, timezone
import gc
from itertools import permutations
import json
import os
from pathlib import Path
import platform
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]

import numpy as np
import pandas as pd
from app import evaluation, experiment_artifacts, ranking_diagnostics as lab, recommendation
from research.bpr import BPRMatrixFactorization
from research.duration_calibration import training_labels
from research.reliability_analysis import describe, timing_summary
from research.reliability_data import alternate_root, load_cohort, locked_plan, PLAN_SHA


def historical(data, plan):
    version = plan["development_version"]
    directory = data / "versions/shortvideo" / version
    manifest = json.loads((directory / "manifest.json").read_bytes())
    lab.require(manifest["snapshot_sha256"] == plan["exclude_snapshots"][version], "开发版本不符。")
    dataset = {**manifest, "id": "shortvideo"}
    ref_config = dict(protocol_fingerprint=plan["development_protocol"], top_k=plan["top_k"])
    models, settings = {}, []
    with alternate_root("PULSELENS_VERSION_ROOT", data / "versions"), alternate_root(
            "PULSELENS_EXPERIMENT_ROOT", data / "experiments"):
        ref = lab.SnapshotReader().load(dataset, ref_config)
        for receipt in plan["development_records"]:
            package = experiment_artifacts.load_artifact(receipt["id"], receipt["sha256"])
            experiment = package["experiment"]
            config = experiment["config"]
            key = (config.get("ablation_variant") or "raw", config["seed"])
            lab.require(key == (receipt["variant"], receipt["seed"]) and key not in models
                        and experiment["algorithm"] == "bpr" and experiment["dataset_id"] == "shortvideo"
                        and config["dataset_version"] == version and config["snapshot_sha256"] == dataset["snapshot_sha256"],
                        "开发实验错配或重复。")
            models[key] = lab.verified_rows(ref.plan, package)
            settings.append(dict(id=receipt["id"], variant=key[0], **config["training"]["selection"]["selected"]))
    return dict(**describe(ref.plan, models, plan, [("raw", "multi")]), settings=settings)


def fit(train, catalog, mask, name, seed, params):
    # Only the training frame, its catalog and precomputed train labels enter fitting.
    if name == "popularity":
        return recommendation.Recommender(train, name, positive_mask=mask)
    config = dict(params)
    epochs = config.pop("epochs")
    model = BPRMatrixFactorization(train, catalog, mask, seed=seed, **config)
    for _ in range(epochs):
        model.train_epoch()
    return model


def train_inputs(protocol):
    raw = evaluation.relevant(protocol.train).to_numpy()
    multi, labels, _ = training_labels(protocol.train, "multi")
    lab.require(np.all(~raw | multi), "多行为标签丢失原始正例。")
    return {"popularity": raw, "raw": raw, "multi": multi}, {
        k: labels[k] for k in ("train_label_sha256", "train_pair_sha256", "raw_positive_pairs",
                               "selected_positive_pairs", "added_positive_pairs")}


def assess(protocol, plan, masks):
    models, lists, digests = {}, {}, {}
    for name in plan["models"]:
        # Popularity uses no random numbers. Share exactly one list across the paired contrasts.
        seeds = [None] if name == "popularity" else plan["seeds"]
        for seed in seeds:
            model = fit(protocol.train, protocol.catalog, masks[name], name, seed, plan["bpr"])
            test = evaluation.evaluate_rankings(protocol, model, bootstrap_samples=0)
            rows = {r["user_id"]: r for r in test["per_user"]}
            for s in (plan["seeds"] if seed is None else [seed]):
                models[name, s] = rows
            key = name if seed is None else f"{name}-{seed}"
            lists[key] = {u: r["ranking"] for u, r in rows.items()}
            digests[key] = evaluation.digest(lists[key])
    comparisons = [("popularity", "multi"), ("raw", "multi"), ("popularity", "raw")]
    return dict(**describe(protocol, models, plan, comparisons), ranking_sha256=digests), lists


def timed_run(name, protocol, masks, plan):
    users = protocol.users["test"]
    seed, k = plan["timing"]["seed"], plan["top_k"]
    gc.collect()
    start = time.perf_counter_ns()
    model = fit(protocol.train, protocol.catalog, masks[name], name, seed, plan["bpr"])
    fitted = time.perf_counter_ns()
    result = [model.rank(u, k) for u in users]
    ranked = time.perf_counter_ns()
    # Receipt formatting, hashes, metrics and storage are outside both timers.
    lists = {u: [v["video_id"] if isinstance(v, dict) else v for v in row]
             for u, row in zip(users, result, strict=True)}
    return dict(model=name, fit_ns=fitted-start, rank_ns=ranked-fitted, ranking_sha256=evaluation.digest(lists))


def benchmark(protocol, masks, plan, digests, pools):
    import threadpoolctl
    warmup = [timed_run(name, protocol, masks, plan) for name in plan["models"]]
    lab.require(all(run["ranking_sha256"] == digests[run["model"]] for run in warmup), "预热榜单不符。")
    rounds = []
    for i, order in enumerate(permutations(plan["models"]), 1):
        rounds.append([timed_run(name, protocol, masks, plan) for name in order])
        print(f"timing round {i} complete", flush=True)
    lab.require(all(p["num_threads"] == 1 for p in threadpoolctl.threadpool_info()), "计时线程数发生变化。")
    environment = dict(os=platform.platform(), cpu=platform.processor(), logical_cpus=os.cpu_count(),
                       python=platform.python_version(), numpy=np.__version__, pandas=pd.__version__,
                       threadpoolctl=threadpoolctl.__version__, pools=pools, clock="perf_counter_ns")
    return dict(environment=environment, measured_at=datetime.now(timezone.utc).isoformat(),
                warmup=warmup, rounds=rounds, summary=timing_summary(rounds, plan, digests, len(protocol.users["test"])))


def compute(data, cohort, saved=None):
    from threadpoolctl import threadpool_info, threadpool_limits
    plan = locked_plan()
    with threadpool_limits(limits=plan["timing"]["threads"]):
        pools = [{k: p[k] for k in ("internal_api", "version", "num_threads")} for p in threadpool_info()]
        lab.require(pools and all(p["num_threads"] == 1 for p in pools), "未能核对单线程数值库。")
        development = historical(data, plan)
        protocol, receipt = load_cohort(data, cohort, plan)
        masks, training = train_inputs(protocol)
        holdout, lists = assess(protocol, plan, masks)
        seed = plan["timing"]["seed"]
        digests = {name: holdout["ranking_sha256"][name if name == "popularity" else f"{name}-{seed}"]
                   for name in plan["models"]}
        if saved is None:
            timing = benchmark(protocol, masks, plan, digests, pools)
        else:
            timing = saved["timing"]
            expected = timing_summary(timing["rounds"], plan, digests, holdout["users"])
            lab.require(expected == timing["summary"], "计时归纳或榜单摘要不匹配。")
    report = dict(schema=plan["schema"], plan=plan, plan_sha256=PLAN_SHA, development=development,
                  cohort=receipt, training=training, holdout=holdout, timing=timing)
    return report, lists


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--cohort", type=Path, required=True)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--output", type=Path, help="New private directory for aggregate report and local rankings")
    group.add_argument("--verify", type=Path, help="Re-fit and compare with the published aggregate JSON, without retiming")
    args = parser.parse_args()
    if args.verify:
        from app.reliability_routes import REPORT_SHA
        saved = json.loads(args.verify.read_bytes())
        lab.require(evaluation.digest(saved) == REPORT_SHA, "文件与本轮固定报告不一致。")
        report, _ = compute(args.data, args.cohort, saved)
        lab.require(report == saved, "留出评分或配对统计复算不一致。")
    else:
        args.output.mkdir(parents=True, exist_ok=False)
        report, lists = compute(args.data, args.cohort)
        for name, value in (("report", report), ("rankings", lists)):
            (args.output / (name + ".json")).write_text(
                json.dumps(value, indent=2, allow_nan=False, ensure_ascii=False) + "\n", encoding="utf8")
    print(json.dumps(dict(sha256=evaluation.digest(report), users=report["holdout"]["users"],
                          runs=len(report["holdout"]["ranking_sha256"]))))


if __name__ == "__main__":
    main()
