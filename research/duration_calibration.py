"""Training-only duration ECDF labels for a fixed-target ranking ablation.

The operational label is not a causal duration correction. Inclusive ECDF
ties are retained together, so selected event share need not equal 25%.
"""
from __future__ import annotations

import hashlib
import io
import json
from collections import Counter

import numpy as np
import pandas as pd

SCHEMA = 'duration-ecdf-label-v1'
QUANTILE = .75
MINIMUM_WATCH = 3.
BEHAVIORS = ('liked', 'commented', 'shared', 'followed', 'collected')
VARIANTS = ('duration', 'multi', 'combined')


def sha_json(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    allow_nan=False, separators=(',', ':')).encode()).hexdigest()


def _numbers(frame):
    duration = pd.to_numeric(frame['duration'], errors='coerce').to_numpy(dtype=float)
    watch = pd.to_numeric(frame['watch_time'], errors='coerce').to_numpy(dtype=float)
    if not len(frame) or not np.isfinite(duration).all() or not np.isfinite(watch).all():
        raise ValueError('Calibration needs nonempty finite duration/watch training rows')
    if (duration <= 0).any() or (watch < 0).any():
        raise ValueError('Calibration needs positive duration and nonnegative watch time')
    with np.errstate(over='ignore'):
        ratio = np.minimum(watch / duration, 1.)
    return duration, watch, ratio


def known_positive(frame, action):
    """Only an explicitly known true feedback flag contributes a label."""
    if action not in frame or 'known_fields' not in frame:
        return np.zeros(len(frame), dtype=bool)
    def is_known(value):
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError:
                return False
        return isinstance(value, dict) and value.get(action) is True
    values = frame[action].fillna('').astype(str).str.strip().str.lower().isin(['true', '1', '1.0', 'yes']).to_numpy()
    return values & frame['known_fields'].map(is_known).to_numpy(dtype=bool)


def _histogram(values):
    unique, counts = np.unique(values, return_counts=True)
    return unique, counts.astype(np.int64)


def _cdf(histogram, values):
    references, counts = histogram
    locations = np.searchsorted(references, values, side='right') - 1
    cumulative = counts.cumsum()
    return np.where(locations >= 0, cumulative[np.maximum(locations, 0)] / counts.sum(), 0.)


class DurationCalibrator:
    def __init__(self, train, *, min_support=100):
        if not isinstance(min_support, int) or min_support < 1:
            raise ValueError('min_support must be a positive integer')
        duration, _, ratio = _numbers(train)
        self.min_support, self.fit_rows = min_support, len(train)
        self.quantiles = np.quantile(duration, [0., .25, .5, .75, 1.])
        self.edges = np.unique(self.quantiles[1:-1])
        # Outer extrema are metadata, not extra empty bucket boundaries.
        self.edges = self.edges[(self.edges > duration.min()) & (self.edges < duration.max())]
        groups = np.searchsorted(self.edges, duration, side='right')
        self.global_histogram = _histogram(ratio)
        self.histograms = [_histogram(ratio[groups == group]) for group in range(len(self.edges)+1)]
        self.supports = [int((groups == group).sum()) for group in range(len(self.histograms))]
        self.replay_events = int((pd.to_numeric(train.watch_time).to_numpy(dtype=float) > duration).sum())

    def transform(self, frame):
        duration, _, ratio = _numbers(frame)
        groups = np.searchsorted(self.edges, duration, side='right')
        result = np.zeros(len(frame), dtype=float)
        for group, support in enumerate(self.supports):
            take = groups == group
            if not take.any():
                continue
            reference = self.histograms[group] if support >= self.min_support else self.global_histogram
            result[take] = _cdf(reference, ratio[take])
        return result

    def summary(self):
        bins = []
        for index, (histogram, support) in enumerate(zip(self.histograms, self.supports)):
            values, counts = histogram
            at_one = int(counts[values == 1.].sum())
            bins.append({'bin': index, 'support': support,
                         'fallback_to_global': support < self.min_support,
                         'ratio_one_tie_events': at_one,
                         'ratio_one_tie_share': at_one/support if support else 0.})
        return {'schema': SCHEMA, 'fit_scope': 'training events only', 'fit_rows': self.fit_rows,
                'duration_quantiles': self.quantiles.tolist(), 'duration_inner_edges': self.edges.tolist(),
                'min_bin_support': self.min_support, 'bins': bins, 'raw_replay_events': self.replay_events,
                'ratio_definition': 'min(watch_time/duration,1)',
                'percentile_definition': 'count(training capped ratios <= current ratio) / training reference support',
                'tie_policy': 'inclusive upper ECDF; ties kept together, retained fraction need not be 25%',
                'fallback': 'global training ECDF for bins with fewer than min_bin_support events'}

    def archive(self):
        fields = {'schema': np.asarray(SCHEMA), 'duration_inner_edges': self.edges,
                  'duration_quantiles': self.quantiles, 'fit_rows': np.asarray(self.fit_rows),
                  'min_bin_support': np.asarray(self.min_support),
                  'global_ratio_values': self.global_histogram[0],
                  'global_ratio_counts': self.global_histogram[1]}
        for index, histogram in enumerate(self.histograms):
            fields[f'bin_{index}_ratio_values'] = histogram[0]
            fields[f'bin_{index}_ratio_counts'] = histogram[1]
        output = io.BytesIO()
        np.savez_compressed(output, **fields)
        return output.getvalue()


def pair_set(train, mask):
    return set(train.loc[mask, ['user_id', 'video_id']].astype(str).itertuples(index=False, name=None))


def training_labels(train, variant, calibrator=None):
    if variant not in ('raw', *VARIANTS):
        raise ValueError('Unknown training-label ablation variant')
    calibrator = calibrator or DurationCalibrator(train)
    _, watch, _ = _numbers(train)
    action_masks = {action: known_positive(train, action) for action in BEHAVIORS}
    raw = (watch > MINIMUM_WATCH) | action_masks['liked']
    relative = ((watch > MINIMUM_WATCH) & (calibrator.transform(train) >= QUANTILE)) | action_masks['liked']
    positives = relative.copy() if variant in ('duration', 'combined') else raw.copy()
    if variant in ('multi', 'combined'):
        positives |= np.logical_or.reduce(list(action_masks.values()))
    raw_pairs, selected_pairs = pair_set(train, raw), pair_set(train, positives)
    mask_rows = [[str(row.user_id), str(row.video_id), float(row.event_time), bool(label)]
                 for row, label in zip(train.itertuples(), positives)]
    mask_rows.sort(key=lambda row: (row[0], row[1], row[2]))
    pair_list = [list(pair) for pair in sorted(selected_pairs)]
    summary = {'schema': 'duration-behavior-2x2-v1', 'variant': variant,
               'factors': {'duration_calibration': variant in ('duration', 'combined'),
                           'multibehavior': variant in ('multi', 'combined')},
               'quantile': QUANTILE, 'minimum_watch_seconds': MINIMUM_WATCH,
               'quantile_selection': 'fixed before primary experiment; not tuned on validation or test',
               'label_formula': ('(watch>3 AND duration_ECDF>=.75) OR known_liked' if variant in ('duration','combined')
                                 else 'watch>3 OR known_liked') + (' OR known_comment/share/follow/collect' if variant in ('multi','combined') else ''),
               'raw_positive_events': int(raw.sum()), 'selected_positive_events': int(positives.sum()),
               'retained_positive_events': int((raw & positives).sum()),
               'dropped_positive_events': int((raw & ~positives).sum()),
               'added_positive_events': int((~raw & positives).sum()),
               'raw_positive_pairs': len(raw_pairs), 'selected_positive_pairs': len(selected_pairs),
               'retained_positive_pairs': len(raw_pairs & selected_pairs),
               'dropped_positive_pairs': len(raw_pairs - selected_pairs),
               'added_positive_pairs': len(selected_pairs - raw_pairs),
               'known_action_positive_events': {action:int(mask.sum()) for action,mask in action_masks.items()},
               'train_label_sha256': sha_json(mask_rows), 'train_pair_sha256': sha_json(pair_list),
               'no_dislike_filter': True, 'evaluation_targets_unchanged': True,
               'calibration_summary': calibrator.summary()}
    return positives, summary, calibrator


def retained_history_diagnostics(plan, mask):
    pairs = pair_set(plan.train, mask)
    counts = Counter(user for user, _ in pairs)
    return {split: {'evaluated_users': len(plan.users[split]),
                    'users_with_zero_training_positive_pairs': sum(counts[user] == 0 for user in plan.users[split]),
                    'users_with_one_training_positive_pair': sum(counts[user] == 1 for user in plan.users[split]),
                    'users_with_at_least_two_training_positive_pairs': sum(counts[user] >= 2 for user in plan.users[split])}
            for split in ('valid', 'test')}
