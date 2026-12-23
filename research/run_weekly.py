"""Lock a panel's rankings before opening outcome weeks, or re-fit a downloaded report."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from app import evaluation, vk_ingestion
from app.ranking_diagnostics import require
from research.weekly_data import PLAN_SHA, locked_plan, prefix, rank_all


def freeze(data, source, plan):
    history, audit = prefix(data, source, plan)
    print("prefix", audit, flush=True)
    lists = rank_all(history, plan)
    receipt = dict(plan_sha256=PLAN_SHA, history=audit,
                   rankings={k:evaluation.digest(v) for k,v in lists.items()})
    return history, receipt, lists


def write(path, value):
    with path.open("x", encoding="utf8", newline="\n") as f:
        json.dump(value, f, indent=2, allow_nan=False)
        f.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--source", type=Path, default=vk_ingestion.default_source_root())
    command = parser.add_mutually_exclusive_group(required=True)
    command.add_argument("--output", type=Path)
    command.add_argument("--verify", type=Path)
    args = parser.parse_args()
    plan = locked_plan()
    if args.output:
        args.output.mkdir(parents=True, exist_ok=False)
    else:
        from app.weekly_routes import REPORT_SHA
        saved = json.loads(args.verify.read_bytes())
        require(evaluation.digest(saved) == REPORT_SHA, "文件与锁定的跨周报告不符。")
    history, receipt, lists = freeze(args.data, args.source, plan)
    if args.output:
        write(args.output / "lists.json", lists)
        write(args.output / "prefix.json", receipt)
    from research.weekly_analysis import evaluate
    result = evaluate(history, receipt, lists, plan, args.source)
    require(vk_ingestion.verify_source(args.source)["source_content_fingerprint"] == plan["source_sha256"],
            "读取期间 VK 原件已改变。")
    if args.output:
        write(args.output / "report.json", result)
    else:
        require(result == saved, "跨周结果与重新拟合的榜单或配对统计不一致。")
    print(json.dumps(dict(sha256=evaluation.digest(result), users=result["panel"]["users"],
                          change=result["panel"]["change"])))


if __name__ == "__main__":
    main()
