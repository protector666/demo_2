"""Independent train-only TF-IDF, canonical model ranking and metric verification.

No application imports or production fitting. Numeric vector arithmetic permits
1e-12 roundoff; all source/model file SHA256 and discrete memberships are exact.
Full-catalog rankings use the independently validated canonical saved weights.
"""
import argparse
import csv
import hashlib
import heapq
import json
import math
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from scipy import sparse

ROOT = Path(__file__).resolve().parents[1]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def hashed(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def compare(expected, actual, message):
    if isinstance(expected, dict):
        require(set(expected) <= set(actual), message + " keys")
        for key, value in expected.items():
            compare(value, actual[key], message + "." + key)
    elif isinstance(expected, (list, tuple)):
        require(len(expected) == len(actual), message + " length")
        for left, right in zip(expected, actual):
            compare(left, right, message)
    elif isinstance(expected, float):
        require(actual is not None and math.isclose(expected, float(actual), abs_tol=1e-12, rel_tol=0), message)
    else:
        require(expected == actual, message)


def tokens(document):
    values = Counter()
    for width in (2, 3, 4):
        for offset in range(max(0, len(document) - width + 1)):
            values[document[offset:offset + width]] += 1
    return values


def bootstrap(values):
    if not values:
        return None
    values = np.asarray(values, dtype=np.float64)
    random = np.random.default_rng(1729)
    means = []
    for _ in range(10):
        draw = random.integers(0, len(values), size=(100, len(values)))
        means.extend(values[draw].mean(axis=1))
    return np.quantile(means, [.025, .975]).tolist()


def pair(left, right):
    result = {}
    for metric in ("recall", "ndcg"):
        differences = [b[metric] - a[metric] for a, b in zip(left, right)]
        interval = bootstrap(differences)
        result[metric] = {"difference": float(np.mean(differences)), "ci_lower": interval[0], "ci_upper": interval[1],
            "interval_excludes_zero": interval[0] > 0 or interval[1] < 0}
    return result


def verify(folder, progress):
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    require(manifest["schema"] == "content-benchmark-v1" and manifest["status"] == "completed", "unsupported content schema")
    for member in manifest["files"]:
        path = (folder / member["name"]).resolve()
        require(path.parent == folder.resolve() and path.stat().st_size == member["bytes"] and sha(path) == member["sha256"], "artifact SHA/size mismatch")
    freeze = json.loads((folder / "freeze.json").read_text(encoding="utf-8"))
    require(hashed(freeze) == manifest["recipe_fingerprint"], "freeze fingerprint mismatch")
    for name, value in freeze["source_sha256"].items():
        require(sha(folder / ("source-" + name)) == value, "executed source hash mismatch")
    require(freeze["rules"]["ngram_range"] == [2, 4] and freeze["rules"]["min_df"] == 2 and freeze["rules"]["max_features"] == 12000, "unsupported feature recipe")
    require(freeze["hyperparameter_searches"] == 0 and manifest["model"]["fits"] == 1, "fixed recipe/fit count changed")
    version = manifest["dataset_version"]
    source = ROOT / "backend/data/versions/shortvideo" / version / "data.csv"
    require(source.resolve().parent.parent == (ROOT / "backend/data/versions/shortvideo").resolve(), "snapshot path escape")
    require(sha(source) == manifest["snapshot_sha256"] == freeze["snapshot_sha256"], "source snapshot hash mismatch")
    rows = []
    with source.open(encoding="utf-8-sig", newline="") as stream:
        for raw in csv.DictReader(stream):
            require(len(rows) < 200000, "source event budget exceeded")
            known = json.loads(raw["known_fields"])
            rows.append({"user": raw["user_id"], "item": raw["video_id"], "time": float(raw["event_time"]),
                "positive": float(raw["watch_time"]) > 3 or (known.get("liked") is True and raw["liked"].lower() in ("true", "1", "1.0")),
                "document": " ".join(unicodedata.normalize("NFKC", raw["title"] + " " + raw["tags"]).casefold().split())[:500],
                "sources": json.loads(raw["source_row_ids"])})
    rows.sort(key=lambda row: (row["time"], row["user"], row["item"]))
    times = sorted({row["time"] for row in rows})
    first = min(max(1, int(len(times) * .7)), len(times) - 2)
    second = min(max(first + 1, int(len(times) * .85)), len(times) - 1)
    parts = {"train": [row for row in rows if row["time"] < times[first]],
        "valid": [row for row in rows if times[first] <= row["time"] < times[second]],
        "test": [row for row in rows if row["time"] >= times[second]]}
    compare({"valid_start": times[first], "test_start": times[second], "rows": {name: len(values) for name, values in parts.items()}}, freeze["protocols"]["warm"]["split"], "split")
    catalog = sorted({row["item"] for row in parts["train"]})
    require(len(catalog) <= 60000, "catalog budget exceeded")
    seen, positives, documents, variants = defaultdict(set), defaultdict(set), {}, defaultdict(set)
    for row in parts["train"]:
        seen[row["user"]].add(row["item"])
        if row["positive"]:
            positives[row["user"]].add(row["item"])
        item = row["item"]
        variants[item].add(row["document"])
        if item not in documents or (not documents[item]["document"] and row["document"]):
            documents[item] = {"video_id": item, "document": row["document"], "event_time": row["time"], "user_id": row["user"], "source_row_ids": row["sources"]}
    model = json.loads((folder / "model.json").read_text(encoding="utf-8"))
    users = sorted(seen)
    metadata = [{**documents[item], "distinct_train_documents": len(variants[item])} for item in catalog]
    compare(catalog, model["catalog"], "catalog")
    compare(users, model["users"], "train users")
    compare(metadata, model["metadata"], "train-only metadata")
    compare({user: sorted(positives[user]) for user in users}, model["positives"], "positive history")
    frequency, df = Counter(), Counter()
    for row in metadata:
        counts = tokens(row["document"])
        frequency.update(counts); df.update(counts.keys())
    vocabulary = sorted((word for word in frequency if df[word] >= 2), key=lambda word: (-frequency[word], word))[:12000]
    compare(vocabulary, model["vocabulary"], "train-only vocabulary")
    index = {word: i for i, word in enumerate(vocabulary)}
    reference_idf = np.asarray([math.log((1 + len(catalog)) / (1 + df[word])) + 1 for word in vocabulary])
    with np.load(folder / "numbers.npz", allow_pickle=False) as numbers:
        compare([df[word] for word in vocabulary], numbers["df"].tolist(), "DF")
        require(np.allclose(reference_idf, numbers["idf"], atol=1e-12, rtol=0), "IDF mismatch")
        population = Counter(item for user in users for item in positives[user])
        popular = np.asarray([population[item] for item in catalog])
        require(np.array_equal(popular, numbers["popularity"]), "binary-user popularity differs")
    matrix, profiles = sparse.load_npz(folder / "items.npz"), sparse.load_npz(folder / "profiles.npz")
    require(matrix.shape == (len(catalog), len(vocabulary)) and profiles.shape == (len(users), len(vocabulary)), "model shape differs")
    require(matrix.has_canonical_format and profiles.has_canonical_format, "sparse model has duplicate/unsorted indices")
    maximum_vector_error = 0.0
    for position, row in enumerate(metadata):
        weights = sorted((index[word], (1 + math.log(count)) * reference_idf[index[word]]) for word, count in tokens(row["document"]).items() if word in index)
        norm = math.sqrt(math.fsum(value * value for _, value in weights))
        actual = matrix.getrow(position)
        require([i for i, _ in weights] == actual.indices.tolist(), "item vector coordinates differ")
        expected = np.asarray([value / norm for _, value in weights])
        if len(expected):
            maximum_vector_error = max(maximum_vector_error, float(np.max(np.abs(expected - actual.data))))
    item_index = {item: i for i, item in enumerate(catalog)}
    user_index = {user: i for i, user in enumerate(users)}
    for user in users:
        values = defaultdict(float)
        ids = sorted(positives[user])
        for item in ids:
            row = matrix.getrow(item_index[item])
            for column, value in zip(row.indices, row.data):
                values[int(column)] += value / len(ids)
        expected_indices = sorted(values)
        norm = math.sqrt(math.fsum(value * value for value in values.values()))
        expected = np.asarray([values[column] / norm for column in expected_indices])
        actual = profiles.getrow(user_index[user])
        require(expected_indices == actual.indices.tolist(), "profile coordinates differ")
        if len(expected):
            maximum_vector_error = max(maximum_vector_error, float(np.max(np.abs(expected - actual.data))))
    require(maximum_vector_error <= 1e-12, "vector arithmetic differs beyond roundoff")
    progress({"phase": "vectors_verified", "items": len(catalog), "features": len(vocabulary), "max_numeric_error": maximum_vector_error})
    target_maps, target_times, diagnostics = {}, {}, {}
    for scope in ("warm", "low_history"):
        target_maps[scope], target_times[scope], diagnostics[scope] = {}, {}, {}
        for split in ("valid", "test"):
            chosen, counts = defaultdict(dict), Counter()
            part = parts[split]
            for row in part:
                if not row["positive"]:
                    continue
                user, item = row["user"], row["item"]
                if scope == "warm" and len(positives[user]) < 2:
                    counts["cold_user_events"] += 1
                elif item not in item_index:
                    counts["cold_item_events"] += 1
                elif item in seen[user]:
                    counts["seen_target_events"] += 1
                elif item in chosen[user]:
                    counts["duplicate_target_events"] += 1
                else:
                    chosen[user][item] = row["time"]
                    counts["target_events"] += 1
            target_maps[scope][split] = {user: sorted(items) for user, items in sorted(chosen.items())}
            target_times[scope][split] = dict(chosen)
            diagnostics[scope][split] = {name: counts[name] for name in ("cold_item_events", "seen_target_events", "duplicate_target_events", "target_events")}
            if scope == "warm":
                diagnostics[scope][split]["cold_user_events"] = counts["cold_user_events"]
            protocol = freeze["protocols"][scope]
            require(protocol["target_user_sha256"][split] == hashed(dict(chosen)), "target fingerprint differs")
            compare(diagnostics[scope][split], protocol["counts"][split], "exclusion counts")
        protocol = freeze["protocols"][scope]
        require(protocol["candidate_sha256"] == hashed(catalog) and protocol["fingerprint"] == hashed({key: value for key, value in protocol.items() if key != "fingerprint"}), "protocol fingerprint differs")
    accepted = json.loads((ROOT / ".runtime/release-baseline-1.12-accepted.json").read_text(encoding="utf-8"))
    require(freeze["protocols"]["warm"]["fingerprint"] == accepted["protocol_fingerprint"], "warm protocol changed from historical comparison")
    require(freeze["protocols"]["low_history"]["fingerprint"] != freeze["protocols"]["warm"]["fingerprint"], "new denominator reused old fingerprint")
    evidence = json.loads((folder / "evaluation.json").read_text(encoding="utf-8"))
    all_users = sorted({user for scope in target_maps.values() for split in scope.values() for user in split})
    ranking = {}
    popularity_order = sorted(range(len(catalog)), key=lambda i: (-int(popular[i]), catalog[i]))
    for offset, user in enumerate(all_users):
        available = [i for i in range(len(catalog)) if catalog[i] not in seen[user]]
        pop = [catalog[i] for i in popularity_order if catalog[i] not in seen[user]][:10]
        if user not in user_index or profiles.getrow(user_index[user]).nnz == 0:
            content = pop
        else:
            scores = (matrix @ profiles.getrow(user_index[user]).T).toarray().ravel()
            order = heapq.nsmallest(10, available, key=lambda i: (-float(scores[i]), -int(popular[i]), catalog[i]))
            content = [catalog[i] for i in order]
        ranking[user] = {"content": content, "popularity": pop}
        if (offset + 1) % 100 == 0:
            progress({"phase": "full_catalog_rankings", "users": offset + 1})
    rebuilt, ranking_rows = {}, 0
    for scope in ("warm", "low_history"):
        rebuilt[scope] = {}
        require(set(evidence[scope]) == {name + "-" + split for name in ("content", "popularity") for split in ("valid", "test")}, "evaluation grid incomplete")
        for split in ("valid", "test"):
            for name in ("content", "popularity"):
                result = evidence[scope][name + "-" + split]
                require(result["protocol_fingerprint"] == freeze["protocols"][scope]["fingerprint"], "ranking protocol mismatch")
                per_user, covered = [], set()
                for user, targets in target_maps[scope][split].items():
                    ranked = ranking[user][name]; covered.update(ranked)
                    hits = sum(item in targets for item in ranked)
                    ideal = sum(1 / math.log2(i + 2) for i in range(min(10, len(targets))))
                    ndcg = sum(1 / math.log2(i + 2) for i, item in enumerate(ranked) if item in targets) / ideal
                    per_user.append({"user_id": user, "target_ids": targets, "target_times": target_times[scope][split][user],
                        "ranking": ranked, "target_count": len(targets), "hit_count": hits, "recall": hits / len(targets), "ndcg": ndcg})
                compare(per_user, result["per_user"], "all target/ranking/metric rows")
                metrics = {metric: float(np.mean([row[metric] for row in per_user])) for metric in ("recall", "ndcg")}
                metrics["coverage"] = len(covered) / len(catalog)
                metrics["ci95"] = {metric: bootstrap([row[metric] for row in per_user]) for metric in ("recall", "ndcg")}
                compare(metrics, result["metrics"], "aggregate metrics and CI")
                rebuilt[scope][name + "-" + split] = per_user
                ranking_rows += len(per_user)
        compare(pair(rebuilt[scope]["popularity-test"], rebuilt[scope]["content-test"]), manifest["results"][scope]["paired"]["metrics"], "paired CI")
    groups = {item["key"]: item for item in manifest["groups"]}
    require(set(groups) == {"new_user", "no_positive", "one_positive", "warm"}, "low-history groups incomplete")
    for group, value in groups.items():
        def group_of(user):
            if not seen[user]:
                return "new_user"
            return "no_positive" if not positives[user] else "one_positive" if len(positives[user]) == 1 else "warm"
        right = [row for row in rebuilt["low_history"]["content-test"] if group_of(row["user_id"]) == group]
        left = [row for row in rebuilt["low_history"]["popularity-test"] if group_of(row["user_id"]) == group]
        require(value["users"] == len(right) and value["targets"] == sum(row["target_count"] for row in right), "group denominator differs")
        require(value["zero_profiles"] == sum(user not in user_index or profiles.getrow(user_index[user]).nnz == 0 for user in [row["user_id"] for row in right]), "zero profile fallback count differs")
        for name, values in (("content", right), ("popularity", left)):
            compare({metric: float(np.mean([row[metric] for row in values])) if values else None for metric in ("recall", "ndcg")}, value[name], "group means")
        if right:
            compare(pair(left, right), value["paired"]["metrics"], "group paired CI")
        else:
            require(value["paired"] is None, "empty group invented CI")
    require(sum(item["users"] for item in groups.values()) == manifest["results"]["low_history"]["users"], "group users do not conserve")
    return {"status": "passed", "version": manifest["version"], "manifest_sha256": sha(folder / "manifest.json"),
        "documents_checked": len(catalog), "features_checked": len(vocabulary), "train_profiles_checked": len(users),
        "unique_full_catalog_users": len(all_users), "ranking_rows_checked": ranking_rows, "max_vector_numeric_error": maximum_vector_error,
        "warm_users": manifest["results"]["warm"]["users"], "low_history_users": manifest["results"]["low_history"]["users"],
        "all_files_sha256_checked": len(manifest["files"]), "no_production_refit": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    require(not args.output.exists() and args.output.suffix == ".json" and any(args.output.resolve().is_relative_to(ROOT / name) for name in ("docs", ".runtime")), "use a new evidence JSON")
    parent = ROOT / "backend/data/content-benchmarks"
    folder = parent / args.version if args.version else max(parent.glob("ct1-*/manifest.json"), key=lambda path: path.stat().st_mtime).parent
    require(folder.resolve().parent == parent.resolve(), "content path escape")
    result = verify(folder, lambda value: print(json.dumps(value), flush=True))
    args.output.write_text(json.dumps({"schema": "content-independent-verification-v1", "checked_at": datetime.now(timezone.utc).isoformat(),
        "verifier_sha256": sha(Path(__file__)), **result}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
