"""Train a genuine leakage-controlled binary feedback predictor."""
from __future__ import annotations

import argparse
import importlib.metadata
from pathlib import Path

if __package__:
    from .common import FEATURES, build_past_features, chronological_split, load_events, write_json
else:
    from common import FEATURES, build_past_features, chronological_split, load_events, write_json


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--target", choices=["effective", "liked", "engaged"], default="effective")
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--rounds", type=int, default=150)
    parser.add_argument("--prepare-only", action="store_true")
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("--rounds 必须大于 0")
    try:
        events, provenance = load_events(args.input)
        parts, split_protocol = chronological_split(events)
        prepared, feature_protocol = build_past_features(parts, args.target)
        protocol = {**split_protocol, **feature_protocol, "seed": args.seed, "source": provenance,
                    "target": args.target}
        if args.prepare_only:
            write_json(args.output, {"status": "prepared_only", "protocol": protocol,
                                     "labels": {name: {"rows": len(data["y"]), "positive": sum(data["y"])} for name, data in prepared.items()}})
            print(f"已验证特征与时间划分: {args.output}")
            return
        try:
            import lightgbm as lgb
            import numpy as np
            from sklearn.metrics import log_loss, roc_auc_score
        except ImportError as error:
            raise ValueError("缺少可选训练依赖。运行 python -m pip install -r research/requirements-lightgbm.txt") from error
        if len(set(prepared["train"]["y"])) < 2:
            raise ValueError("训练集只有一种标签，无法训练二分类模型；请增加样本或调整目标")
        datasets = {name: lgb.Dataset(np.asarray(data["x"], dtype=float), label=data["y"],
                                    feature_name=FEATURES, categorical_feature=["category_code"],
                                    free_raw_data=False) for name, data in prepared.items()}
        parameters = {"objective": "binary", "metric": "binary_logloss", "learning_rate": .05,
                      "num_leaves": 15, "min_data_in_leaf": 10, "verbosity": -1,
                      "seed": args.seed, "deterministic": True, "force_col_wise": True, "num_threads": 2}
        booster = lgb.train(parameters, datasets["train"], num_boost_round=args.rounds,
                            valid_sets=[datasets["valid"]], valid_names=["valid"],
                            callbacks=[lgb.early_stopping(15, verbose=False)])
        metrics = {}
        for name in ("valid", "test"):
            labels = prepared[name]["y"]
            prediction = booster.predict(np.asarray(prepared[name]["x"], dtype=float))
            has_both = len(set(labels)) == 2
            metrics[name] = {"auc": float(roc_auc_score(labels, prediction)) if has_both else None,
                             "auc_unavailable_reason": None if has_both else "该分区只有一种标签",
                             "logloss": float(log_loss(labels, prediction, labels=[0, 1])),
                             "rows": len(labels), "positives": sum(labels)}
        model_path = args.output.with_suffix(".model.txt")
        model_path.parent.mkdir(parents=True, exist_ok=True)
        booster.save_model(str(model_path))
        gain = booster.feature_importance(importance_type="gain")
        total_gain = float(sum(gain))
        importance = sorted([{"feature": name, "gain": float(value), "share": float(value) / total_gain if total_gain else 0.}
                             for name, value in zip(FEATURES, gain)], key=lambda row: row["gain"], reverse=True)
        write_json(args.output, {"status": "completed", "model": "LightGBM", "protocol": protocol,
                                 "parameters": parameters, "best_iteration": booster.best_iteration,
                                 "metrics": metrics, "feature_importance": importance,
                                 "importance_method": "training split gain; not SHAP and not causal attribution",
                                 "model_path": str(model_path.resolve()),
                                 "versions": {name: importlib.metadata.version(name) for name in ("lightgbm", "numpy", "scikit-learn")}})
        print(f"训练完成，真实测试结果已保存: {args.output}")
    except (ValueError, OSError) as error:
        parser.exit(2, f"训练未完成: {error}\n")


if __name__ == "__main__":
    main()
