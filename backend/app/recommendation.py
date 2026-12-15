"""Train-only rankers and experiment orchestration using the shared evaluator."""
import heapq
import math
import time
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timezone

from sqlalchemy import select

from . import evaluation, storage
from .evaluation import relevant

PROTOCOL = "全局不同时间戳70/15/15划分，同时间戳不跨区；相关行为为观看>3秒或明确已知点赞；候选为训练曝光目录，验证和测试均只屏蔽训练期全部曝光；暖用户至少有2个不同训练相关视频；每用户评估该留出区全部不同的合格新视频正例，计算用户宏平均Recall/NDCG；训练历史冻结，不吸收验证反馈；全部合格用户共同评估。"


def split_data(frame):
    parts, valid_start, _ = evaluation.chronological_split(frame)
    return parts["train"], parts["test"], valid_start


class Recommender:
    def __init__(self, train, algorithm, cancel_check=None, *, positive_mask=None):
        if algorithm not in {"popularity", "itemknn"}:
            raise ValueError("不支持的内置推荐算法。")
        self.algorithm, self.cancel_check = algorithm, cancel_check
        positives = train.loc[relevant(train) if positive_mask is None else positive_mask]
        self.popularity = Counter(positives.video_id)
        self.catalog = sorted(train.video_id.unique())
        self.user_items, self.item_users = defaultdict(set), defaultdict(set)
        self.history, self.seen = defaultdict(list), defaultdict(set)
        self.neighbors = {}
        self.meta = train.drop_duplicates("video_id", keep="last").set_index("video_id").to_dict("index")
        for index, row in enumerate(train.itertuples()):
            if cancel_check and index % 1000 == 0:
                cancel_check()
            self.seen[row.user_id].add(row.video_id)
        for row in positives.itertuples():
            self.user_items[row.user_id].add(row.video_id)
            self.item_users[row.video_id].add(row.user_id)
            self.history[row.user_id].append(row.video_id)
        self.popularity_order = sorted(self.catalog, key=lambda item: (-self.popularity[item], item))

    def nearest(self, item):
        if item not in self.neighbors:
            cooccurrence = Counter()
            for user in self.item_users[item]:
                cooccurrence.update(self.user_items[user] - {item})
            scores = ((candidate, count / math.sqrt(len(self.item_users[item]) * len(self.item_users[candidate])))
                for candidate, count in cooccurrence.items())
            self.neighbors[item] = heapq.nsmallest(50, scores, key=lambda pair: (-pair[1], pair[0]))
        return self.neighbors[item]

    def context_items(self, user_id):
        return list(dict.fromkeys(reversed(self.history.get(user_id, []))))[:50]

    def similarity_scores(self, user_id):
        if self.cancel_check:
            self.cancel_check()
        seen, scores = self.seen.get(user_id, set()), Counter()
        if self.algorithm == "itemknn":
            for item in self.context_items(user_id):
                for candidate, score in self.nearest(item):
                    if candidate not in seen:
                        scores[candidate] += score
        return scores

    def rank(self, user_id, top_k):
        scores = self.similarity_scores(user_id)
        seen = self.seen.get(user_id, set())
        ranked = heapq.nsmallest(top_k, scores, key=lambda item: (-scores[item], -self.popularity[item], item))
        selected = set(ranked)
        for video in self.popularity_order:
            if len(ranked) >= top_k:
                break
            if video not in seen and video not in selected:
                ranked.append(video)
                selected.add(video)
        return [{"video_id": video, "score": float(scores[video]) if self.algorithm == "itemknn" else float(self.popularity[video]),
            "method": "item_similarity" if scores[video] else "popularity_fallback" if self.algorithm == "itemknn" else "popularity",
            "similarity_score": float(scores[video]), "train_positive_count": self.popularity[video]} for video in ranked]


def snapshot_dataset(engine, dataset):
    with engine.connect() as conn:
        manifest = conn.scalar(select(storage.versions.c.manifest).where(
            storage.versions.c.dataset_id == dataset["id"], storage.versions.c.version == dataset["version"]))
    if not manifest:
        raise ValueError("当前数据版本缺少不可变快照清单；请先重新导入版本化数据。")
    return {**dataset, "snapshot_sha256": manifest["snapshot_sha256"]}


def construct_result(plan, dataset, algorithm, seed, started, validation, test, training_config=None, logs=None):
    config = {"top_k": plan.protocol["top_k"], "seed": seed, "dataset_version": dataset["version"],
        "source_quality": plan.protocol["source"]["source_quality"], "snapshot_sha256": plan.protocol["source"]["snapshot_sha256"],
        "time_cutoff": plan.protocol["split"]["valid_start"], "train_rows": len(plan.train), "valid_rows": len(plan.valid), "test_rows": len(plan.test),
        "train_positive_rows": int(relevant(plan.train).sum()), "test_positive_rows": int(relevant(plan.test).sum()),
        "relevance": plan.protocol["relevance"], "exclude_seen": plan.protocol["seen_filter"],
        "evaluated_users": len(plan.users["test"]), "eligible_users": len(plan.users["test"]), "candidate_items": len(plan.catalog),
        "cold_item_events_excluded": plan.protocol["counts"]["test"]["cold_item_events"],
        "evaluation_protocol": plan.protocol, "protocol_fingerprint": plan.fingerprint,
        "evaluation_diagnostics": plan.protocol["counts"], "validation_metrics": validation["metrics"],
        "training": training_config or {}}
    name = {"popularity": "热门推荐", "itemknn": "ItemKNN", "bpr": "BPR-MF",
            "hybrid": "混合推荐", "diverse": "多样性重排", "lightgbm_rank": "LightGBM 排序"}.get(algorithm, algorithm)
    return {"id": uuid.uuid4().hex, "name": f"{name} · Top {plan.protocol['top_k']}",
        "dataset_id": dataset["id"], "algorithm": algorithm, "status": "completed", "config": config, "metrics": test["metrics"],
        "created_at": datetime.now(timezone.utc).isoformat(), "duration_seconds": round(time.perf_counter() - started, 3),
        "protocol": PROTOCOL,
        "logs": [f"数据版本 {dataset['version']}；快照 {plan.protocol['source']['snapshot_sha256']}",
            f"训练 {len(plan.train):,} / 验证 {len(plan.valid):,} / 测试 {len(plan.test):,} 条事件，同时间戳不跨区。",
            f"测试 {len(plan.users['test']):,} 位共同合格用户，{plan.protocol['counts']['test']['target_events']:,} 个不同用户-目标对，全候选 {len(plan.catalog):,}。",
            "多目标用户宏平均；验证和测试均冻结训练历史，仅过滤训练曝光；用户bootstrap不涵盖训练或来源不确定性。",
            "来源状态仍待上游核验；结果不是线上CTR提升或因果证据。", *(logs or [])],
        "_evaluation": {"protocol": plan.protocol, "validation": validation, "test": test}}


def persist_result(engine, result, cancel_check=None):
    from .experiment_artifacts import save_artifact
    if cancel_check:
        cancel_check()
    result["config"]["artifact"] = save_artifact(result, result["_evaluation"])
    if cancel_check:
        cancel_check()
    public = {key: value for key, value in result.items() if not key.startswith("_")}
    with engine.begin() as conn:
        conn.execute(storage.experiments.insert().values(**public))
    return public


def run_experiment(engine, frame, dataset, algorithm, top_k, seed, persist=True, cancel_check=None, progress=None):
    started = time.perf_counter()
    if len(frame) < 20 or frame.user_id.nunique() < 2:
        raise ValueError("实验至少需要20条事件及2位用户。")
    if cancel_check:
        cancel_check()
    dataset = snapshot_dataset(engine, dataset)
    plan = evaluation.prepare_protocol(frame, dataset, top_k=top_k)
    if not plan.users["test"]:
        raise ValueError("时间切分后没有可评估测试用户：需至少2个不同训练相关视频，及训练目录内的新目标；请扩大样本。")
    if progress:
        progress(f"拟合 {len(plan.train):,} 条训练记录")
    training = {"max_history_items": 50, "neighbors": 50} if algorithm == "itemknn" else {"popularity": "train relevant event count"}
    if algorithm in ("hybrid", "diverse", "lightgbm_rank"):
        from .ranking_models import fit
        model, training = fit(plan, algorithm, seed, cancel_check)
    else:
        model = Recommender(plan.train, algorithm, cancel_check)
    if progress:
        progress(f"验证集 · {len(plan.users['valid']):,} 位用户")
    validation = evaluation.evaluate_rankings(plan, model, split="valid", cancel_check=cancel_check)
    if progress:
        progress(f"测试集 · {len(plan.users['test']):,} 位用户")
    test = evaluation.evaluate_rankings(plan, model, split="test", cancel_check=cancel_check)
    if progress:
        progress("保存逐用户榜单与实验凭证")
    result = construct_result(plan, dataset, algorithm, seed, started, validation, test,
        training_config=training)
    return persist_result(engine, result, cancel_check) if persist else result


def recommend(frame, user_id, top_k, algorithm="itemknn"):
    train, _, _ = split_data(frame)
    model = Recommender(train, algorithm)
    items = []
    for entry in model.rank(user_id, top_k):
        meta = model.meta[entry["video_id"]]
        if entry["method"] == "item_similarity":
            contributions = [(score, seen) for seen in model.context_items(user_id)
                             for candidate, score in model.nearest(seen) if candidate == entry["video_id"]]
            score, seen = max(contributions)
            reason = (f"训练期有 {len(contributions)} 个相关视频贡献相似度，"
                      f"其中视频 {seen} 贡献最高（{score:.3f}），总分 {entry['similarity_score']:.3f}。")
        else:
            method = ("没有可用的物品相似度，回退为训练期热度" if entry["method"] == "popularity_fallback"
                      else "按训练期热度排序")
            reason = f"{method}。训练期有 {entry['train_positive_count']} 条相关行为。"
        items.append({**entry, "category": meta["category"], "title": meta["title"], "reason": reason})
    return {"user_id": user_id, "algorithm": algorithm, "items": items}
