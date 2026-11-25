import copy
import io
import math
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from research.robustness import (aggregate_runs, bootstrap_interval, digest, dimensions, evaluate_group,
                                 fit_grouping, memberships, quartile_id, ranking_metrics)
from research.run_robustness import execute_robustness


def archived_rankings_fixture():
    from app.evaluation import evaluate_rankings, paired_comparison, prepare_protocol
    rows = []
    durations = {'1':10., '2':20., '3':30., '4':40., '5':None, '6':60.}
    for timestamp in range(1,21):
        for index,user in enumerate(('a','b','c')):
            item = str(index*2+1+timestamp%2) if timestamp <= 14 else str((index*2+2)%6+1)
            rows.append({'user_id':user, 'video_id':item, 'event_time':timestamp,
                'duration':durations[item] if timestamp <= 14 else 9999., 'watch_time':5.,
                'liked':False, 'known_fields':{'liked':True}})
    frame = pd.DataFrame(rows)
    dataset = {'id':'shortvideo','version':'fixture','snapshot_sha256':'a'*64}
    plan = prepare_protocol(frame,dataset,top_k=2)
    rankings = {'a':['3','4'],'b':['5','6'],'c':['1','2']}
    class Ranker:
        def __init__(self, reverse=False): self.reverse=reverse
        def rank(self,user,k): return list(reversed(rankings[user]))[:k] if self.reverse else rankings[user][:k]
    left = evaluate_rankings(plan,Ranker(),split='test')
    right = evaluate_rankings(plan,Ranker(True),split='test')
    parent = {'schema':'diversity-reranking-v1','status':'completed','id':'b'*32,
        'dataset_id':dataset['id'],'dataset_version':dataset['version'],'snapshot_sha256':dataset['snapshot_sha256'],
        'top_k':2,'protocol_fingerprint':plan.fingerprint,'seeds':[42,7,2026],
        'counts':{'test_users':3,'target_events':3,'candidate_items':6},'runs':[]}
    evaluations = {}
    for seed in (42,7,2026):
        parent['runs'].append({'seed':seed,'baseline_test':{'metrics':copy.deepcopy(left['metrics'])},
            'reranked_test':{'metrics':copy.deepcopy(right['metrics'])},'paired':paired_comparison(left,right)})
        evaluations[seed] = {'baseline_test':copy.deepcopy(left),'reranked_test':copy.deepcopy(right)}
    return frame,dataset,plan,parent,evaluations


class RobustnessTests(unittest.TestCase):
    def test_train_activity_uses_all_users_and_keeps_boundary_ties_together(self):
        rows = [{'user_id':user,'video_id':'v','duration':10.}
            for user,count in [('a',1),('b',3),('c',3),('d',8),('unused-train-only',10)] for _ in range(count)]
        grouping = fit_grouping(pd.DataFrame(rows),['v'])
        self.assertEqual(grouping.summary['activity']['quantiles'],[1.,3.,3.,8.,10.])
        self.assertEqual(grouping.activity['unused-train-only'],10)
        self.assertEqual(quartile_id(3.,grouping.summary['activity']['quantiles']),1)
        self.assertEqual(quartile_id(8.,grouping.summary['activity']['quantiles']),3)
        self.assertEqual(quartile_id(10.,grouping.summary['activity']['quantiles']),4)
        cohorts = memberships(grouping,['b','c'],{'b':['v'],'c':['v']})['activity']
        self.assertEqual(set(cohorts['activity_q1']),{'b','c'})
        self.assertEqual(cohorts['activity_q2'],{})

    def test_item_medians_and_catalog_quantiles_are_train_only_not_event_weighted(self):
        rows = [{'user_id':'a','video_id':'v1','duration':value} for value in (10.,30.)]
        rows += [{'user_id':'a','video_id':'v2','duration':40.} for _ in range(20)]
        rows += [{'user_id':'a','video_id':'bad','duration':value} for value in (0.,-1.,float('nan'),float('inf'))]
        grouping = fit_grouping(pd.DataFrame(rows),['v1','v2','bad','missing'])
        self.assertEqual(grouping.durations,{'bad':None,'missing':None,'v1':20.,'v2':40.})
        self.assertEqual(grouping.summary['duration']['quantiles'],[20.,25.,30.,35.,40.])
        self.assertEqual(grouping.summary['duration']['known_items'],2)
        self.assertEqual(grouping.summary['duration']['unknown_items'],2)
        self.assertEqual(grouping.summary['duration_sha256'],digest([['bad',None],['missing',None],['v1',20.],['v2',40.]]))
        with np.load(io.BytesIO(grouping.archive()),allow_pickle=False) as saved:
            self.assertEqual(saved['fit_partition'].item(),'train')
            self.assertTrue(np.isnan(saved['item_durations'][:2]).all())
            self.assertEqual(saved['metadata_sha256'].item(),grouping.summary['metadata_sha256'])

    def test_duration_membership_partitions_pairs_while_users_can_overlap(self):
        train = pd.DataFrame([{'user_id':'u','video_id':item,'duration':duration}
            for item,duration in [('a',10.),('b',20.),('c',30.),('d',40.),('unknown',None)]])
        grouping = fit_grouping(train,train.video_id)
        assigned = memberships(grouping,['u'],{'u':['a','d','unknown']})
        duration = assigned['duration']
        self.assertEqual(sum(len(group) for group in duration.values()),3)
        self.assertEqual(sum(len(targets) for group in duration.values() for targets in group.values()),3)
        self.assertEqual(duration['duration_q1']['u'],('a',))
        self.assertEqual(duration['duration_q4']['u'],('d',))
        self.assertEqual(duration['duration_unknown']['u'],('unknown',))
        definitions = dimensions(grouping)
        self.assertTrue(definitions[2]['user_overlap'])
        self.assertEqual(definitions[1]['fit_partition'],'test_targets')

    def test_duration_subset_recomputes_denominator_and_ideal_without_filtering_ranks(self):
        baseline = {'u':{'ranking':['irrelevant','short','long']}}
        reranked = {'u':{'ranking':['long','irrelevant','short']}}
        times = {'u':{'short':1.,'long':2.}}
        result,evidence = evaluate_group({'u':('long',)},baseline,reranked,times,3,'a'*64,42)
        self.assertEqual(result['baseline']['recall'],1.)
        self.assertEqual(result['baseline']['ndcg'],.5)
        self.assertEqual(result['reranked']['ndcg'],1.)
        self.assertEqual(result['paired']['metrics']['ndcg']['difference'],.5)
        self.assertEqual(evidence['per_user'][0]['baseline_ranking'],['irrelevant','short','long'])
        self.assertEqual(evidence['per_user'][0]['target_ids'],['long'])
        self.assertEqual(evidence['per_user'][0]['target_times'],{'long':2.})
        self.assertEqual(evidence['per_user'][0]['target_count'],1)

    def test_binary_ndcg_uses_min_k_subset_target_count_and_all_hits(self):
        one = ranking_metrics(['a','x'],['a'],2)
        self.assertEqual(one,{'hit_count':1,'recall':1.,'ndcg':1.})
        many = ranking_metrics(['a','b'],['a','b','c'],2)
        self.assertEqual(many['recall'],2/3)
        self.assertEqual(many['ndcg'],1.)
        with self.assertRaises(ValueError): ranking_metrics(['a'],[],2)

    def test_empty_bins_are_null_and_zero_hit_bins_are_flagged_not_proof_of_no_effect(self):
        empty,_ = evaluate_group({}, {}, {}, {}, 10,'a'*64,42)
        self.assertEqual(empty['baseline'],{'recall':None,'ndcg':None})
        self.assertEqual(empty['hit_counts'],{'baseline':0,'reranked':0})
        self.assertEqual(empty['paired']['paired_users'],0)
        self.assertIsNone(empty['paired']['metrics']['recall']['interval_excludes_zero'])
        self.assertIsNone(empty['diagnostics']['no_observed_hits'])
        stats = aggregate_runs([{**empty,'seed':seed} for seed in (42,7,2026)])
        self.assertEqual(stats['difference']['recall'],{'mean':None,'std':None})
        zero,_ = evaluate_group({'u':('target',)},{'u':{'ranking':['x']}},{'u':{'ranking':['y']}},
            {'u':{'target':2.}},1,'a'*64,7)
        self.assertEqual(zero['paired']['metrics']['recall']['ci_lower'],0.)
        self.assertTrue(zero['diagnostics']['no_observed_hits'])
        self.assertTrue(zero['diagnostics']['constant_difference']['ndcg'])

    def test_paired_user_bootstrap_matches_shared_protocol_and_is_seed_local(self):
        from app.evaluation import bootstrap_interval as shared
        values = [-.1,0.,.2,1.]
        self.assertEqual(bootstrap_interval(values),shared(values,2000,1729))
        self.assertIsNone(bootstrap_interval([]))
        with self.assertRaises(ValueError): bootstrap_interval([float('nan')])

    def test_execute_reuses_saved_lists_and_preserves_parent_global_results(self):
        frame,dataset,plan,parent,evaluations = archived_rankings_fixture()
        original = copy.deepcopy(evaluations)
        with patch('app.evaluation.evaluate_rankings',side_effect=AssertionError('must not rerank or reinfer')):
            result = execute_robustness(frame,dataset,parent,evaluations)
        self.assertEqual(evaluations,original)
        self.assertEqual(result['counts']['test_users'],3)
        self.assertEqual([dimension['id'] for dimension in result['dimensions']],['activity','target_count','duration'])
        for dimension in result['dimensions']:
            self.assertEqual(sum(group['n_targets'] for group in dimension['groups']),3)
            if not dimension['user_overlap']:
                self.assertEqual(sum(group['n_users'] for group in dimension['groups']),3)
        empty = result['dimensions'][0]['groups'][1]
        self.assertEqual(empty['n_users'],0)
        self.assertTrue(empty['low_support'])
        self.assertEqual(empty['support_status'],'empty')
        self.assertEqual(empty['aggregate']['baseline']['recall'],{'mean':None,'std':None})
        overall = result['overall']
        self.assertEqual(overall['aggregate']['baseline']['recall']['mean'],1.)
        self.assertEqual(overall['runs'][0]['paired']['metrics'],parent['runs'][0]['paired']['metrics'])
        self.assertEqual(overall['runs'][0]['paired']['training_seed'],42)
        self.assertEqual(overall['runs'][0]['paired']['bootstrap_seed'],1729)
        self.assertFalse(result['analysis']['seed_pooling'])
        self.assertFalse(result['analysis']['test_parameter_search'])
        self.assertEqual(set(result['_artifacts']),{'grouping.npz'})

    def test_future_duration_or_activity_changes_do_not_fit_grouping(self):
        frame,dataset,plan,parent,evaluations = archived_rankings_fixture()
        first = execute_robustness(frame,dataset,parent,evaluations)
        changed = frame.copy()
        changed.loc[changed.event_time>=15,'duration'] = -999999.
        second = execute_robustness(changed,dataset,parent,evaluations)
        self.assertEqual(first['grouping'],second['grouping'])
        self.assertEqual(first['dimensions'],second['dimensions'])

    def test_changed_source_target_or_public_metric_is_rejected(self):
        frame,dataset,plan,parent,evaluations = archived_rankings_fixture()
        changed = copy.deepcopy(evaluations)
        changed[42]['baseline_test']['per_user'][0]['target_ids'] = ['outside']
        with self.assertRaises(ValueError): execute_robustness(frame,dataset,parent,changed)
        changed = copy.deepcopy(parent)
        changed['runs'][0]['reranked_test']['metrics']['ndcg'] = .99
        with self.assertRaises(ValueError): execute_robustness(frame,dataset,changed,evaluations)
        changed = copy.deepcopy(parent); changed['runs'][0]['paired']['metrics']['recall']['difference'] = .99
        with self.assertRaises(ValueError): execute_robustness(frame,dataset,changed,evaluations)

    def test_cancelled_diagnostics_do_not_return_partial_results(self):
        frame,dataset,_,parent,evaluations = archived_rankings_fixture()
        def cancel(): raise InterruptedError('cancelled')
        with self.assertRaises(InterruptedError): execute_robustness(frame,dataset,parent,evaluations,cancel)
        calls = []
        def later_cancel():
            calls.append(1)
            if len(calls)>2: raise InterruptedError('bootstrap checkpoint')
        with self.assertRaises(InterruptedError): bootstrap_interval([0.,1.],later_cancel)


if __name__ == '__main__':
    unittest.main()
