"""Read-only BPR checkpoint scoring and per-user metric verification.

Does not call the model implementation or the shared evaluator. It verifies
the immutable hashes, independently scores saved factors for sampled users,
and recomputes the complete reported macro metrics and user bootstrap.
"""
import argparse
import csv
import hashlib
import json
import math
import re
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def verify(result_path, output=None):
    result = json.loads(Path(result_path).read_text(encoding='utf8'))
    experiment_id = result['id']
    if not re.fullmatch('[a-f0-9]{32}', experiment_id):
        raise ValueError('Invalid experiment ID')
    folder = ROOT/'backend/data/experiments'/experiment_id
    assert sha256(folder/'artifact.json') == result['config']['artifact']['sha256']
    artifact = json.loads((folder/'artifact.json').read_text(encoding='utf8'))
    model_entry = next(row for row in artifact['files'] if row['name'] == 'model.npz')
    assert sha256(folder/'model.npz') == model_entry['sha256']
    protocol = artifact['evaluation']['protocol']
    source = protocol['source']
    assert source['dataset_id'] in {'shortvideo','vk_lsvd'}
    assert re.fullmatch('[A-Za-z0-9_-]{1,80}',source['dataset_version'])
    snapshot = ROOT/'backend/data/versions'/source['dataset_id']/source['dataset_version']/'data.csv'
    assert sha256(snapshot) == source['snapshot_sha256']
    train_seen = {}
    with snapshot.open(encoding='utf-8-sig',newline='') as stream:
        for row in csv.DictReader(stream):
            if float(row['event_time']) < protocol['split']['valid_start']:
                train_seen.setdefault(row['user_id'],set()).add(row['video_id'])
    per_user = artifact['evaluation']['test']['per_user']
    model = np.load(folder/'model.npz',allow_pickle=False)
    try:
        users = {user:index for index,user in enumerate(model['users'].tolist())}
        items = model['items'].tolist()
        item_lookup = {item:index for index,item in enumerate(items)}
        assert len(items) == protocol['counts']['candidate_items']
        assert len(users) == protocol['counts']['train_users']
        selected = result['config']['training']['selection']['selected']
        assert model['user_factors'].shape == (len(users),selected['factors'])
        assert model['item_factors'].shape == (len(items),selected['factors'])
        assert int(model['epochs']) == selected['epochs'] == len(model['losses'])
        for name in ['user_factors','item_factors','item_bias','losses']:
            assert np.isfinite(model[name]).all()
        sample = sorted(set(np.linspace(0,len(per_user)-1,min(20,len(per_user)),dtype=int)))
        for index in sample:
            row = per_user[index]
            # Independent full sort, without ranker's partition/tie selection.
            scores = (model['item_factors'] * model['user_factors'][users[row['user_id']]]).sum(axis=1) + model['item_bias']
            scores[[item_lookup[item] for item in train_seen[row['user_id']]]] = -np.inf
            order = np.lexsort((np.asarray(items),-scores))
            ranked = [items[i] for i in order if np.isfinite(scores[i])][:protocol['top_k']]
            assert ranked == row['ranking'],row['user_id']
    finally:
        model.close()
    values = {'recall':[],'ndcg':[]}
    covered = set()
    for row in per_user:
        targets,ranking = set(row['target_ids']),row['ranking']
        hits = len(targets.intersection(ranking))
        ideal = sum(1/math.log2(i+2) for i in range(min(protocol['top_k'],len(targets))))
        gain = sum(1/math.log2(i+2) for i,item in enumerate(ranking) if item in targets)
        recall,ndcg = hits/len(targets),gain/ideal
        assert math.isclose(recall,row['recall'],abs_tol=1e-13)
        assert math.isclose(ndcg,row['ndcg'],abs_tol=1e-13)
        values['recall'].append(recall);values['ndcg'].append(ndcg)
        covered.update(ranking)
    recomputed = {name:float(np.mean(data)) for name,data in values.items()}
    recomputed['coverage'] = len(covered)/len(items)
    for name,value in recomputed.items():
        assert math.isclose(value,result['metrics'][name],abs_tol=1e-13)
    confidence = {}
    samples = artifact['evaluation']['test']['confidence_interval_samples']
    for name,data in values.items():
        generator = np.random.default_rng(protocol['confidence_interval']['seed'])
        indices = generator.integers(0,len(data),size=(samples,len(data)))
        interval = np.quantile(np.asarray(data)[indices].mean(axis=1),[.025,.975])
        assert np.allclose(interval,result['metrics']['ci95'][name],rtol=1e-12,atol=1e-13)
        confidence[name] = interval.tolist()
    summary = {'status':'passed','experiment_id':experiment_id,'seed':result['config']['seed'],
               'protocol_fingerprint':result['config']['protocol_fingerprint'],
               'users_scored_independently_from_saved_factors':len(sample),
               'all_test_users_metrics_checked':len(per_user),'metrics':recomputed,'ci95':confidence,
               'checks':['artifact/model/snapshot SHA256','NPZ mapping and shape without pickle',
                         'finite saved factors and selected checkpoint epoch',
                         'independent full-sort factor scores for sampled users',
                         'all-user macro Recall/NDCG and coverage','independent user bootstrap']}
    if output:
        Path(output).write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
    return summary


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--result',type=Path,required=True)
    parser.add_argument('--output',type=Path)
    arguments=parser.parse_args()
    print(json.dumps(verify(arguments.result,arguments.output),ensure_ascii=False,indent=2))
