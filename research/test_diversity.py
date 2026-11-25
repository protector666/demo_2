import copy
import hashlib
import io
import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from research.bpr import BPRMatrixFactorization
from research.diversity import (CatalogMetadata, FrozenBPR, enrich_diversity, fit_metadata,
                                list_metrics, rerank)
from research.run_diversity import execute_diversity, select_weight


def metadata_fixture():
    return CatalogMetadata({
        'a': {'root_ids': ('x', 'y'), 'author_id': 'author', 'author_status': 'known'},
        'b': {'root_ids': ('y',), 'author_id': 'author', 'author_status': 'known'},
        'unknown': {'root_ids': (), 'author_id': None, 'author_status': 'missing'},
    }, {})


def archived_fixture(directory):
    """A real tiny optimizer/model archive, never an invented ranking score."""
    from app.evaluation import evaluate_rankings, prepare_protocol, relevant
    rows = []
    for timestamp in range(1, 21):
        for index, user in enumerate(('a', 'b', 'c')):
            item = str(index*2+1+timestamp % 2) if timestamp <= 14 else str((index*2+2) % 6+1)
            rows.append({'user_id': user, 'video_id': item, 'event_time': timestamp,
                'duration': 10., 'watch_time': 5., 'liked': False, 'known_fields': {'liked': True},
                'root_ids': [str(int(item) % 2)] if timestamp <= 14 else ['future-only'],
                'author_id': f'author{int(item)//2}' if timestamp <= 14 else 'future-author'})
    frame = pd.DataFrame(rows)
    dataset = {'id': 'shortvideo', 'version': 'fixture', 'snapshot_sha256': 'a'*64,
               'quality': {'source_quality': {'upstream_verified': False}}}
    plan = prepare_protocol(frame, dataset, top_k=2)
    model = BPRMatrixFactorization(plan.train, plan.catalog, relevant(plan.train), factors=2, seed=42)
    model.train_epoch(); model.train_epoch()
    path = Path(directory)/'model.npz'
    np.savez_compressed(path, users=np.asarray(model.users), items=np.asarray(model.catalog),
                        **model.state(), epochs=np.asarray(model.epochs))
    data = path.read_bytes()
    package = {'experiment': {'id': 'b'*32, 'algorithm': 'bpr', 'config': {'seed': 42, 'top_k': 2,
        'snapshot_sha256': dataset['snapshot_sha256'], 'protocol_fingerprint': plan.fingerprint}},
        'evaluation': {'protocol': plan.protocol,
            'validation': evaluate_rankings(plan, model, split='valid'),
            'test': evaluate_rankings(plan, model, split='test')},
        'files': [{'name': 'model.npz', 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}]}
    path.with_name('artifact.json').write_text(json.dumps(package, sort_keys=True), encoding='utf8')
    return frame, dataset, plan, model, package, path


class DiversityTests(unittest.TestCase):
    def test_train_metadata_uses_multilabel_roots_fallback_and_conservative_authors(self):
        frame = pd.DataFrame([
            {'video_id': 'a', 'root_ids': ['x', 'x'], 'author_id': 'p'},
            {'video_id': 'a', 'root_ids': '["y"]', 'author_id': 'q'},
            {'video_id': 'b', 'root_ids': ['unknown'], 'category_paths': [{'root_id': 'z', 'category_id': 'leaf'}], 'author_id': 'unknown'},
            {'video_id': 'c', 'root_ids': ['x'], 'category_paths': [{'root_id': 'do-not-add'}], 'author_id': 'p'},
            {'video_id': 'c', 'root_ids': [], 'author_id': ''},
        ])
        metadata = fit_metadata(frame, ('a', 'b', 'c', 'missing'))
        self.assertEqual(metadata.records['a']['root_ids'], ('x', 'y'))
        self.assertIsNone(metadata.records['a']['author_id'])
        self.assertEqual(metadata.records['a']['author_status'], 'conflicting')
        self.assertEqual(metadata.records['b']['root_ids'], ('z',))
        self.assertEqual(metadata.records['b']['author_status'], 'missing')
        self.assertEqual(metadata.records['c']['root_ids'], ('x',))
        self.assertEqual(metadata.records['c']['author_id'], 'p')
        self.assertEqual(metadata.summary['known_root_items'], 3)
        self.assertEqual(metadata.summary['fit_rows'], len(frame))
        reordered = fit_metadata(frame.iloc[::-1], ('missing', 'c', 'a', 'b'))
        self.assertEqual(metadata.summary['metadata_sha256'], reordered.summary['metadata_sha256'])
        self.assertEqual(metadata.archive(), reordered.archive())

    def test_missing_metadata_never_counts_as_diversity_evidence(self):
        values = list_metrics(['a', 'b', 'unknown'], metadata_fixture())
        self.assertAlmostEqual(values['category_ild'], .5/3)
        self.assertAlmostEqual(values['category_ild_known'], .5)
        self.assertAlmostEqual(values['category_pair_coverage'], 1/3)
        self.assertEqual(values['category_known_slot_ratio'], 2/3)
        self.assertEqual(values['author_unique_ratio'], 1/3)
        self.assertEqual(values['author_unique_known_ratio'], .5)
        self.assertEqual(values['author_known_slot_ratio'], 2/3)
        self.assertEqual(values['author_hhi_known'], 1.)
        self.assertAlmostEqual(values['objective'], .25)
        self.assertAlmostEqual(values['category_entropy_known'], -.25*math.log(.25)-.75*math.log(.75))
        unknown = list_metrics(['unknown'], metadata_fixture())
        self.assertEqual(unknown['objective'], 0.)
        for name in ('category_ild_known', 'author_unique_known_ratio', 'author_hhi_known', 'category_entropy_known'):
            self.assertIsNone(unknown[name])

    def test_macro_fixed_denominators_include_unknown_users_conditional_metrics_have_support(self):
        output = enrich_diversity({'per_user': [{'user_id': 'one', 'ranking': ['a', 'b']},
                                                {'user_id': 'two', 'ranking': ['unknown']}]}, metadata_fixture())
        self.assertEqual(output['diversity']['category_ild'], .25)
        self.assertEqual(output['diversity']['category_ild_known'], .5)
        self.assertEqual(output['diversity']['supported_users']['category_ild_known'], 1)
        self.assertEqual(output['diversity']['evaluated_users'], 2)

    def test_greedy_reranker_changes_only_fixed_pool_and_zero_is_exact_identity(self):
        metadata = CatalogMetadata({
            'a': {'root_ids': ('x',), 'author_id': 'p'}, 'b': {'root_ids': ('x',), 'author_id': 'p'},
            'c': {'root_ids': ('y',), 'author_id': 'q'}, 'd': {'root_ids': ('y',), 'author_id': 'r'}}, {})
        self.assertEqual(rerank(['a', 'b', 'c', 'd'], metadata, 0., 2), ['a', 'b'])
        self.assertEqual(rerank(['a', 'b', 'c', 'd'], metadata, .5, 2), ['a', 'c'])
        self.assertEqual(rerank(['b', 'a', 'c', 'd'], metadata, 1., 1), ['b'])
        self.assertEqual(rerank(['a'], metadata, .5, 10), ['a'])
        self.assertEqual(rerank([], metadata, .5), [])
        for pool, weight, top_k in [(['a', 'a'], .2, 2), (['outside'], .2, 2), (['a'], float('nan'), 2), (['a'], .2, 0)]:
            with self.subTest(pool=pool, weight=weight, top_k=top_k), self.assertRaises(ValueError):
                rerank(pool, metadata, weight, top_k)

    def test_weight_selection_uses_validation_retention_and_smallest_weight_on_objective_ties(self):
        curve = [{'lambda': weight, 'metrics': {'ndcg': ndcg}, 'diversity': {'objective': objective}}
                 for weight, ndcg, objective in [(0., .5, .2), (.1, .48, .3), (.2, .48, .3), (.5, .47, .9)]]
        self.assertEqual(select_weight(curve, .5), .1)
        self.assertFalse(curve[-1]['feasible'])
        self.assertEqual(sum(row['selected'] for row in curve), 1)

    def test_frozen_factors_replay_original_bpr_top_pool_ties_and_seen_exclusion(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]/'.runtime') as directory:
            frame, dataset, plan, model, package, path = archived_fixture(directory)
            frozen = FrozenBPR(path, plan)
            for user in plan.users['test']:
                ranking, scores = frozen.pool(user, 4)
                self.assertEqual(ranking, model.rank(user, 4))
                self.assertFalse(set(ranking) & plan.seen[user])
                self.assertEqual(scores, sorted(scores, reverse=True))
            # All tied scores choose item IDs in the same frozen order.
            frozen.user_factors[:] = 0; frozen.item_bias[:] = 0
            ranking, _ = frozen.pool('a', 2)
            self.assertEqual(ranking, sorted(set(plan.catalog)-plan.seen['a'])[:2])

    def test_execute_only_selects_from_validation_saves_all_valid_rows_and_evaluates_selected_test_once(self):
        from app.evaluation import evaluate_rankings
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]/'.runtime') as directory:
            frame, dataset, plan, model, package, path = archived_fixture(directory)
            original = copy.deepcopy(package)
            with patch('app.evaluation.evaluate_rankings', wraps=evaluate_rankings) as evaluate:
                result = execute_diversity(frame, dataset, package, path, 42, pool_size=4)
            self.assertEqual([call.kwargs['split'] for call in evaluate.call_args_list], ['valid']*4+['test'])
            self.assertEqual(package, original)
            self.assertFalse(result['selection']['test_used_for_selection'])
            self.assertEqual(result['selection']['partition'], 'valid')
            self.assertEqual(len(result['_evaluation']['validation_grid']), 5)
            self.assertEqual(result['protocol_fingerprint'], plan.fingerprint)
            for entry in result['_evaluation']['validation_grid']:
                self.assertEqual([row['user_id'] for row in entry['evaluation']['per_user']], plan.users['valid'])
            self.assertNotIn('future-only', result['metadata_summary'].values())
            self.assertEqual(result['metadata_summary']['distinct_roots'], 2)
            self.assertEqual(set(result['_artifacts']), {'metadata.npz', 'pool.npz'})
            with np.load(io.BytesIO(result['_artifacts']['pool.npz']), allow_pickle=False) as saved:
                self.assertEqual(saved['items'].shape, (3, 4))
                self.assertTrue(np.isfinite(saved['scores']).all())
                self.assertEqual(saved['protocol_fingerprint'].item(), plan.fingerprint)
            with np.load(io.BytesIO(result['_artifacts']['metadata.npz']), allow_pickle=False) as saved:
                self.assertEqual(saved['metadata_sha256'].item(), result['metadata_summary']['metadata_sha256'])
                self.assertNotIn('future-author', saved['author_ids'].tolist())
            selected = next(row for row in result['validation_curve'] if row['selected'])
            self.assertTrue(selected['feasible'])
            self.assertEqual(selected['lambda'], result['selected_lambda'])
            self.assertEqual(result['paired']['seed'], 1729)

    def test_changed_historic_ranking_or_model_is_rejected_before_any_rerank_evaluation(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]/'.runtime') as directory:
            frame, dataset, plan, model, package, path = archived_fixture(directory)
            wrong = copy.deepcopy(package)
            wrong['evaluation']['test']['per_user'][0]['ranking'].reverse()
            path.with_name('artifact.json').write_text(json.dumps(wrong), encoding='utf8')
            with patch('app.evaluation.evaluate_rankings') as evaluate:
                with self.assertRaisesRegex(ValueError, 'Top-K'):
                    execute_diversity(frame, dataset, wrong, path, 42, pool_size=4)
            evaluate.assert_not_called()
            path.with_name('artifact.json').write_text(json.dumps(package), encoding='utf8')
            path.write_bytes(path.read_bytes()+b'changed')
            with self.assertRaisesRegex(ValueError, 'model hash'):
                execute_diversity(frame, dataset, package, path, 42, pool_size=4)

    def test_heldout_metadata_cannot_change_train_fitted_rerank_or_selection(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]/'.runtime') as directory:
            frame, dataset, plan, model, package, path = archived_fixture(directory)
            first = execute_diversity(frame, dataset, package, path, 42, pool_size=4)
            changed = frame.copy(deep=True)
            changed.loc[changed.event_time.gt(14), 'author_id'] = 'another-future-author'
            changed.loc[changed.event_time.gt(14), 'root_ids'] = pd.Series([['other-future-root']]*int(changed.event_time.gt(14).sum()),
                index=changed.index[changed.event_time.gt(14)], dtype=object)
            second = execute_diversity(changed, dataset, package, path, 42, pool_size=4)
            self.assertEqual(first['metadata_summary'], second['metadata_summary'])
            self.assertEqual(first['validation_curve'], second['validation_curve'])
            self.assertEqual(first['reranked_test'], second['reranked_test'])
            self.assertEqual(first['_artifacts'], second['_artifacts'])

    def test_cancellation_precedes_archive_loading(self):
        def cancel():
            raise InterruptedError('cancelled')
        with self.assertRaises(InterruptedError):
            execute_diversity(None, {}, {}, 'missing.npz', 42, cancel_check=cancel)


if __name__ == '__main__':
    unittest.main()
