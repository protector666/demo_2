import hashlib
import io
import json
import unittest
from collections import Counter
from unittest.mock import patch

import numpy as np
import pandas as pd

from research.bpr import BPRMatrixFactorization
from research.duration_calibration import known_positive, pair_set, training_labels
from research.matched_labels import matched_training_labels
from research.run_matched import execute_matched


def label_fixture():
    rows = []
    for user in ('a', 'b', 'c'):
        for item, watch in enumerate([1., 4., 5., 6., 7., 8., 9., 10.]):
            rows.append({'user_id': user, 'video_id': f'{user}{item}', 'event_time': len(rows),
                         'duration': 10., 'watch_time': watch,
                         'liked': user == 'a' and item == 0, 'shared': user == 'b' and item == 0,
                         'collected': user == 'c' and item == 0,
                         'known_fields': {'liked': True, 'shared': True, 'collected': True}})
    for user, liked in [('zero', False), ('one', True)]:
        rows.append({'user_id': user, 'video_id': user, 'event_time': len(rows),
                     'duration': 10., 'watch_time': 1., 'liked': liked,
                     'shared': False, 'collected': False,
                     'known_fields': {'liked': True, 'shared': True, 'collected': True}})
    # The selected mandatory a/a0 pair has two pool-positive events and one
    # nonpositive exposure: pair matching must not promote that exposure.
    for watch in (4., 0.):
        row = dict(rows[0], event_time=len(rows), watch_time=watch, liked=False)
        rows.append(row)
    return pd.DataFrame(rows)


def protocol_fixture():
    rows = []
    for timestamp in range(1, 21):
        for user in ('a', 'b'):
            item = (('1', '2')[timestamp % 2] if user == 'a' else ('3', '4')[timestamp % 2]) if timestamp <= 14 else ('3' if user == 'a' else '1')
            rows.append({'user_id': user, 'video_id': item, 'event_time': timestamp,
                         'duration': 10. if timestamp <= 14 else 100000., 'watch_time': 5.,
                         'liked': False, 'shared': False, 'known_fields': {'liked': True, 'shared': True}})
    return pd.DataFrame(rows)


class MatchedTests(unittest.TestCase):
    def test_distinct_pair_counts_match_every_user_and_mandatory_feedback_is_retained(self):
        frame = label_fixture()
        for variant, target, pool, actions in [
            ('matched_duration', 'duration', 'raw', ('liked',)),
            ('matched_combined', 'combined', 'multi', ('liked', 'commented', 'shared', 'followed', 'collected')),
        ]:
            with self.subTest(variant=variant):
                mask, evidence, _, payload = matched_training_labels(frame, variant, 42)
                target_mask, _, _ = training_labels(frame, target)
                pool_mask, _, _ = training_labels(frame, pool)
                selected = pair_set(frame, mask)
                target_counts = Counter(user for user, _ in pair_set(frame, target_mask))
                selected_counts = Counter(user for user, _ in selected)
                self.assertEqual(selected_counts, target_counts)
                self.assertEqual(selected_counts['zero'], 0)
                self.assertEqual(selected_counts['one'], 1)
                self.assertTrue(selected <= pair_set(frame, pool_mask))
                mandatory = np.logical_or.reduce([known_positive(frame, action) for action in actions])
                self.assertTrue(mask[mandatory].all())
                self.assertFalse(mask[-1])
                self.assertTrue(mask[-2])
                self.assertTrue(evidence['per_user_counts_match'])
                with np.load(io.BytesIO(payload), allow_pickle=False) as saved:
                    self.assertEqual(saved['users'].tolist(), ['a', 'b', 'c', 'one', 'zero'])
                    self.assertEqual(saved['target_pair_counts'].tolist(), saved['selected_pair_counts'].tolist())

    def test_exact_hash_ranking_uses_only_eligible_nonmandatory_pairs(self):
        frame = label_fixture()
        mask, evidence, _, _ = matched_training_labels(frame, 'matched_duration', 7)
        target_mask, _, _ = training_labels(frame, 'duration')
        pool_mask, _, _ = training_labels(frame, 'raw')
        mandatory = pair_set(frame, known_positive(frame, 'liked'))
        pool = pair_set(frame, pool_mask)
        target_counts = Counter(user for user, _ in pair_set(frame, target_mask))
        expected = set(mandatory)
        for user in frame.user_id.unique():
            eligible = [item for owner, item in pool - mandatory if owner == user]
            def rank(item):
                value = [evidence['selection_salt'], 7, user, item]
                encoded = json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     allow_nan=False, separators=(',', ':')).encode('utf8')
                return hashlib.sha256(encoded).hexdigest(), item
            needed = target_counts[user] - sum(owner == user for owner, _ in mandatory)
            expected.update((user, item) for item in sorted(eligible, key=rank)[:needed])
        self.assertEqual(pair_set(frame, mask), expected)

    def test_selection_is_order_independent_and_changes_across_seeds(self):
        frame = label_fixture()
        left, first, _, payload = matched_training_labels(frame, 'matched_combined', 42)
        _, reordered, _, reordered_payload = matched_training_labels(frame.sample(frac=1, random_state=9), 'matched_combined', 42)
        right, second, _, _ = matched_training_labels(frame, 'matched_combined', 2026)
        self.assertEqual(first['train_pair_sha256'], reordered['train_pair_sha256'])
        self.assertEqual(first['train_label_sha256'], reordered['train_label_sha256'])
        self.assertEqual(payload, reordered_payload)
        self.assertNotEqual(pair_set(frame, left), pair_set(frame, right))
        self.assertNotEqual(first['train_pair_sha256'], second['train_pair_sha256'])

    def test_archive_has_nonpickle_replayable_pairs_counts_and_hashes(self):
        frame = label_fixture()
        mask, evidence, _, payload = matched_training_labels(frame, 'matched_duration', 42)
        with np.load(io.BytesIO(payload), allow_pickle=False) as saved:
            selected = list(zip(saved['selected_users'].tolist(), saved['selected_items'].tolist()))
            self.assertEqual(selected, sorted(pair_set(frame, mask)))
            canonical = json.dumps([list(pair) for pair in selected], ensure_ascii=False,
                                   sort_keys=True, separators=(',', ':')).encode('utf8')
            self.assertEqual(hashlib.sha256(canonical).hexdigest(), evidence['train_pair_sha256'])
            self.assertEqual(str(saved['train_pair_sha256']), evidence['train_pair_sha256'])
            self.assertEqual(int(saved['selection_seed']), 42)
            self.assertEqual(saved['selected_pair_counts'].sum(), len(selected))
            count_rows = [[user, int(target), int(chosen), int(pool), int(mandatory)]
                          for user, target, chosen, pool, mandatory in zip(
                              saved['users'], saved['target_pair_counts'], saved['selected_pair_counts'],
                              saved['pool_pair_counts'], saved['mandatory_pair_counts'])]
            digest = hashlib.sha256(json.dumps(count_rows, ensure_ascii=False, sort_keys=True,
                                               separators=(',', ':')).encode('utf8')).hexdigest()
            self.assertEqual(digest, str(saved['per_user_count_sha256']))

    def test_unselected_and_nonpositive_exposures_remain_excluded_from_negatives(self):
        frame = label_fixture()
        mask, _, _, _ = matched_training_labels(frame, 'matched_duration', 42)
        catalog = tuple(sorted(set(frame.video_id) | {'unseen'}))
        model = BPRMatrixFactorization(frame, catalog, mask, factors=2)
        user_index = model.user_index['a']
        draws = {model.catalog[index] for index in model.negative_samples(np.full(2000, user_index))}
        self.assertFalse(draws & set(frame.loc[frame.user_id.eq('a'), 'video_id']))
        self.assertIn('unseen', draws)

    def test_invalid_variant_or_seed_fails_before_label_construction(self):
        for variant, seed in [('raw', 42), ('matched_duration', -1), ('matched_duration', True), ('matched_duration', 1.5)]:
            with self.subTest(variant=variant, seed=seed):
                with self.assertRaises(ValueError):
                    matched_training_labels(label_fixture(), variant, seed)

    def test_execute_uses_fixed_raw_protocol_train_only_calibration_and_one_final_test(self):
        from app.evaluation import evaluate_rankings, prepare_protocol
        frame = protocol_fixture()
        dataset = {'id': 'shortvideo', 'version': 'fixed', 'snapshot_sha256': 'a'*64,
                   'quality': {'source_quality': {'upstream_verified': False}}}
        reference = prepare_protocol(frame, dataset, top_k=2)
        with patch('app.evaluation.evaluate_rankings', wraps=evaluate_rankings) as evaluate:
            result = execute_matched(frame, dataset, 2, 42, 'matched_duration',
                                     configs=[{'factors': 2, 'regularization': .01}], checkpoints=(1, 2))
        self.assertEqual([call.kwargs['split'] for call in evaluate.call_args_list], ['valid', 'valid', 'valid', 'test'])
        evidence = result['config']['training']['matched']
        self.assertEqual(evidence['calibration_summary']['duration_quantiles'], [10.]*5)
        self.assertEqual(evidence['calibration_summary']['fit_rows'], len(reference.train))
        self.assertEqual(evidence['training_seed'], evidence['selection_seed'])
        self.assertEqual(result['config']['ablation_variant'], 'matched_duration')
        self.assertEqual(result['config']['protocol_fingerprint'], reference.fingerprint)
        self.assertEqual([row['user_id'] for row in result['_evaluation']['test']['per_user']], reference.users['test'])
        for row in result['_evaluation']['test']['per_user']:
            self.assertEqual(row['target_ids'], list(reference.targets['test'][row['user_id']]))
        self.assertEqual(set(result['_model_artifacts']), {'model.npz', 'selection.npz', 'calibration.npz'})
        self.assertFalse(result['config']['training']['selection']['test_used_for_selection'])
        self.assertNotIn('no matched-count', result['config']['training']['selection']['budget_caveat'])

    def test_cancellation_and_empty_test_fail_before_matching(self):
        from types import SimpleNamespace
        def cancel():
            raise InterruptedError('cancelled')
        with patch('research.run_matched.matched_training_labels') as labels:
            with self.assertRaises(InterruptedError):
                execute_matched(None, {}, 10, 42, 'matched_duration', cancel_check=cancel)
            with patch('app.evaluation.prepare_protocol', return_value=SimpleNamespace(users={'test': []})):
                with self.assertRaisesRegex(ValueError, 'test users'):
                    execute_matched(None, {}, 10, 42, 'matched_duration')
        labels.assert_not_called()


if __name__ == '__main__':
    unittest.main()
