"""Explain tied NDCG using the previous study's exact snapshots and frozen recommendations."""
import argparse
import json
from math import fsum
from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from app import evaluation, pipeline
from app.ranking_diagnostics import require
from app.window_routes import REPORT_SHA
from research.window_analysis import compare_rows, make_protocol


def hit_counts(users, base, trials, delta):
    counts = dict(neither=0, baseline_only=0, trial_only=0, both=0, tied_with_hit=0, changed=0)
    for u, d in zip(users, delta, strict=True):
        a = base[u]["hit_count"] > 0
        b = any(t[u]["hit_count"] > 0 for t in trials.values())
        key = {(False, False):"neither", (True, False):"baseline_only",
               (False, True):"trial_only", (True, True):"both"}[a,b]
        counts[key] += 1
        counts["tied_with_hit"] += int(d == 0 and (a or b))
        counts["changed"] += int(d != 0)
    require(counts["neither"] + counts["tied_with_hit"] + counts["changed"] == len(users),
            "持平人数与共同评估用户不一致。")
    return counts


def replay(root):
    report = json.loads((ROOT / "docs/window-results.json").read_bytes())
    require(evaluation.digest(report) == REPORT_SHA, "跨窗报告已改变。")
    plan = report["plan"]
    evidence = []
    for row in report["windows"]:
        day = row["date"]
        path = root / "cohort" / (day + ".csv")
        require(pipeline.sha256_file(path) == row["snapshot_sha256"], "样本指纹不符。")
        frame = pd.read_csv(path, dtype=str, keep_default_na=False)
        frame["event_time"] = pd.to_numeric(frame.event_time)
        p = make_protocol(frame, day, row["snapshot_sha256"], plan)
        require(p.fingerprint == row["fingerprint"], "时间或候选协议不符。")
        lists = json.loads((root / "measurement" / (day + ".json")).read_bytes())
        require({k:evaluation.digest(v) for k,v in lists.items()} == row["ranking_sha256"], "榜单已改变。")
        class Replay:
            def __init__(self, name):
                self.rows = lists[name]

            def rank(self, user, k):
                return self.rows[user]

        def scores(key):
            result = evaluation.evaluate_rankings(p, Replay(key), bootstrap_samples=0)
            return {r["user_id"]: r for r in result["per_user"]}

        users = p.users["test"]
        base = scores("popularity")
        trials = {s:scores(f"multi-{s}") for s in plan["seeds"]}
        stats, vectors = compare_rows(users, base, trials, plan)
        require(stats == row["metrics"], "旧实验统计无法复现。")
        counts = hit_counts(users, base, trials, vectors["ndcg"])
        remaining = [w["metrics"]["ndcg"]["delta"] for w in report["windows"] if w["date"] != day]
        evidence.append(dict(date=day, users=len(users), counts=counts, without_day=fsum(remaining)/len(remaining)))
    return dict(schema="shortvideo-hit-audit-v1", source_sha256=REPORT_SHA, windows=evidence,
                counts={k:sum(w["counts"][k] for w in evidence) for k in evidence[0]["counts"]})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = replay(args.root)
    if args.output:
        with args.output.open("x", encoding="utf8") as stream:
            json.dump(result, stream, indent=2)
            stream.write("\n")
    else:
        require(result == json.loads((ROOT / "docs/sparse-results.json").read_bytes()), "稀疏命中复核不一致。")
    print(json.dumps(dict(digest=evaluation.digest(result), **result)))
