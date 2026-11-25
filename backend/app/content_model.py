"""Deterministic character TF-IDF and train-positive content profiles."""
import math
import re
import unicodedata
from array import array
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import sparse

from .evaluation import relevant

SOURCE_BYTES = Path(__file__).read_bytes()
RULES = {"ngram_range": [2, 4], "max_chars_per_document": 500, "min_df": 2, "max_features": 12000,
    "term_selection": "total frequency descending, Unicode term ascending",
    "tf": "1+ln(count)", "idf": "ln((1+n_docs)/(1+df))+1", "item_norm": "L2",
    "profile": "mean of distinct relevant train item vectors, then L2",
    "metadata": "earliest nonempty title+tags observed in train only",
    "popularity": "distinct relevant train users per video",
    "tie_break": "cosine descending, popularity descending, video string ID ascending",
    "fallback": "zero profile uses popularity; zero score ties use popularity",
    "hyperparameter_selection": "none; fixed preregistered baseline", "test_used_for_fitting": False,
    "budgets": {"events": 200000, "items": 60000, "characters": 5000000, "terms": 2000000,
        "item_nnz": 6000000, "profile_nnz": 12000000}}


def text(value):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(value)).casefold()).strip()[:RULES["max_chars_per_document"]]


def grams(document):
    return Counter(document[start:start + size] for size in range(2, 5) for start in range(len(document) - size + 1))


def metadata(train, catalog):
    selected, variants = {}, defaultdict(set)
    for row in train.sort_values(["event_time", "user_id", "video_id"], kind="stable").itertuples():
        title = "" if pd.isna(row.title) else str(row.title)
        tags = "" if pd.isna(row.tags) else str(row.tags)
        document = text(title + " " + tags)
        variants[row.video_id].add(document)
        if row.video_id not in selected or (not selected[row.video_id]["document"] and document):
            selected[row.video_id] = {"video_id": row.video_id, "document": document,
                "event_time": float(row.event_time), "user_id": row.user_id,
                "source_row_ids": row.source_row_ids if hasattr(row, "source_row_ids") else []}
    return [{**selected[item], "distinct_train_documents": len(variants[item])} for item in catalog]


def features(documents):
    if len(documents) > RULES["budgets"]["items"] or sum(map(len, documents)) > RULES["budgets"]["characters"]:
        raise ValueError("内容文档超过项目或字符预算。")
    frequency, document_frequency = Counter(), Counter()
    for document in documents:
        counts = grams(document)
        frequency.update(counts)
        document_frequency.update(counts.keys())
        if len(frequency) > RULES["budgets"]["terms"]:
            raise ValueError("不同gram超过预算。")
    vocabulary = sorted((term for term in frequency if document_frequency[term] >= RULES["min_df"]),
        key=lambda term: (-frequency[term], term))[:RULES["max_features"]]
    indices = {term: index for index, term in enumerate(vocabulary)}
    df = np.asarray([document_frequency[term] for term in vocabulary], dtype=np.int64)
    idf = np.log((1 + len(documents)) / (1 + df)) + 1
    data, columns, pointers = array("d"), array("i"), array("i", [0])
    for document in documents:
        values = sorted((indices[term], (1 + math.log(count)) * idf[indices[term]]) for term, count in grams(document).items() if term in indices)
        norm = math.sqrt(math.fsum(value * value for _, value in values))
        for index, value in values:
            columns.append(index); data.append(value / norm)
        pointers.append(len(data))
        if len(data) > RULES["budgets"]["item_nnz"]:
            raise ValueError("项目稀疏向量超过预算。")
    matrix = sparse.csr_matrix((np.frombuffer(data, dtype=np.float64), np.frombuffer(columns, dtype=np.int32),
        np.frombuffer(pointers, dtype=np.int32)), shape=(len(documents), len(vocabulary)))
    return matrix, vocabulary, df, idf


class ContentModel:
    def __init__(self, plan):
        if len(plan.train) > RULES["budgets"]["events"]:
            raise ValueError("训练事件超过内容基线预算。")
        self.catalog, self.seen = plan.catalog, plan.seen
        self.meta = metadata(plan.train, self.catalog)
        self.matrix, self.vocabulary, self.df, self.idf = features([row["document"] for row in self.meta])
        self.positives = defaultdict(set)
        for row in plan.train.loc[relevant(plan.train)].itertuples():
            self.positives[row.user_id].add(row.video_id)
        self.users = sorted(plan.train.user_id.unique())
        item_index = {item: index for index, item in enumerate(self.catalog)}
        self.user_index = {user: index for index, user in enumerate(self.users)}
        counts, row_indices, column_indices, data = Counter(), [], [], []
        for user in self.users:
            items = sorted(self.positives[user])
            for item in items:
                counts[item] += 1
                row_indices.append(self.user_index[user]); column_indices.append(item_index[item]); data.append(1 / len(items))
        incidence = sparse.csr_matrix((data, (row_indices, column_indices)), shape=(len(self.users), len(self.catalog)))
        profiles = incidence @ self.matrix
        if profiles.nnz > RULES["budgets"]["profile_nnz"]:
            raise ValueError("用户画像稀疏向量超过预算。")
        norms = np.sqrt(np.asarray(profiles.multiply(profiles).sum(axis=1)).ravel())
        self.profiles = sparse.diags(np.divide(1, norms, out=np.zeros_like(norms), where=norms > 0)) @ profiles
        self.profiles = self.profiles.tocsr(); self.profiles.sort_indices()
        self.popularity = np.asarray([counts[item] for item in self.catalog], dtype=np.int64)
        self.popularity_order = np.lexsort((np.arange(len(self.catalog)), -self.popularity))
        self.profile_nonzero = {user: bool(self.profiles.getrow(index).nnz) for user, index in self.user_index.items()}

    def rank(self, user, top_k, *, popularity=False):
        if not 1 <= top_k <= 100:
            raise ValueError("Top-K必须为1至100。")
        if popularity or not self.profile_nonzero.get(user, False):
            order = self.popularity_order
        else:
            scores = np.asarray((self.matrix @ self.profiles.getrow(self.user_index[user]).T).toarray()).ravel()
            order = np.lexsort((np.arange(len(self.catalog)), -self.popularity, -scores))
        seen = self.seen.get(user, frozenset())
        result = []
        for index in order:
            item = self.catalog[int(index)]
            if item not in seen:
                result.append(item)
                if len(result) == top_k:
                    break
        return result


class Popularity:
    def __init__(self, model):
        self.model = model

    def rank(self, user, top_k):
        return self.model.rank(user, top_k, popularity=True)
