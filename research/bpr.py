"""Deterministic NumPy BPR matrix factorization, independent of web/storage code.

This local implementation optimizes log sigmoid(s(u,i)-s(u,j)) with L2
regularization. Unobserved training-catalog items are sampled assumptions,
not observed negative feedback. All training exposures are excluded as draws.
"""
from pathlib import Path

import numpy as np


class BPRMatrixFactorization:
    def __init__(self, train, catalog, positive_mask, *, factors=32,
                 regularization=.01, learning_rate=.03, batch_size=256, seed=42):
        if not 1 <= factors <= 128 or not 1 <= batch_size <= 4096:
            raise ValueError("BPR factors or batch_size outside supported range")
        if not np.isfinite(regularization) or not 0 <= regularization <= 1:
            raise ValueError("BPR regularization must be finite and in [0,1]")
        if not np.isfinite(learning_rate) or not 0 < learning_rate <= .2:
            raise ValueError("BPR learning_rate must be in (0,.2]")
        self.catalog = tuple(sorted(set(map(str, catalog))))
        self.users = tuple(sorted(set(train.user_id.astype(str))))
        if len(self.catalog) < 2 or not self.users:
            raise ValueError("BPR requires users and at least two training-catalog items")
        self.item_index = {item: index for index, item in enumerate(self.catalog)}
        self.user_index = {user: index for index, user in enumerate(self.users)}
        self.seen = {user: frozenset(group.video_id.astype(str))
                     for user, group in train.groupby(train.user_id.astype(str), sort=True)}
        if any(item not in self.item_index for values in self.seen.values() for item in values):
            raise ValueError("Training exposures must belong to the training-only catalog")
        self.config = {"factors": factors, "regularization": regularization,
                       "learning_rate": learning_rate, "batch_size": batch_size, "seed": seed}
        self.rng = np.random.default_rng(seed)
        self.user_factors = self.rng.normal(0, .05, (len(self.users), factors))
        self.item_factors = self.rng.normal(0, .05, (len(self.catalog), factors))
        self.item_bias = np.zeros(len(self.catalog), dtype=float)
        positives = train.loc[positive_mask, ["user_id", "video_id"]].astype(str).drop_duplicates()
        # Users who exposed the entire catalog have no eligible negative draw.
        eligible = positives.user_id.map(lambda user: len(self.seen[user]) < len(self.catalog))
        positives = positives.loc[eligible].sort_values(["user_id", "video_id"], kind="stable")
        self.pairs = np.asarray([(self.user_index[u], self.item_index[i])
                                 for u, i in positives.itertuples(index=False, name=None)], dtype=np.int64)
        if not len(self.pairs):
            raise ValueError("BPR has no training-positive pairs with unobserved candidates")
        self.seen_codes = np.asarray(sorted(self.user_index[user] * len(self.catalog) + self.item_index[item]
                                            for user, values in self.seen.items() for item in values), dtype=np.int64)
        self.epochs = 0
        self.losses = []
        self.cancel_check = None

    def negative_samples(self, users):
        users = np.asarray(users, dtype=np.int64)
        candidates = self.rng.integers(len(self.catalog), size=len(users))
        # Rejection sampling is uniform on each user's training-unobserved set.
        for _ in range(10000):
            codes = users * len(self.catalog) + candidates
            positions = np.searchsorted(self.seen_codes, codes)
            blocked = (positions < len(self.seen_codes)) & (self.seen_codes[np.minimum(positions, len(self.seen_codes)-1)] == codes)
            if not blocked.any():
                return candidates
            candidates[blocked] = self.rng.integers(len(self.catalog), size=int(blocked.sum()))
        raise ValueError("Negative sampler could not produce a valid draw; training catalog is too dense")

    def update_batch(self, users, positive_items, negative_items):
        """Synchronous sum of per-triplet SGD updates, including repeated IDs."""
        users, positive_items, negative_items = map(np.asarray, (users, positive_items, negative_items))
        u = self.user_factors[users].copy()
        pos = self.item_factors[positive_items].copy()
        neg = self.item_factors[negative_items].copy()
        pos_bias, neg_bias = self.item_bias[positive_items].copy(), self.item_bias[negative_items].copy()
        difference = np.einsum('ij,ij->i', u, pos-neg) + pos_bias-neg_bias
        gradient = np.exp(-np.logaddexp(0., difference))
        penalty, rate = self.config['regularization'], self.config['learning_rate']
        np.add.at(self.user_factors, users, rate * (gradient[:, None] * (pos-neg) - penalty*u))
        np.add.at(self.item_factors, positive_items, rate * (gradient[:, None] * u - penalty*pos))
        np.add.at(self.item_factors, negative_items, rate * (-gradient[:, None] * u - penalty*neg))
        np.add.at(self.item_bias, positive_items, rate * (gradient - penalty*pos_bias))
        np.add.at(self.item_bias, negative_items, rate * (-gradient - penalty*neg_bias))
        loss = np.logaddexp(0., -difference) + penalty/2 * (
            (u*u).sum(axis=1)+(pos*pos).sum(axis=1)+(neg*neg).sum(axis=1)+pos_bias**2+neg_bias**2)
        if not np.isfinite(loss).all():
            raise ValueError("BPR optimization became non-finite")
        return float(loss.mean())

    def train_epoch(self, cancel_check=None):
        order = self.rng.permutation(len(self.pairs))
        weighted_loss = 0.
        for start in range(0, len(order), self.config['batch_size']):
            if cancel_check:
                cancel_check()
            pairs = self.pairs[order[start:start+self.config['batch_size']]]
            negative = self.negative_samples(pairs[:, 0])
            loss = self.update_batch(pairs[:, 0], pairs[:, 1], negative)
            weighted_loss += loss * len(pairs)
        self.epochs += 1
        self.losses.append(weighted_loss/len(order))
        return self.losses[-1]

    def rank(self, user_id, top_k):
        if self.cancel_check:
            self.cancel_check()
        user_id = str(user_id)
        if user_id not in self.user_index:
            raise ValueError("BPR can only rank users known in training")
        # einsum avoids spawning a large BLAS thread pool for each small query.
        scores = np.einsum('ij,j->i', self.item_factors,
                           self.user_factors[self.user_index[user_id]], optimize=False) + self.item_bias
        if not np.isfinite(scores).all():
            raise ValueError("BPR score became non-finite")
        scores = scores.copy()
        scores[[self.item_index[item] for item in self.seen[user_id]]] = -np.inf
        eligible = np.flatnonzero(np.isfinite(scores))
        limit = min(int(top_k), len(eligible))
        if limit <= 0:
            return []
        # Argpartition alone has arbitrary membership at boundary ties. Choose
        # boundary ties by sorted video ID, then apply the same stable order.
        threshold = np.partition(scores[eligible], -limit)[-limit]
        above = np.flatnonzero(scores > threshold)
        ties = np.flatnonzero(scores == threshold)[:limit-len(above)]
        chosen = np.concatenate([above, ties])
        ordered = sorted(chosen, key=lambda index: (-float(scores[index]), self.catalog[index]))
        return [self.catalog[index] for index in ordered]

    def state(self):
        return {name: getattr(self, name).copy() for name in ['user_factors', 'item_factors', 'item_bias']}

    def restore(self, state):
        for name, values in state.items():
            if name not in {'user_factors', 'item_factors', 'item_bias'} or values.shape != getattr(self, name).shape:
                raise ValueError("BPR checkpoint shape does not match training mapping")
            setattr(self, name, values.copy())

    def save(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(path, users=np.asarray(self.users), items=np.asarray(self.catalog),
                            **self.state(), epochs=np.asarray(self.epochs),
                            losses=np.asarray(self.losses), factors=np.asarray(self.config['factors']))
