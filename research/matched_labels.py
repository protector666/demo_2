"""Training-only random controls matched to each user's positive-pair count.

BPR deduplicates user/video pairs, so this controls distinct positive pairs,
not positive event rows. Explicit feedback is mandatory in both the target
and its control; the remaining pairs are selected without using holdouts.
"""
from __future__ import annotations

import io
from collections import Counter, defaultdict

import numpy as np

from research.duration_calibration import (
    BEHAVIORS, known_positive, pair_set, sha_json, training_labels,
)

SCHEMA = 'per-user-pair-matched-control-v1'
VARIANTS = ('matched_duration', 'matched_combined')
RECIPES = {'matched_duration': ('duration', 'raw', ('liked',)),
           'matched_combined': ('combined', 'multi', BEHAVIORS)}


def _columns(pairs):
    ordered = sorted(pairs)
    return (np.asarray([user for user, _ in ordered], dtype=str),
            np.asarray([item for _, item in ordered], dtype=str))


def matched_training_labels(train, variant, seed, calibrator=None):
    """Return mask, evidence, train-fitted calibrator, and selection NPZ bytes.

    The same seed initializes pair selection and BPR. This defines a paired
    realization, rather than independently estimating random-mask variance.
    """
    if variant not in RECIPES:
        raise ValueError('Matched variant must be matched_duration or matched_combined')
    if isinstance(seed, bool) or not isinstance(seed, (int, np.integer)) or not 0 <= seed <= 2**32-1:
        raise ValueError('Matched selection seed must be an integer in 0..2**32-1')
    seed = int(seed)
    target_variant, pool_variant, mandatory_actions = RECIPES[variant]
    target_mask, target_evidence, calibrator = training_labels(train, target_variant, calibrator)
    pool_mask, pool_evidence, _ = training_labels(train, pool_variant, calibrator)
    mandatory_mask = np.logical_or.reduce([known_positive(train, action) for action in mandatory_actions])
    target_pairs, pool_pairs = pair_set(train, target_mask), pair_set(train, pool_mask)
    mandatory_pairs = pair_set(train, mandatory_mask)
    if not mandatory_pairs <= target_pairs <= pool_pairs:
        raise ValueError('Matched-control target and mandatory feedback must be subsets of the eligible pool')

    users = sorted(set(train['user_id'].astype(str)))
    target_counts, pool_counts, mandatory_counts = [Counter(user for user, _ in pairs)
                                                  for pairs in (target_pairs, pool_pairs, mandatory_pairs)]
    eligible = defaultdict(list)
    salt = f'{SCHEMA}/{variant}'
    for user, item in pool_pairs - mandatory_pairs:
        eligible[user].append(item)
    selected_pairs = set(mandatory_pairs)
    for user in users:
        needed = target_counts[user] - mandatory_counts[user]
        ranked = sorted(eligible[user], key=lambda item: (sha_json([salt, seed, user, item]), item))
        if not 0 <= needed <= len(ranked):
            raise ValueError(f'Cannot match the target positive-pair count for user {user!r}')
        selected_pairs.update((user, item) for item in ranked[:needed])

    # Retain only pool-positive events for chosen pairs, including duplicates.
    pairs_in_row_order = train[['user_id', 'video_id']].astype(str).itertuples(index=False, name=None)
    selected_mask = pool_mask & np.fromiter((pair in selected_pairs for pair in pairs_in_row_order),
                                          dtype=bool, count=len(train))
    observed_pairs = pair_set(train, selected_mask)
    selected_counts = Counter(user for user, _ in observed_pairs)
    if observed_pairs != selected_pairs or any(selected_counts[user] != target_counts[user] for user in users):
        raise ValueError('Matched-control selection did not preserve every per-user positive-pair count')
    if not mandatory_pairs <= observed_pairs or np.any(mandatory_mask & ~selected_mask):
        raise ValueError('Matched-control selection dropped mandatory explicit positive feedback')

    counts = {name: np.asarray([counter[user] for user in users], dtype=np.int64)
              for name, counter in [('target', target_counts), ('selected', selected_counts),
                                    ('pool', pool_counts), ('mandatory', mandatory_counts)]}
    count_rows = [[user, int(counts['target'][index]), int(counts['selected'][index]),
                   int(counts['pool'][index]), int(counts['mandatory'][index])]
                  for index, user in enumerate(users)]
    mask_rows = sorted([[str(row.user_id), str(row.video_id), float(row.event_time), bool(label)]
                        for row, label in zip(train.itertuples(), selected_mask)])
    selected_hash = sha_json([list(pair) for pair in sorted(selected_pairs)])
    mandatory_hash = sha_json([list(pair) for pair in sorted(mandatory_pairs)])
    evidence = {
        'schema': SCHEMA, 'variant': variant, 'target_variant': target_variant, 'pool_variant': pool_variant,
        'training_seed': seed, 'selection_seed': seed, 'selection_salt': salt,
        'selection_scope': 'training only; no validation/test rows, targets or scores used to choose labels',
        'selection_order': 'ascending SHA256 of canonical JSON [salt, seed, user_id, video_id]; video_id tie break',
        'matching_unit': 'distinct positive user/video pairs per user; event counts are not matched',
        'label_formula': 'pool-positive event AND its user/video pair is selected',
        'mandatory_actions': list(mandatory_actions), 'mandatory_positive_pairs': len(mandatory_pairs),
        'mandatory_positive_events': int(mandatory_mask.sum()), 'mandatory_pairs_retained': True,
        'pool_positive_events': int(pool_mask.sum()), 'pool_positive_pairs': len(pool_pairs),
        'target_positive_events': int(target_mask.sum()), 'target_positive_pairs': len(target_pairs),
        'selected_positive_events': int(selected_mask.sum()), 'selected_positive_pairs': len(selected_pairs),
        'target_overlap_pairs': len(target_pairs & selected_pairs),
        'per_user_counts_match': True, 'matched_training_users': len(users),
        'users_with_zero_positive_pairs': int((counts['target'] == 0).sum()),
        'users_with_one_positive_pair': int((counts['target'] == 1).sum()),
        'users_with_at_least_two_positive_pairs': int((counts['target'] >= 2).sum()),
        'target_train_label_sha256': target_evidence['train_label_sha256'],
        'target_train_pair_sha256': target_evidence['train_pair_sha256'],
        'pool_train_label_sha256': pool_evidence['train_label_sha256'],
        'pool_train_pair_sha256': pool_evidence['train_pair_sha256'],
        'train_label_sha256': sha_json(mask_rows), 'train_pair_sha256': selected_hash,
        'mandatory_pair_sha256': mandatory_hash, 'per_user_count_sha256': sha_json(count_rows),
        'no_dislike_filter': True, 'evaluation_targets_unchanged': True,
        'calibration_summary': calibrator.summary(),
        'interpretation_limit': 'selection seed equals training seed; paired realizations do not independently isolate random-mask variance',
    }
    archive = io.BytesIO()
    fields = {'schema': np.asarray(SCHEMA), 'variant': np.asarray(variant),
              'selection_seed': np.asarray(seed), 'selection_salt': np.asarray(salt),
              'target_variant': np.asarray(target_variant), 'pool_variant': np.asarray(pool_variant),
              'users': np.asarray(users, dtype=str),
              **{f'{name}_pair_counts': value for name, value in counts.items()},
              **{name: np.asarray(evidence[name]) for name in (
                  'train_label_sha256', 'train_pair_sha256', 'target_train_pair_sha256',
                  'pool_train_pair_sha256', 'mandatory_pair_sha256', 'per_user_count_sha256')}}
    for name, pairs in [('selected', selected_pairs), ('target', target_pairs), ('mandatory', mandatory_pairs)]:
        fields[f'{name}_users'], fields[f'{name}_items'] = _columns(pairs)
    np.savez_compressed(archive, **fields)
    return selected_mask, evidence, calibrator, archive.getvalue()
