"""Run both built-in ranking baselines using the same persisted dataset version."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app import recommendation, storage


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", choices=["shortvideo", "vk_lsvd"], default="shortvideo")
    parser.add_argument("--top-k", type=int, choices=range(1, 101), default=10, metavar="1..100")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output", type=Path, default=ROOT / "docs" / "baseline-current-results.json")
    args = parser.parse_args()
    engine = storage.make_engine()
    try:
        dataset = storage.get_dataset(engine, args.dataset)
        if not dataset or dataset["status"] != "ready":
            parser.error("Import the dataset first.")
        if not dataset["capabilities"].get("precise_time"):
            parser.error("A verified timestamp is required for chronological evaluation.")
        frame = storage.read_behaviors(engine, args.dataset)
        if len(frame) > 200000:
            parser.error("The interactive baseline runner supports at most 200,000 cleaned events.")
        results = []
        for algorithm in ("popularity", "itemknn"):
            result = recommendation.run_experiment(engine, frame, dataset, algorithm, args.top_k, args.seed)
            results.append(result)
            print(json.dumps({"algorithm": algorithm, "metrics": result["metrics"],
                              "evaluated_users": result["config"]["evaluated_users"]}))
        output = args.output
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
