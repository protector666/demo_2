"""Recount ShortVideo eligibility and ranking metrics directly from the CSV and saved lists."""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from math import isclose, isfinite, log2
from pathlib import Path
from statistics import mean, median


def verify(snapshot, output):
    if not __debug__:
        raise RuntimeError("请启用 Python 断言运行复核。")
    report = json.loads((output / "summary.json").read_bytes())
    with (snapshot / "data.csv").open("rb") as f:
        assert hashlib.file_digest(f, "sha256").hexdigest() == report["source"]["snapshot_sha256"]
    with (snapshot / "data.csv").open(encoding="utf-8-sig", newline="") as f:
        events = [(float(r["event_time"]), r["user_id"], r["video_id"], float(r["duration"] or "nan"),
                   float(r["watch_time"]) > 3 or (r["liked"].lower() in ("true", "1", "1.0", "yes")
                   and json.loads(r["known_fields"]).get("liked") is True)) for r in csv.DictReader(f)]
    times = sorted({r[0] for r in events})
    a, b = times[int(len(times)*.7)], times[int(len(times)*.85)]
    assert (a, b) == (report["split"]["valid_start"], report["split"]["test_start"])
    seen, warm = defaultdict(set), defaultdict(set)
    activity, duration = Counter(), {}
    goals = {"valid": defaultdict(dict), "test": defaultdict(dict)}
    for ts, uid, vid, length, positive in sorted(events, key=lambda r: r[:3]):
        if ts < a:
            seen[uid].add(vid)
            activity[uid] += 1
            duration[vid] = ("unknown" if not isfinite(length) or length <= 0 else
                             "long" if length > 60 else "short" if length <= 15 else "medium")
            if positive:
                warm[uid].add(vid)
        elif positive and len(warm[uid]) >= 2 and vid in duration and vid not in seen[uid]:
            goals["valid" if ts < b else "test"][uid].setdefault(vid, ts)
    assert Counter(duration.values()) == Counter(report["supply"])
    cut = median(activity[uid] for uid in goals["test"])
    assert cut == report["median_events"]
    k = report["k"]
    discounts = [1/log2(p+2) for p in range(k)]
    for name, model in report["models"].items():
        record = json.loads((output / f"{name}.json").read_bytes())
        assert record["seed"] == model["seed"] and record["config"] == model["config"]
        for split, truth in goals.items():
            results = record[split]
            assert results["protocol_fingerprint"] == report["fingerprint"]
            assert sorted(truth) == sorted(r["user_id"] for r in results["per_user"])
            coverage, values = set(), defaultdict(list)
            for row in results["per_user"]:
                uid, ranking = row["user_id"], row["ranking"]
                targets = truth[uid]
                assert row["target_ids"] == sorted(targets) and row["target_times"] == targets
                assert len(ranking) == len(set(ranking)) == min(k, len(duration)-len(seen[uid]))
                assert not set(ranking) & seen[uid]
                coverage.update(ranking)
                flags = [item in targets for item in ranking]
                recall = sum(flags)/len(targets)
                ndcg = sum(w for w, hit in zip(discounts, flags) if hit)/sum(discounts[:len(targets)])
                assert row["hit_count"] == sum(flags) and row["target_count"] == len(targets)
                assert isclose(recall, row["recall"]) and isclose(ndcg, row["ndcg"])
                for group in ("all", "low" if activity[uid] <= cut else "high"):
                    values[group].append((recall, ndcg, len(targets), ranking))
            metrics = results["metrics"]
            assert metrics == model[split]
            assert isclose(len(coverage)/len(duration), metrics["coverage"])
            for group, rows in values.items():
                counts = Counter(duration[v] for *_, ranking in rows for v in ranking)
                rec, ndcg, targets, _ = zip(*rows)
                if group == "all":
                    assert isclose(mean(rec), metrics["recall"]) and isclose(mean(ndcg), metrics["ndcg"])
                if split == "test":
                    saved = model["groups"][group]
                    assert counts == Counter(saved["counts"]) and counts.total() == saved["slots"]
                    assert len(rows) == saved["users"] and sum(targets) == saved["targets"]
                    assert sum(v > 0 for v in rec) == saved["hits"]
                    assert isclose(mean(rec), saved["recall"]) and isclose(mean(ndcg), saved["ndcg"])
    return dict(verified=list(report["models"]), users={key: len(v) for key, v in goals.items()},
                targets={key: sum(map(len, v.values())) for key, v in goals.items()}, median_events=cut)


def combine(reference, others):
    """Retain the fixed reference run. Vary the ranking seed only."""
    def load(folder):
        return json.loads((folder / "summary.json").read_bytes())

    baseline = load(reference)
    seeds = {}
    for folder in [reference, *others]:
        report = load(folder)
        for field in ("source", "fingerprint", "split", "counts", "k", "packages", "supply"):
            if report[field] != baseline[field]:
                raise ValueError(f"不同实验设置不可合并，差异字段 {field}")
        for name, record in report["models"].items():
            if name != "lightgbm_rank":
                for key in ("valid", "test", "groups", "config", "positives"):
                    if record[key] != baseline["models"][name][key]:
                        raise ValueError(f"非随机对照无法复现 {name} {key}")
        ranker = report["models"]["lightgbm_rank"]
        seed = ranker["seed"]
        params = {k: v for k, v in ranker["config"]["params"].items() if k != "seed"}
        reference_params = baseline["models"]["lightgbm_rank"]["config"]["params"]
        if seed in seeds or params != {k: v for k, v in reference_params.items() if k != "seed"}:
            raise ValueError("种子重复或排序参数不一致。")
        seeds[seed] = dict(seed=seed, hits=ranker["groups"]["all"]["hits"],
                           test=ranker["test"], paired=ranker["paired"])
    baseline["ranker_seeds"] = [seeds[k] for k in sorted(seeds)]
    return baseline


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--other-seeds", type=Path, nargs="+")
    parser.add_argument("--combined", type=Path)
    args = parser.parse_args()
    if bool(args.other_seeds) != bool(args.combined):
        parser.error("--other-seeds and --combined must be specified together")
    for run in [args.output, *(args.other_seeds or [])]:
        print(json.dumps(verify(args.snapshot, run)))
    if args.combined:
        summary = combine(args.output, args.other_seeds)
        with args.combined.open("x", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, allow_nan=False, indent=2)
            f.write("\n")
