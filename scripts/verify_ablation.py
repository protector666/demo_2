"""Independent read-only study audit: no application/research imports."""
import argparse
import csv
import hashlib
import json
import math
import sqlite3
import statistics
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
VERSION = 'v2-94db86a7e0a9738b389eb196'
SHA = 'b8dd294ee985bbc6e28efc109d401b20a040f13a57bae0655892666e9fe9fb3a'


def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def interval(values,samples):
    values=np.asarray(values,dtype=float)
    samples=np.random.default_rng(1729).integers(len(values),size=(samples,len(values)))
    return np.quantile(values[samples].mean(axis=1),[.025,.975])


def close(left,right):
    assert math.isclose(left,right,rel_tol=1e-12,abs_tol=1e-15),(left,right)


def audit(study_id,database,output_path=None):
    folder=ROOT/'backend/data/studies'/study_id
    raw=(folder/'study.json').read_bytes(); study=json.loads(raw)
    with sqlite3.connect(Path(database).as_uri()+'?mode=ro',uri=True) as db:
        expected_manifest_sha256=db.execute('select manifest_sha256 from research_study where id=?',(study_id,)).fetchone()[0]
        records={row[0]:json.loads(row[1]) for row in db.execute('select id,config from model_experiment')}
    assert hashlib.sha256(raw).hexdigest()==expected_manifest_sha256
    assert study['dataset_version']==VERSION and study['snapshot_sha256']==SHA
    assert study['schema']=='fixed-target-ablation-v2'
    assembly=study['assembly_provenance']
    assert assembly['source_file']=='backend/app/ablation_study.py'
    assert hashlib.sha256(assembly['source_text'].encode()).hexdigest()==assembly['source_sha256']
    assert hashlib.sha256((ROOT/assembly['source_file']).read_bytes()).hexdigest()==assembly['source_sha256']
    source=ROOT/'backend/data/versions/shortvideo'/VERSION/'data.csv'
    assert hashlib.sha256(source.read_bytes()).hexdigest()==SHA
    with source.open(encoding='utf-8-sig',newline='') as stream: rows=list(csv.DictReader(stream))
    rows.sort(key=lambda row:(float(row['event_time']),row['user_id'],row['video_id']))
    times=sorted({float(row['event_time']) for row in rows})
    valid_start,test_start=times[int(len(times)*.7)],times[int(len(times)*.85)]
    train=[row for row in rows if float(row['event_time'])<valid_start]
    duration=np.array([float(row['duration']) for row in train]); watch=np.array([float(row['watch_time']) for row in train])
    ratio=np.minimum(watch/duration,1.)
    quantiles=np.quantile(duration,[0,.25,.5,.75,1]); edges=np.unique(quantiles[1:-1]); edges=edges[(edges>duration.min())&(edges<duration.max())]
    bins=np.searchsorted(edges,duration,side='right'); score=np.zeros(len(train)); histograms=[]
    for group in range(len(edges)+1):
        take=bins==group; values=np.sort(ratio[take]); histograms.append(np.unique(values,return_counts=True))
        reference=values if len(values)>=100 else np.sort(ratio)
        score[take]=np.searchsorted(reference,ratio[take],side='right')/len(reference)
    actions={field:np.array([json.loads(row['known_fields']).get(field) is True and row[field].lower() in {'true','1','1.0','yes'} for row in train])
             for field in ['liked','commented','shared','followed','collected']}
    raw_mask=(watch>3)|actions['liked']; duration_mask=((watch>3)&(score>=.75))|actions['liked']; multi=np.logical_or.reduce(list(actions.values()))
    masks={'raw':raw_mask,'duration':duration_mask,'multi':raw_mask|multi,'combined':duration_mask|multi}
    gold={}
    for variant,mask in masks.items():
        label_rows=[[row['user_id'],row['video_id'],float(row['event_time']),bool(yes)] for row,yes in zip(train,mask)]
        label_rows.sort(key=lambda row:(row[0],row[1],row[2]))
        pairs=sorted({(row['user_id'],row['video_id']) for row,yes in zip(train,mask) if yes})
        gold[variant]={'events':int(mask.sum()),'pairs':len(pairs),'label_sha256':digest(label_rows),'pair_sha256':digest([list(pair) for pair in pairs])}
    seen=defaultdict(set)
    for row in train: seen[row['user_id']].add(row['video_id'])
    verified=[]; by_variant={}; packages={}; maximum_calibration_error=0.
    for arm in study['variants']:
        variant=arm['variant']; by_variant[variant]={}; packages[variant]={}
        assert sorted(run['seed'] for run in arm['runs'])==[7,42,2026]
        for run in arm['runs']:
            experiment_id=run['experiment_id']; config=records[experiment_id]
            artifact=ROOT/'backend/data/experiments'/experiment_id
            payload=(artifact/'artifact.json').read_bytes(); package=json.loads(payload)
            assert hashlib.sha256(payload).hexdigest()==run['artifact_sha256']==config['artifact']['sha256']
            assert config['protocol_fingerprint']==study['protocol_fingerprint']
            assert package['evaluation']['protocol']['fingerprint']==study['protocol_fingerprint']
            assert package['evaluation']['protocol']['source']['source_quality']['upstream_verified'] is False
            assert package['evaluation']['protocol']['split']['valid_start']==valid_start and package['evaluation']['protocol']['split']['test_start']==test_start
            assert package['experiment']['config']['seed']==run['seed']
            for saved in package['environment']['source_files'].values():
                assert hashlib.sha256(saved['text'].encode()).hexdigest()==saved['sha256']
            for entry in package['files']:
                blob=(artifact/entry['name']).read_bytes()
                assert len(blob)==entry['bytes'] and hashlib.sha256(blob).hexdigest()==entry['sha256']
            if variant!='raw':
                evidence=config['training']['ablation']
                assert evidence['variant']==variant
                assert evidence['selected_positive_events']==gold[variant]['events']
                assert evidence['selected_positive_pairs']==gold[variant]['pairs']
                assert evidence['train_label_sha256']==gold[variant]['label_sha256']
                assert evidence['train_pair_sha256']==gold[variant]['pair_sha256']
                assert evidence['evaluation_targets_unchanged'] and evidence['no_dislike_filter']
                with np.load(artifact/'calibration.npz',allow_pickle=False) as fitted:
                    assert int(fitted['fit_rows'])==len(train) and int(fitted['min_bin_support'])==100
                    assert np.allclose(fitted['duration_quantiles'],quantiles,rtol=1e-14,atol=1e-14)
                    assert np.allclose(fitted['duration_inner_edges'],edges,rtol=1e-14,atol=1e-14)
                    # stdlib float and pandas decimal conversion can split a
                    # mathematically equal tie at one ULP. Compare every sorted
                    # reference value after expanding counts, not unique shape.
                    global_saved=np.repeat(fitted['global_ratio_values'],fitted['global_ratio_counts'])
                    assert len(global_saved)==len(ratio)
                    assert np.allclose(global_saved,np.sort(ratio),rtol=0,atol=1e-15)
                    for group,(values,counts) in enumerate(histograms):
                        references=fitted[f'bin_{group}_ratio_values']; frequencies=fitted[f'bin_{group}_ratio_counts']
                        assert np.all(frequencies>0) and np.all(np.diff(references)>0)
                        saved=np.repeat(references,frequencies); expected=np.repeat(values,counts)
                        assert len(saved)==len(expected)
                        error=float(np.max(np.abs(saved-expected)))
                        maximum_calibration_error=max(maximum_calibration_error,error)
                        assert np.allclose(saved,expected,rtol=0,atol=1e-15)
                for relative in ['research/duration_calibration.py','research/run_ablation.py']:
                    saved=package['environment']['source_files'][relative]
                    assert hashlib.sha256(saved['text'].encode()).hexdigest()==saved['sha256']
            else:
                assert config['train_positive_rows']==gold['raw']['events']
                assert config['training']['training_positive_pairs']==gold['raw']['pairs']
            test=package['evaluation']['test']; per_user=test['per_user']; covered=set()
            assert len(per_user)==488
            for row in per_user:
                assert len(set(row['ranking']))==len(row['ranking'])==study['top_k']
                assert not set(row['ranking'])&seen[row['user_id']]
                targets=set(row['target_ids']); hits=sum(item in targets for item in row['ranking'])
                recall=hits/len(targets); ideal=sum(1/math.log2(i+2) for i in range(min(study['top_k'],len(targets))))
                dcg=sum(1/math.log2(i+2) for i,item in enumerate(row['ranking']) if item in targets)
                assert row['hit_count']==hits and row['target_count']==len(targets)
                close(row['recall'],recall);close(row['ndcg'],dcg/ideal); covered.update(row['ranking'])
            for metric in ['recall','ndcg']:
                values=[row[metric] for row in per_user]
                close(statistics.fmean(values),run['metrics'][metric])
                assert np.allclose(test['metrics']['ci95'][metric],interval(values,1000),rtol=0,atol=1e-15)
            close(len(covered)/40624,run['metrics']['coverage'])
            # Full catalog factor scoring independent of the model class.
            with np.load(artifact/'model.npz',allow_pickle=False) as model:
                users={str(user):i for i,user in enumerate(model['users'])}; items=tuple(map(str,model['items'])); item_index={item:i for i,item in enumerate(items)}
                assert items==tuple(sorted({row['video_id'] for row in train}))
                assert set(users)==set(seen)
                for row in per_user[::max(1,len(per_user)//20)][:20]:
                    scores=np.sum(model['item_factors']*model['user_factors'][users[row['user_id']]],axis=1)+model['item_bias']
                    eligible=[i for i,item in enumerate(items) if item not in seen[row['user_id']]]
                    ranked=sorted(eligible,key=lambda i:(-float(scores[i]),items[i]))[:study['top_k']]
                    assert [items[i] for i in ranked]==row['ranking']
            by_variant[variant][run['seed']]={row['user_id']:row for row in per_user}
            packages[variant][run['seed']]=package
            verified.append({'variant':variant,'seed':run['seed'],'id':experiment_id,'events':gold[variant]['events'],'pairs':gold[variant]['pairs']})
        for metric in ['recall','ndcg','coverage']:
            values=[run['metrics'][metric] for run in arm['runs']]
            close(arm['aggregate'][metric]['mean'],statistics.fmean(values));close(arm['aggregate'][metric]['std'],statistics.stdev(values))
    for arm in study['variants']:
        variant=arm['variant']
        for pair in arm['paired']:
            seed=pair['training_seed']
            assert pair['seed']==seed and seed in {42,7,2026} and pair['bootstrap_seed']==1729
            base=by_variant['raw'][seed]; treatment=by_variant[variant][seed]
            assert set(base)==set(treatment)
            for user in base:
                assert base[user]['target_ids']==treatment[user]['target_ids'] and base[user]['target_times']==treatment[user]['target_times']
            for metric in ['recall','ndcg']:
                differences=np.array([treatment[user][metric]-base[user][metric] for user in sorted(base)])
                close(pair['metrics'][metric]['difference'],float(differences.mean()))
                assert np.allclose([pair['metrics'][metric]['ci_lower'],pair['metrics'][metric]['ci_upper']],interval(differences,2000),rtol=0,atol=1e-15)
    for factor in study['factorial_effects']:
        seed=factor['seed']; users=sorted(by_variant['raw'][seed])
        for metric in ['recall','ndcg']:
            values={variant:np.array([by_variant[variant][seed][user][metric] for user in users]) for variant in by_variant}
            vectors={'duration_main':((values['duration']-values['raw'])+(values['combined']-values['multi']))/2,
                     'multi_main':((values['multi']-values['raw'])+(values['combined']-values['duration']))/2,
                     'interaction':values['combined']-values['duration']-values['multi']+values['raw']}
            for name,vector in vectors.items():
                saved=factor['metrics'][metric][name];close(saved['difference'],float(vector.mean()))
                assert np.allclose([saved['ci_lower'],saved['ci_upper']],interval(vector,2000),rtol=0,atol=1e-15)
    output={'status':'passed','study_id':study_id,'manifest_sha256':expected_manifest_sha256,'protocol_fingerprint':study['protocol_fingerprint'],
        'verifier_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'assembly_source_sha256':assembly['source_sha256'],
        'train_rows':len(train),'gold_labels':gold,'experiments_checked':verified,
        'maximum_calibration_reference_absolute_error':maximum_calibration_error,
        'calibration_numeric_policy':'expanded full sorted reference multiset; exact support; atol1e-15 due stdlib/pandas decimal conversion; training label/pair hashes remain exact',
        'checks':['all variant train label/pair hashes','train-only calibration NPZ distribution','all experiment/model hashes',
                  'unchanged user/target/time identities','all per-user metrics/CI','20 independent full-catalog factor rankings per model',
                  'all seed means/sample standard deviations','all per-seed paired/factorial user bootstrap']}
    destination=Path(output_path) if output_path else ROOT/'docs/ablation-independent-verification.json'
    destination.write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(output,ensure_ascii=False,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--study-id',required=True)
    parser.add_argument('--database',type=Path,default=ROOT/'.runtime/ablation-qa.sqlite')
    parser.add_argument('--output',type=Path)
    args=parser.parse_args();audit(args.study_id,args.database.resolve(),args.output)
