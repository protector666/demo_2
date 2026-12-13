"""Train real SASRec or LightGCN and evaluate an explicit common ranking protocol."""
from __future__ import annotations

import argparse
import importlib.metadata
import math
from pathlib import Path

if __package__:
    from .common import load_events, write_json
    from .recbole_data import prepare_benchmark, token
else:
    from common import load_events, write_json
    from recbole_data import prepare_benchmark, token


def rank_metrics(model, dataset, rows, masks, k, device, batch_size=16):
    import torch
    from recbole.data.interaction import Interaction

    model.eval()
    recommended, hits, ndcg, candidate_counts = set(), 0, 0., []
    with torch.no_grad():
        for start in range(0, len(rows), batch_size):
            batch = rows[start:start + batch_size]
            user_ids = [int(dataset.token2id("user_id", token(event.user_id))) for event, _ in batch]
            data = {"user_id": torch.tensor(user_ids, dtype=torch.long, device=device)}
            if hasattr(model, "ITEM_SEQ"):
                max_length = model.max_seq_length
                sequences, lengths = [], []
                for _, history in batch:
                    ids = [int(dataset.token2id("item_id", token(item))) for item in history[-max_length:]]
                    lengths.append(len(ids))
                    sequences.append(ids + [0] * (max_length - len(ids)))
                data[model.ITEM_SEQ] = torch.tensor(sequences, dtype=torch.long, device=device)
                data[model.ITEM_SEQ_LEN] = torch.tensor(lengths, dtype=torch.long, device=device)
            scores = model.full_sort_predict(Interaction(data)).reshape(len(batch), -1).clone()
            scores[:, 0] = -torch.inf
            for row_index, (event, _) in enumerate(batch):
                excluded = [int(dataset.token2id("item_id", token(item))) for item in masks[event.user_id]
                            if token(item) in dataset.field2token_id["item_id"]]
                if excluded:
                    scores[row_index, excluded] = -torch.inf
                remaining = int(torch.isfinite(scores[row_index]).sum().item())
                candidate_counts.append(remaining)
                count = min(k, remaining)
                if count == 0:
                    continue
                top = torch.topk(scores[row_index], count).indices.tolist()
                recommended.update(top)
                target = int(dataset.token2id("item_id", token(event.video_id)))
                if target in top:
                    hits += 1
                    ndcg += 1 / math.log2(top.index(target) + 2)
    size = len(rows)
    return {f"recall@{k}": hits / size, f"ndcg@{k}": ndcg / size,
            f"item_coverage@{k}": len(recommended) / (dataset.item_num - 1),
            "evaluated_users": size, "mean_candidates_after_mask": sum(candidate_counts) / size}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--model", choices=["SASRec", "LightGCN"], required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--target", choices=["effective", "liked", "engaged"], default="effective")
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--epochs", type=int, default=20)
    parser.add_argument("--topk", type=int, default=10)
    parser.add_argument("--max-length", type=int, default=50)
    parser.add_argument("--use-gpu", action="store_true")
    parser.add_argument("--prepare-only", action="store_true")
    args = parser.parse_args()
    if min(args.epochs, args.topk, args.max_length) < 1:
        parser.error("epochs/topk/max-length 必须大于 0")
    try:
        events, source = load_events(args.input)
        name = "pulselens_" + source["sha256"][:12]
        data_root = args.output.resolve().parent / "recbole-data" / args.model
        prepared = prepare_benchmark(events, args.model, data_root / name, name, args.max_length, args.target)
        protocol = {**prepared["protocol"], "source": source, "seed": args.seed,
                    "target": args.target,
                    "training": "fixed epochs; validation is diagnostic only; test is evaluated once after fitting",
                    "topk": args.topk}
        config_values = {"model": args.model, "dataset": name, "data_path": str(data_root),
                         "benchmark_filename": ["train", "valid", "test"],
                         "USER_ID_FIELD": "user_id", "ITEM_ID_FIELD": "item_id", "TIME_FIELD": "timestamp",
                         "load_col": {"inter": ["user_id", "item_id", "timestamp"]},
                         "seed": args.seed, "reproducibility": True, "use_gpu": args.use_gpu,
                         "epochs": args.epochs, "train_batch_size": 128, "eval_batch_size": 512,
                         "eval_args": {"split": {"RS": [.7, .15, .15]}, "group_by": "none", "order": "TO", "mode": "full"},
                         "metrics": ["Recall", "NDCG"], "topk": [args.topk], "valid_metric": f"NDCG@{args.topk}",
                         "show_progress": True, "checkpoint_dir": str(args.output.resolve().parent / "checkpoints" / args.model),
                         "save_dataset": False, "save_dataloaders": False, "log_wandb": False, "worker": 0}
        if args.model == "SASRec":
            config_values.update({"load_col": {"inter": ["user_id", "item_id", "timestamp", "item_id_list"]},
                                  "alias_of_item_id": ["item_id_list"], "MAX_ITEM_LIST_LENGTH": args.max_length,
                                  "ITEM_LIST_LENGTH_FIELD": "item_length", "LIST_SUFFIX": "_list",
                                  "loss_type": "CE", "train_neg_sample_args": None,
                                  "hidden_size": 32, "inner_size": 64, "n_heads": 2, "n_layers": 1})
        else:
            config_values.update({"embedding_size": 32, "n_layers": 2,
                                  "train_neg_sample_args": {"distribution": "uniform", "sample_num": 1}})
        write_json(args.output.with_suffix(".protocol.json"), {"protocol": protocol, "recbole_config": config_values})
        if args.prepare_only:
            write_json(args.output, {"status": "prepared_only", "model": args.model, "protocol": protocol})
            print(f"RecBole 三分数据已准备: {data_root / name}")
            return
        try:
            import torch
            from recbole.config import Config
            from recbole.data import create_dataset, data_preparation
            from recbole.utils import get_model, get_trainer, init_seed
        except ImportError as error:
            raise ValueError("缺少可选依赖。请在 Python 3.10/3.11 独立环境安装 research/requirements-recbole.txt") from error
        if args.use_gpu and not torch.cuda.is_available():
            raise ValueError("--use-gpu 已指定，但当前 PyTorch 检测不到 CUDA")
        config = Config(model=args.model, dataset=name, config_dict=config_values)
        init_seed(config["seed"], config["reproducibility"])
        dataset = create_dataset(config)
        train_data, _, _ = data_preparation(config, dataset)
        model = get_model(config["model"])(config, train_data.dataset).to(config["device"])
        trainer = get_trainer(config["MODEL_TYPE"], config["model"])(config, model)
        trainer.fit(train_data, valid_data=None, saved=True, show_progress=True)
        metrics = {split: rank_metrics(model, dataset, prepared["selected"][split], prepared["masks"][split],
                                      args.topk, config["device"]) for split in ("valid", "test")}
        write_json(args.output, {"status": "completed", "model": args.model, "protocol": protocol,
                                 "metrics": metrics, "checkpoint": str(Path(trainer.saved_model_file).resolve()),
                                 "versions": {name: importlib.metadata.version(name) for name in ("recbole", "torch", "numpy")}})
        print(f"训练和全候选评估完成: {args.output}")
    except (ValueError, OSError) as error:
        parser.exit(2, f"实验未完成: {error}\n")


if __name__ == "__main__":
    main()
