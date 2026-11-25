import unittest

import numpy as np
import pandas as pd

from research.bpr import BPRMatrixFactorization


def fixture():
    train = pd.DataFrame({'user_id':['a','a','b','b','c'], 'video_id':['1','2','2','3','4']})
    return train, ('1','2','3','4','5'), np.array([True,False,True,True,False])


class BPRTests(unittest.TestCase):
    def test_gradient_matches_finite_difference_and_uses_preupdate_factors(self):
        model = BPRMatrixFactorization(*fixture(), factors=2, regularization=.03, learning_rate=.01)
        initial = model.state()
        user, pos, neg = 0, 0, 4
        def objective():
            u, i, j = model.user_factors[user], model.item_factors[pos], model.item_factors[neg]
            bi, bj = model.item_bias[pos], model.item_bias[neg]
            return np.logaddexp(0., -(u@(i-j)+bi-bj)) + .03/2 * (u@u+i@i+j@j+bi*bi+bj*bj)
        gradients = {}
        for name, row in [('user_factors',user),('item_factors',pos),('item_factors',neg),('item_bias',pos),('item_bias',neg)]:
            parameter = getattr(model,name)
            positions = [(row, col) for col in range(2)] if parameter.ndim == 2 else [(row,)]
            for index in positions:
                value = parameter[index]
                parameter[index] = value+1e-6; plus = objective()
                parameter[index] = value-1e-6; minus = objective()
                parameter[index] = value
                gradients[(name,index)] = (plus-minus)/2e-6
        model.update_batch(np.array([user]),np.array([pos]),np.array([neg]))
        for (name,index), gradient in gradients.items():
            self.assertAlmostEqual(getattr(model,name)[index],initial[name][index]-.01*gradient,places=9)

    def test_negative_draws_exclude_all_train_exposures_including_nonpositive(self):
        model = BPRMatrixFactorization(*fixture())
        users = np.zeros(2000,dtype=int)
        samples = {model.catalog[index] for index in model.negative_samples(users)}
        self.assertEqual(samples,{'3','4','5'})

    def test_fit_deterministic_and_pairwise_preference_improves(self):
        left, right = [BPRMatrixFactorization(*fixture(),factors=4,seed=7) for _ in range(2)]
        initial = left.item_bias[left.item_index['1']]-left.item_bias[left.item_index['5']]
        for _ in range(20):
            left.train_epoch(); right.train_epoch()
        self.assertTrue(np.array_equal(left.user_factors,right.user_factors))
        self.assertGreater(left.item_bias[left.item_index['1']]-left.item_bias[left.item_index['5']],initial)
        self.assertFalse(set(left.rank('a',5)) & {'1','2'})

    def test_equal_scores_have_deterministic_boundary_ties(self):
        model = BPRMatrixFactorization(*fixture())
        model.user_factors[:] = 0; model.item_factors[:] = 0; model.item_bias[:] = 0
        self.assertEqual(model.rank('a',2),['3','4'])

    def test_cancellation_stops_before_optimizer_update(self):
        model = BPRMatrixFactorization(*fixture())
        before = model.state()
        def cancel(): raise InterruptedError('cancelled')
        with self.assertRaises(InterruptedError): model.train_epoch(cancel)
        self.assertTrue(np.array_equal(before['user_factors'],model.user_factors))
        self.assertEqual(model.epochs,0)

    def test_model_archive_contains_mapping_without_pickle(self):
        import tempfile
        from pathlib import Path
        model = BPRMatrixFactorization(*fixture(),factors=3)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'model.npz'; model.save(path)
            with np.load(path,allow_pickle=False) as saved:
                self.assertEqual(saved['items'].tolist(),list(model.catalog))
                self.assertEqual(saved['user_factors'].shape,(3,3))

    def test_parameter_selection_only_queries_validation_and_records_trials(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from research.run_bpr import select_bpr
        train,catalog,_ = fixture()
        train['watch_time'] = 5
        plan = SimpleNamespace(train=train,catalog=catalog,users={'valid':['a']})
        with patch('app.evaluation.evaluate_rankings', return_value={'metrics':{'ndcg':.1,'recall':.2}}) as evaluator:
            model,selection = select_bpr(plan,42,configs=[{'factors':4,'regularization':.01},
                                                         {'factors':2,'regularization':.01}],checkpoints=(1,2))
        self.assertEqual({call.kwargs['split'] for call in evaluator.call_args_list},{'valid'})
        self.assertEqual(len(selection['trials']),4)
        self.assertEqual(model.config['factors'],2)
        self.assertEqual(model.epochs,1)
        self.assertEqual(len(model.losses),1)
        self.assertFalse(selection['test_used_for_selection'])

    def test_execute_records_shared_protocol_and_tests_only_selected_checkpoint(self):
        from unittest.mock import patch
        from research.run_bpr import execute_bpr
        from app.evaluation import evaluate_rankings
        rows=[]
        for timestamp in range(1,21):
            for user in ('a','b'):
                if timestamp <= 14:
                    item = ('1','2')[timestamp%2] if user=='a' else ('3','4')[timestamp%2]
                else:
                    item = '3' if user=='a' else '1'
                rows.append({'user_id':user,'video_id':item,'event_time':timestamp,'watch_time':5,
                             'liked':False,'known_fields':{'liked':True}})
        dataset={'id':'shortvideo','version':'test-v1','snapshot_sha256':'a'*64,
                 'quality':{'source_quality':{'upstream_verified':False}}}
        with patch('app.evaluation.evaluate_rankings',wraps=evaluate_rankings) as evaluator:
            result=execute_bpr(pd.DataFrame(rows),dataset,2,42,
                               configs=[{'factors':2,'regularization':.01}],checkpoints=(1,2))
        self.assertEqual(sum(call.kwargs['split']=='test' for call in evaluator.call_args_list),1)
        self.assertEqual(len(result['config']['training']['selection']['trials']),2)
        self.assertEqual(result['config']['evaluated_users'],2)
        self.assertEqual(result['config']['protocol_fingerprint'],result['_evaluation']['test']['protocol_fingerprint'])
        self.assertIn('model.npz',result['_model_artifacts'])

    def test_empty_holdouts_cannot_publish_a_completed_bpr_score(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from research.run_bpr import execute_bpr, select_bpr
        with patch('app.evaluation.prepare_protocol', return_value=SimpleNamespace(users={'test':[]})):
            with self.assertRaisesRegex(ValueError,'test users'):
                execute_bpr(None,{},10,42)
        with self.assertRaisesRegex(ValueError,'validation'):
            select_bpr(SimpleNamespace(users={'valid':[]}),42)


if __name__ == '__main__': unittest.main()
