import hashlib
import io
import json
import threading
import time
import zipfile

import pandas as pd
import pytest

from app import ablation_study, evaluation, ingestion, recommendation, storage
from research.duration_calibration import training_labels, retained_history_diagnostics
from research.run_bpr import DEFAULT_CONFIGS


def synthetic_records(client):
    rows = []
    for index in range(60):
        user = 'abcdef'[index % 6] if index < 42 else 'abc'[index % 3]
        item = f'v{(index//6)%2*6+index%6}' if index < 42 else f'v{3+index%3}'
        rows.append({'user_id':user,'video_id':item,'event_time':1663300000+index,
            'watch_time':8,'duration':[10,30,60,120][index%4], 'liked':False,
            'commented':False,'shared':False,'followed':False,'collected':False})
    imported = ingestion.import_frame(client.app.state.engine, pd.DataFrame(rows), 'shortvideo','study fixture')
    dataset = recommendation.snapshot_dataset(client.app.state.engine, storage.get_dataset(client.app.state.engine,'shortvideo'))
    frame = storage.read_behaviors(client.app.state.engine,'shortvideo')
    plan = evaluation.prepare_protocol(frame,dataset,top_k=10)
    ranker = recommendation.Recommender(plan.train,'popularity')
    valid = evaluation.evaluate_rankings(plan,ranker,split='valid')
    test = evaluation.evaluate_rankings(plan,ranker,split='test')
    records = {variant:{} for variant in ablation_study.VARIANTS}
    for variant in records:
        mask, summary, _ = training_labels(plan.train,variant)
        summary['retained_history'] = retained_history_diagnostics(plan,mask)
        for seed in ablation_study.SEEDS:
            training = {'training_positive_pairs':summary['selected_positive_pairs'],
                'selection':{'selected':{'factors':16,'regularization':.002,'epochs':10,'seed':seed},
                    'search_configs':list(DEFAULT_CONFIGS),'epoch_checkpoints':[10,30],'test_used_for_selection':False}}
            if variant != 'raw': training['ablation']=summary
            result = recommendation.construct_result(plan,dataset,'bpr',seed,time.perf_counter(),valid,test,training_config=training)
            if variant!='raw': result['config']['ablation_variant']=variant
            records[variant][seed] = recommendation.persist_result(client.app.state.engine,result)
    return plan,records


def test_study_four_arms_fixed_targets_bundle_and_immutable_controls(client):
    plan,records = synthetic_records(client)
    controls = {row['id'] for row in records['raw'].values()}
    before = {key: ablation_study.experiment_artifacts.artifact_directory(key).joinpath('artifact.json').read_bytes() for key in controls}
    assert set(ablation_study.controls_for(client.app.state.engine,plan)) == set(ablation_study.SEEDS)
    manifest = ablation_study.assemble_study(client.app.state.engine,plan,records,controls)
    ablation_study.save_study(client.app.state.engine,manifest)
    response = client.get(f"/api/studies/{manifest['id']}")
    assert response.status_code==200
    assert len(response.json()['variants'])==4
    for variant in manifest['variants']:
        assert [pair['seed'] for pair in variant['paired']]==list(ablation_study.SEEDS)
        assert all(pair['training_seed']==pair['seed'] and pair['bootstrap_seed']==1729 for pair in variant['paired'])
    assembly=manifest['assembly_provenance']
    assert hashlib.sha256(assembly['source_text'].encode()).hexdigest()==assembly['source_sha256']
    assert all(run['reused_control'] for run in manifest['variants'][0]['runs'])
    assert all(run['training_summary']['selected_positive_pairs']>0 for run in manifest['variants'][0]['runs'])
    assert all(effect['metrics']['recall']['interaction']['difference']==0 for effect in manifest['factorial_effects'])
    summaries=client.get('/api/studies').json()
    assert summaries[0]['manifest_sha256']==hashlib.sha256(response.content).hexdigest()
    bundle=client.get(f"/api/studies/{manifest['id']}/bundle")
    with zipfile.ZipFile(io.BytesIO(bundle.content)) as archive:
        checksums=json.loads(archive.read('checksums.json'))
        assert len(checksums)==13
        for name,sha in checksums.items(): assert hashlib.sha256(archive.read(name)).hexdigest()==sha
    assert all(ablation_study.experiment_artifacts.artifact_directory(key).joinpath('artifact.json').read_bytes()==data for key,data in before.items())
    path=ablation_study.directory(manifest['id'])/'study.json'
    path.write_bytes(path.read_bytes()+b' ')
    assert client.get(f"/api/studies/{manifest['id']}").status_code==409


def test_study_rejects_mismatched_target_protocol(client):
    plan,records=synthetic_records(client)
    wrong=records['combined'][42]
    package=ablation_study.evidence(client.app.state.engine,wrong)
    package['evaluation']['test']['protocol_fingerprint']='f'*64
    result={**package['experiment'],'id':'e'*32,'_evaluation':package['evaluation']}
    result['config']=dict(result['config']);result['config'].pop('artifact',None)
    records['combined'][42]=recommendation.persist_result(client.app.state.engine,result)
    with pytest.raises(ValueError,match='协议'):
        ablation_study.assemble_study(client.app.state.engine,plan,records,set())


def test_study_job_alias_validation_and_cancellation(client,monkeypatch):
    entered,release=threading.Event(),threading.Event()
    def fake_study(engine,frame,dataset,top_k,cancel_check=None,progress=None):
        entered.set();assert release.wait(3);cancel_check();return {'id':'d'*32}
    monkeypatch.setattr(ablation_study,'run_study',fake_study)
    assert client.post('/api/study-jobs',json={'top_k':5}).status_code==422
    assert client.post('/api/study-jobs',json={'dataset_id':'vk_lsvd'}).status_code==409
    response=client.post('/api/study-jobs',json={'top_k':10})
    assert response.status_code==202
    job_id=response.json()['id']
    try:
        assert entered.wait(3)
        assert client.post(f'/api/study-jobs/{job_id}/cancel').json()['cancel_requested'] is True
        release.set();client.app.state.experiment_jobs.futures[job_id].result(timeout=5)
        status=client.get(f'/api/study-jobs/{job_id}').json()
        assert status['status']=='cancelled' and status['study_id'] is None and status['experiment_id'] is None
        assert '子实验保留' in status['error']
    finally: release.set()
