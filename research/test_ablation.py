import io
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd

from research.duration_calibration import (DurationCalibrator, known_positive, training_labels,
                                           retained_history_diagnostics)
from research.run_ablation import execute_ablation, select_ablation


def data(durations, watches):
    return pd.DataFrame({'user_id':['u']*len(durations),'video_id':[str(i) for i in range(len(durations))],
        'event_time':np.arange(len(durations)), 'duration':durations,'watch_time':watches,
        'liked':[False]*len(durations),'known_fields':[{'liked':True} for _ in durations]})


def protocol_fixture():
    rows=[]
    for timestamp in range(1,21):
        for user in ('a','b'):
            item = (('1','2')[timestamp%2] if user=='a' else ('3','4')[timestamp%2]) if timestamp<=14 else ('3' if user=='a' else '1')
            rows.append({'user_id':user,'video_id':item,'event_time':timestamp,'watch_time':5.,
                         'duration':10. if timestamp<=14 else 100000.,'liked':False,'shared':False,
                         'known_fields':{'liked':True,'shared':True}})
    return pd.DataFrame(rows)


class AblationTests(unittest.TestCase):
    def test_upper_ecdf_retains_complete_ties_and_preserves_three_second_gate(self):
        frame=data([10]*10,[10]*8+[3,1])
        calibrator=DurationCalibrator(frame,min_support=1)
        self.assertTrue(np.all(calibrator.transform(frame)[:8]==1.))
        labels,summary,_=training_labels(frame,'duration',calibrator)
        self.assertEqual(labels.tolist(),[True]*8+[False,False])
        self.assertEqual(summary['calibration_summary']['bins'][0]['ratio_one_tie_events'],8)
        frame.loc[8,'liked']=True
        labels,_,_=training_labels(frame,'duration',calibrator)
        self.assertTrue(labels[8])

    def test_low_support_bins_use_global_training_distribution(self):
        frame=data([10,20,30,40],[5]*4)
        global_fallback=DurationCalibrator(frame,min_support=100)
        self.assertTrue(np.allclose(global_fallback.transform(frame),[1.,.75,.5,.25]))
        self.assertTrue(all(item['fallback_to_global'] for item in global_fallback.summary()['bins']))
        supported=DurationCalibrator(frame,min_support=1)
        self.assertTrue(np.array_equal(supported.transform(frame),np.ones(4)))

    def test_multibehavior_uses_known_positives_and_never_silently_removes_hate(self):
        frame=data([10]*4,[1,1,1,5])
        frame['shared']=[True,True,False,False]
        frame['disliked']=[False,False,False,True]
        frame['collected']=[False,False,True,False]
        frame['known_fields']=[{'liked':True,'shared':False},{'liked':True,'shared':True},
                                {'liked':True,'collected':True},{'liked':True,'disliked':True}]
        labels,summary,_=training_labels(frame,'multi')
        self.assertEqual(labels.tolist(),[False,True,True,True])
        self.assertTrue(summary['no_dislike_filter'])
        self.assertEqual(summary['added_positive_events'],2)
        self.assertFalse(known_positive(frame.drop(columns='known_fields'),'shared').any())

    def test_calibration_archive_contains_complete_nonpickle_training_state(self):
        frame=data([10,20,30,40],[5]*4)
        calibration=DurationCalibrator(frame)
        payload=calibration.archive()
        self.assertEqual(payload,DurationCalibrator(frame).archive())
        with np.load(io.BytesIO(payload),allow_pickle=False) as saved:
            self.assertEqual(int(saved['fit_rows']),4)
            self.assertEqual(int(saved['global_ratio_counts'].sum()),4)
            self.assertEqual(sum(int(saved[f'bin_{i}_ratio_counts'].sum()) for i in range(4)),4)
            self.assertTrue(np.all(np.diff(saved['global_ratio_values'])>0))

    def test_eventmask_and_pair_evidence_are_order_independent(self):
        frame=data([10,20,30,40],[5]*4)
        _,left,_=training_labels(frame,'combined')
        _,right,_=training_labels(frame.iloc[::-1],'combined')
        self.assertEqual(left['train_label_sha256'],right['train_label_sha256'])
        self.assertEqual(left['train_pair_sha256'],right['train_pair_sha256'])

    def test_fixed_evaluation_users_with_zero_new_training_history_are_retained_in_diagnostics(self):
        frame=data([10]*4,[5]*4)
        frame['user_id']=['a','a','b','c']
        plan=SimpleNamespace(train=frame,users={'valid':['a','b','c'],'test':['a','b','c']})
        diagnosis=retained_history_diagnostics(plan,np.array([True,True,True,False]))['test']
        self.assertEqual(diagnosis,{'evaluated_users':3,'users_with_zero_training_positive_pairs':1,
                                    'users_with_one_training_positive_pair':1,
                                    'users_with_at_least_two_training_positive_pairs':1})

    def test_invalid_calibration_data_and_variant_fail_explicitly(self):
        for field,value in [('duration',0),('duration',np.inf),('watch_time',-1),('watch_time',np.nan)]:
            frame=data([10.],[5.]);frame.loc[0,field]=value
            with self.assertRaises(ValueError):DurationCalibrator(frame)
        with self.assertRaises(ValueError):training_labels(data([10],[5]),'invented')

    def test_parameter_search_reads_only_validation_with_equal_grid_and_checkpoint_budget(self):
        from research.test_bpr import fixture
        train,catalog,mask=fixture()
        plan=SimpleNamespace(train=train,catalog=catalog,users={'valid':['a']})
        configs=[{'factors':2,'regularization':.01},{'factors':4,'regularization':.01}]
        with patch('app.evaluation.evaluate_rankings',return_value={'metrics':{'ndcg':.1,'recall':.2}}) as evaluate:
            model,selection=select_ablation(plan,mask,42,configs=configs,checkpoints=(1,2))
        self.assertEqual({call.kwargs['split'] for call in evaluate.call_args_list},{'valid'})
        self.assertEqual(selection['validation_checkpoints'],4)
        self.assertEqual(model.config['factors'],2)
        self.assertEqual(model.epochs,1)
        self.assertFalse(selection['test_used_for_selection'])

    def test_execute_fits_training_only_keeps_eval_targets_and_tests_once(self):
        from app.evaluation import evaluate_rankings,prepare_protocol
        frame=protocol_fixture()
        dataset={'id':'shortvideo','version':'fixed','snapshot_sha256':'a'*64,
                 'quality':{'source_quality':{'upstream_verified':False}}}
        reference=prepare_protocol(frame,dataset,top_k=2)
        with patch('app.evaluation.evaluate_rankings',wraps=evaluate_rankings) as evaluate:
            result=execute_ablation(frame,dataset,2,42,'duration',
                configs=[{'factors':2,'regularization':.01}],checkpoints=(1,2))
        self.assertEqual(sum(call.kwargs['split']=='test' for call in evaluate.call_args_list),1)
        self.assertEqual(result['config']['protocol_fingerprint'],reference.fingerprint)
        self.assertEqual(result['config']['training']['ablation']['calibration_summary']['duration_quantiles'],[10.]*5)
        self.assertEqual(result['config']['training']['ablation']['calibration_summary']['fit_rows'],28)
        self.assertEqual([row['user_id'] for row in result['_evaluation']['test']['per_user']],reference.users['test'])
        self.assertEqual(result['_evaluation']['test']['per_user'][0]['target_ids'],list(reference.targets['test'][reference.users['test'][0]]))
        self.assertEqual(set(result['_model_artifacts']),{'model.npz','calibration.npz'})

    def test_cancellation_occurs_before_calibration_or_model_updates(self):
        def cancel():raise InterruptedError('cancelled')
        with patch('research.run_ablation.training_labels') as labels:
            with self.assertRaises(InterruptedError):execute_ablation(None,{},10,42,'duration',cancel_check=cancel)
        labels.assert_not_called()


if __name__=='__main__':unittest.main()
