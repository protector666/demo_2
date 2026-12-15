"""Full-catalog rankers. Fitting never reads the outer validation/test partitions."""
from collections import Counter
import hashlib

import numpy as np
import pandas as pd

from . import evaluation
from .recommendation import Recommender

WEIGHTS = (0.55, 0.30, 0.15)
FEATURES = ["knn", "log_positives", "category_share", "log_views", "log_duration", "duration_missing"]
POOL = 100
PENALTY = 0.30


def top_indices(scores, k):
    """Keep score ties in ascending catalog order, including ties at the cut."""
    count = min(k, int(np.isfinite(scores).sum()))
    if not count:
        return np.array([], dtype=int)
    cutoff = np.partition(scores, -count)[-count]
    above = np.flatnonzero(scores > cutoff)
    same = np.flatnonzero(scores == cutoff)[:count - len(above)]
    return np.r_[above[np.argsort(-scores[above], kind="stable")], same]


class Catalog:
    def __init__(self, train, cancel=None, mask=None):
        self.train = train
        self.knn = Recommender(train, "itemknn", cancel, positive_mask=mask)
        self.items = tuple(self.knn.catalog)
        self.index = {v: i for i, v in enumerate(self.items)}
        meta = train.drop_duplicates("video_id", keep="last").set_index("video_id").loc[list(self.items)]
        categories = meta["category"].fillna("").astype(str) if "category" in meta else pd.Series("", index=meta.index)
        self.categories, self.labels = pd.factorize(categories, sort=True)
        self.duration = pd.to_numeric(meta.get("duration", pd.Series(np.nan, index=meta.index)), errors="coerce").to_numpy(float)
        self.missing = ~np.isfinite(self.duration) | (self.duration <= 0)
        self.pop = np.log1p([self.knn.popularity[v] for v in self.items])
        self.log_views = np.log1p(train.video_id.value_counts().reindex(self.items).to_numpy())
        self.all_ids = np.arange(len(self.items))

    def seen(self, uid):
        return [self.index[v] for v in self.knn.seen.get(uid, ())]

    def signals(self, uid, ids):
        pairs = self.knn.similarity_scores(uid)
        knn = np.zeros(len(self.items))
        for video, score in pairs.items():
            knn[self.index[video]] = score
        history = self.knn.history.get(uid, ())
        counts = Counter(self.categories[self.index[v]] for v in history)
        shares = np.array([counts[i] / max(1, len(history)) if name not in ("", "未分类") else 0.
                           for i, name in enumerate(self.labels)])
        return knn[ids], self.pop[ids], shares[self.categories[ids]]

    def features(self, uid, ids):
        duration = np.where(self.missing[ids], 0., self.duration[ids])
        return np.column_stack([*self.signals(uid, ids), self.log_views[ids], np.log1p(duration), self.missing[ids]])


class Hybrid:
    def __init__(self, catalog):
        self.catalog = catalog

    def rank(self, uid, top_k):
        c = self.catalog
        knn, pop, share = c.signals(uid, c.all_ids)
        scores = WEIGHTS[0] * knn / (1 + knn) + WEIGHTS[1] * pop / max(1., c.pop.max()) + WEIGHTS[2] * share
        scores[c.seen(uid)] = -np.inf
        return [c.items[i] for i in top_indices(scores, top_k)]


class Diverse:
    def __init__(self, hybrid, metadata, cancel=None):
        self.hybrid, self.metadata, self.cancel = hybrid, metadata, cancel

    def rank(self, uid, top_k):
        from research.diversity import rerank
        return rerank(self.hybrid.rank(uid, POOL), self.metadata, PENALTY, top_k, self.cancel)


def training_queries(train, seed, cancel):
    # Earlier 70% of distinct train times provide features. The remaining train
    # times provide targets only. No holding out rows from the outer validation set.
    parts, cutoff, _ = evaluation.chronological_split(train)
    history = Catalog(parts["train"], cancel)
    tail = train.loc[train.event_time.ge(cutoff)]
    positive = tail.loc[evaluation.relevant(tail)]
    rng = np.random.default_rng(seed)
    samples, labels, groups = [], [], []
    for uid, rows in positive.groupby("user_id", sort=True):
        if cancel:
            cancel()
        if len(history.knn.user_items.get(uid, ())) < 2:
            continue
        seen = history.knn.seen[uid]
        targets = sorted(set(rows.video_id).intersection(history.index).difference(seen))
        if not targets:
            continue
        positives = [history.index[item] for item in targets]
        available = np.ones(len(history.items), dtype=bool)
        available[positives + history.seen(uid)] = False
        possible = np.flatnonzero(available)
        if not len(possible):
            continue
        negatives = rng.choice(possible, size=min(40, len(possible)), replace=False)
        ids = rng.permutation(np.r_[positives, negatives])
        samples.append(history.features(uid, ids))
        labels.extend(np.isin(ids, positives).astype(int).tolist())
        groups.append(len(ids))
    if len(groups) < 2:
        raise ValueError("训练段内至少需要两位有新目标且有对照候选的暖用户。")
    return np.vstack(samples), labels, groups, cutoff


class LambdaRank:
    def __init__(self, catalog, booster):
        self.catalog, self.booster = catalog, booster

    def rank(self, uid, top_k):
        c = self.catalog
        scores = self.booster.predict(c.features(uid, c.all_ids), num_threads=2)
        scores[c.seen(uid)] = -np.inf
        return [c.items[i] for i in top_indices(scores, top_k)]


def fit(plan, algorithm, seed, cancel=None, *, mask=None):
    if algorithm == "lightgbm_rank":
        try:
            import lightgbm as lgb
        except (ImportError, OSError) as exc:
            raise ValueError("排序需要可选依赖 research/requirements-lightgbm.txt。") from exc
        x, labels, groups, cutoff = training_queries(plan.train, seed, cancel)
        params = dict(objective="lambdarank", num_leaves=15, learning_rate=0.07, min_data_in_leaf=30,
                      seed=seed, num_threads=2, deterministic=True, force_col_wise=True, verbosity=-1)
        data = lgb.Dataset(x, label=labels, group=groups, feature_name=FEATURES)
        model = lgb.train(params, data, num_boost_round=30, callbacks=[lambda env: cancel()] if cancel else [])
        config = dict(params=params, rounds=30, features=FEATURES, version=lgb.__version__, inner_cutoff=cutoff,
                      groups=len(groups), pairs=len(labels), positives=sum(labels), negatives_per_user_cap=40,
                      model_sha256=hashlib.sha256(model.model_to_string().encode()).hexdigest(),
                      negative_rule="uniform catalog minus prefix exposures and tail positives, not verified dislikes")
        return LambdaRank(Catalog(plan.train, cancel), model), config
    if algorithm not in ("hybrid", "diverse"):
        raise ValueError("未知排序算法。")
    hybrid = Hybrid(Catalog(plan.train, cancel, mask))
    config = dict(weights=list(WEIGHTS), signals=["knn/(1+knn)", "normalized log1p positives", "category share"],
                  neighbors=50, history_items=50)
    if algorithm == "diverse":
        from research.diversity import fit_metadata
        metadata = fit_metadata(plan.train, plan.catalog)
        config.update(pool=POOL, penalty=PENALTY, redundancy="0.5 root Jaccard + 0.5 repeated author")
        return Diverse(hybrid, metadata, cancel), config
    return hybrid, config
