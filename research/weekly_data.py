"""Build a prefix-only VK study. No activation, feedback updates or synthetic timestamps."""
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from app import evaluation, pipeline, vk_ingestion, vk_rankers
from app.ranking_diagnostics import require
from research.bpr import BPRMatrixFactorization

PLAN_SHA = "5cc9b0a972cd93c66153aae47e78652c542f58bc1b91b321d8ef2b3b41da3bbf"
FIELDS = ["user_id", "item_id", "timespent", "like", "share", "bookmark"]


def locked_plan():
    path = ROOT / "docs/weekly-plan.json"
    require(pipeline.sha256_file(path) == PLAN_SHA, "周次方案已改变。")
    return json.loads(path.read_bytes())


def verify_inputs(data, source, plan):
    meta = vk_ingestion.verify_source(source)
    require(meta["source_content_fingerprint"] == plan["source_sha256"] and
            meta["verification_manifest_sha256"] == plan["source_manifest_sha256"], "VK 来源与方案不符。")
    path = data / "versions/vk_lsvd" / plan["excluded_version"] / "data.csv"
    require(pipeline.sha256_file(path) == plan["excluded_sha256"], "原 VK 样本不符。")
    return set(pd.read_csv(path, usecols=["user_id"], dtype=str, keep_default_na=False).user_id)


def read_weeks(source, bounds, selected=None):
    lo, hi = bounds
    require(0 <= lo <= hi <= 24, "仅使用官方训练周。")
    import pyarrow.parquet as pq
    pieces = []
    for week in range(lo, hi+1):
        file = source / vk_ingestion.PREFIX / "train" / f"week_{week:02d}.parquet"
        columns = ["user_id"] if selected is None else FIELDS
        df = pq.ParquetFile(file).read(columns=columns).to_pandas()
        require(not df.user_id.isna().any(), "VK 用户标识缺失。")
        df["user_id"] = df.user_id.astype(str)
        if selected is not None:
            df = df.loc[df.user_id.isin(selected)].copy()
            require(not df[["item_id","timespent"]].isna().any().any(), "VK 视频或观看时长缺失。")
            df["video_id"] = df.item_id.astype(str)
            df["week"] = week
        pieces.append(df)
    return pd.concat(pieces, ignore_index=True)


def allocate(pool, exclude, sample):
    def key(u):
        return hashlib.sha256(f"{sample['seed']}:{u}".encode()).digest(), u
    available = set(pool) - exclude
    require(len(available) >= sample["users"], "历史周用户不足，禁止补入评估期用户。")
    return set(sorted(available, key=key)[:sample["users"]])


def relevant(frame):
    return frame.timespent.gt(3) | frame["like"].eq(True).fillna(False)


def freeze_history(frame, plan):
    lo, hi = plan["history"]
    require(len(frame) and frame.week.between(lo, hi).all(), "历史含越界周。")
    train = frame.sort_values(["user_id", "video_id", "week"], kind="stable", ignore_index=True)
    positive = relevant(train)
    multi = positive | train.share.eq(True).fillna(False) | train.bookmark.eq(True).fillna(False)
    def items(rows):
        return rows.groupby("user_id").video_id.agg(frozenset).to_dict()
    seen = items(train)
    positives = items(train.loc[positive])
    warm = sorted(u for u, vs in positives.items() if len(vs) >= 2)
    catalog = tuple(sorted(train.video_id.unique()))
    require(warm and len(catalog) >= plan["top_k"], "历史周不足以建立目录或暖用户。")
    return SimpleNamespace(train=train, seen=seen, positives=positives, mask=multi.to_numpy(dtype=bool),
                           users=warm, catalog=catalog)


def prefix(data, source, plan):
    exclude = verify_inputs(data, source, plan)
    pool = set(read_weeks(source, plan["history"]).user_id)
    selected = allocate(pool, exclude, plan["sample"])
    frame = read_weeks(source, plan["history"], selected)
    require(set(frame.user_id) == selected and selected.isdisjoint(exclude), "样本与训练用户集合不符。")
    p = freeze_history(frame, plan)
    raw_pairs = sum(map(len, p.positives.values()))
    audit = dict(pool=len(pool), excluded_users=len(exclude), excluded_in_pool=len(exclude & pool),
                 overlap=0, selected=len(selected), users_sha256=evaluation.digest(sorted(selected)),
                 rows=len(p.train), warm=len(p.users), warm_sha256=evaluation.digest(p.users),
                 candidates=len(p.catalog), catalog_sha256=evaluation.digest(p.catalog),
                 positive_pairs=raw_pairs,
                 multi_pairs=len(p.train.loc[p.mask, ["user_id","video_id"]].drop_duplicates()))
    return p, audit


def rank_all(p, plan):
    popularity = vk_rankers.Ranker(p, "popularity")
    lists = {"popularity": {u: popularity.rank(u) for u in p.users}}
    for seed in plan["seeds"]:
        params = dict(plan["bpr"])
        epochs = params.pop("epochs")
        model = BPRMatrixFactorization(p.train, p.catalog, p.mask, seed=seed, **params)
        for _ in range(epochs):
            model.train_epoch()
        lists[str(seed)] = {u: model.rank(u, plan["top_k"]) for u in p.users}
        print("frozen seed", seed, flush=True)
        del model
    return lists


def targets_for(p, frame, bounds):
    require(frame.week.between(*bounds).all(), "测试周错配。")
    catalog, warm = set(p.catalog), set(p.users)
    flow = Counter(dict(cold_user=0, cold_item=0, seen=0, duplicate=0, targets=0))
    positives = frame.loc[relevant(frame)]
    targets = defaultdict(set)
    for row in positives.itertuples():
        u, v = row.user_id, row.video_id
        if u not in warm:
            flow["cold_user"] += 1
        elif v not in catalog:
            flow["cold_item"] += 1
        elif v in p.seen[u]:
            flow["seen"] += 1
        elif v in targets[u]:
            flow["duplicate"] += 1
        else:
            targets[u].add(v)
            flow["targets"] += 1
    require(sum(flow.values()) == len(positives), "正例去向未闭合。")
    return {u: sorted(vs) for u, vs in targets.items()}, dict(rows=len(frame), positive=len(positives), **flow)
