import copy
import csv
import hashlib
import io
import json
import threading
import zipfile

import pytest
from sqlalchemy import select

from app import ablation_study, diversity_study, robustness_report, robustness_study, recommendation, storage
from research.run_robustness import execute_robustness
from test_diversity_study import fixture_results as diversity_fixture


def fixture_source(client):
    engine = client.app.state.engine
    plan,dataset,frame,controls,results,payloads,_ = diversity_fixture(client)
    parent = diversity_study.assemble(plan,controls,results,diversity_study.fingerprint(controls))
    diversity_study.save(engine,parent,payloads)
    sha = hashlib.sha256((ablation_study.directory(parent['id'])/'study.json').read_bytes()).hexdigest()
    return plan,dataset,frame,parent,sha


def test_robustness_report_bundle_cache_and_type_boundaries(client,monkeypatch):
    engine = client.app.state.engine
    plan,dataset,frame,parent,sha = fixture_source(client)
    with engine.connect() as conn:
        before = {row[0] for row in conn.execute(select(storage.experiments.c.id))}
    manifest = robustness_study.run_study(engine,frame,dataset)
    assert manifest['source_study']['id']==parent['id'] and manifest['source_study']['manifest_sha256']==sha
    assert [dimension['id'] for dimension in manifest['dimensions']]==['activity','target_count','duration']
    assert all(sum(group['n_targets'] for group in dimension['groups'])==manifest['counts']['target_events'] for dimension in manifest['dimensions'])
    assert manifest['dimensions'][2]['user_overlap'] is True
    response = client.get(f"/api/robustness-studies/{manifest['id']}")
    assert response.status_code==200
    assert len(client.get('/api/robustness-studies').json())==1
    assert len(client.get('/api/diversity-studies').json())==1
    assert len(client.get('/api/studies').json())==1 and client.get('/api/matched-studies').json()==[]
    assert client.get(f"/api/diversity-studies/{manifest['id']}").status_code==409
    assert client.get(f"/api/studies/{manifest['id']}").status_code==409
    assert client.get(f"/api/robustness-studies/{parent['id']}").status_code==409
    report = client.get(f"/api/robustness-studies/{manifest['id']}/report")
    assert report.status_code==200 and 'text/html' in report.headers['content-type']
    assert "default-src 'none'" in report.headers['content-security-policy']
    assert manifest['id'] in report.text and '目标子集' in report.text and '不能' in report.text
    bundle = client.get(f"/api/robustness-studies/{manifest['id']}/bundle")
    with zipfile.ZipFile(io.BytesIO(bundle.content)) as archive:
        checksums = json.loads(archive.read('checksums.json'))
        assert len(checksums)==12
        assert set(archive.namelist())==set(checksums)|{'checksums.json'}
        for name,digest in checksums.items():
            assert hashlib.sha256(archive.read(name)).hexdigest()==digest
        assert archive.read('report.html')==report.content
        assert len(list(csv.DictReader(io.StringIO(archive.read('groups.csv').decode('utf-8-sig')))))==12
        assert len(list(csv.DictReader(io.StringIO(archive.read('group-summary.csv').decode('utf-8-sig')))))==24
        assert len(list(csv.DictReader(io.StringIO(archive.read('group-runs.csv').decode('utf-8-sig')))))==72
    monkeypatch.setattr('research.run_robustness.execute_robustness',lambda *a,**kw:pytest.fail('complete report must be reused'))
    assert robustness_study.run_study(engine,frame,dataset)['id']==manifest['id']
    with engine.connect() as conn:
        assert {row[0] for row in conn.execute(select(storage.experiments.c.id))}==before
    path = ablation_study.directory(manifest['id'])/'report.html'
    path.write_bytes(path.read_bytes()+b' ')
    assert client.get(f"/api/robustness-studies/{manifest['id']}/report").status_code==409
    assert client.get(f"/api/robustness-studies/{manifest['id']}/bundle").status_code==409


@pytest.mark.parametrize('change',['mean','interval','target_hash','empty_zero','changed_ranking','overlap'])
def test_robustness_refuses_changed_public_or_subset_evidence(client,change):
    plan,dataset,frame,parent,sha = fixture_source(client)
    result = execute_robustness(frame,dataset,parent,robustness_study.source_evaluations(parent))
    altered = copy.deepcopy(result)
    nonempty = next(group for dimension in altered['dimensions'] for group in dimension['groups'] if group['n_users'])
    if change=='mean': nonempty['aggregate']['baseline']['recall']['mean']=.123456789
    if change=='interval': nonempty['runs'][0]['paired']['metrics']['recall']['ci_upper']=.999
    if change=='target_hash': nonempty['target_user_sha256']='0'*64
    if change=='empty_zero':
        empty = next(group for dimension in altered['dimensions'] for group in dimension['groups'] if not group['n_users'])
        empty['runs'][0]['baseline']['recall']=0
    if change=='changed_ranking': altered['_evidence']['overall']['runs'][0]['per_user'][0]['baseline_ranking'].reverse()
    if change=='overlap': altered['dimensions'][2]['user_overlap']=False
    with pytest.raises(ValueError):
        robustness_study.assemble(plan,parent,sha,altered,robustness_study.fingerprint(sha))


def test_report_csv_preserves_numeric_negatives_and_blocks_text_formulas():
    payload = robustness_report.csv_bytes([{'text':'  =1+1','number':-.25},{'text':'@SUM(1)','number':None},{'text':'\x00=1+1','number':0}],['text','number'])
    rows = list(csv.DictReader(io.StringIO(payload.decode('utf-8-sig'))))
    assert rows[0]['text']=="'  =1+1" and rows[1]['text']=="'@SUM(1)"
    assert rows[2]['text']=="'=1+1" and rows[2]['number']=='0'
    assert rows[0]['number']=='-0.25' and rows[1]['number']==''


def test_report_html_escapes_labels_and_derives_current_source_status(client):
    plan,dataset,frame,parent,sha = fixture_source(client)
    result = execute_robustness(frame,dataset,parent,robustness_study.source_evaluations(parent))
    manifest = robustness_study.assemble(plan,parent,sha,result,robustness_study.fingerprint(sha))
    manifest['dataset_version']='<script>alert(1)</script>'
    manifest['dimensions'][0]['label']='<img src=x onerror=alert(1)>'
    manifest['source_quality']={'status':'uploaded_fixture','upstream_verified':False}
    reports = robustness_report.build_reports(manifest)
    html = reports['report.html'].decode()
    assert '<script>' not in html and '<img src=' not in html
    assert '&lt;script&gt;' in html and 'uploaded_fixture' in html
    assert 'VK-LSVD未导入' not in html
    empty = next(group for dimension in manifest['dimensions'] for group in dimension['groups'] if not group['n_users'])
    rows = list(csv.DictReader(io.StringIO(reports['group-runs.csv'].decode('utf-8-sig'))))
    assert all(row['baseline']==row['reranked']==row['ci_lower']==row['no_observed_hits']=='' for row in rows if row['group_id']==empty['id'])


def test_missing_source_stops_before_analysis(client,monkeypatch):
    dataset = recommendation.snapshot_dataset(client.app.state.engine,storage.get_dataset(client.app.state.engine,'shortvideo'))
    frame = storage.read_behaviors(client.app.state.engine,'shortvideo')
    monkeypatch.setattr('research.run_robustness.execute_robustness',lambda *a,**kw:pytest.fail('missing source must not compute'))
    with pytest.raises(ValueError,match='不会自动重训'):
        robustness_study.run_study(client.app.state.engine,frame,dataset)


def test_robustness_queue_alias_cancel_and_validation(client,monkeypatch):
    monkeypatch.setattr(robustness_study,'run_study',lambda *a,**kw:{'id':'a'*32})
    job_id = client.post('/api/robustness-study-jobs',json={}).json()['id']
    client.app.state.experiment_jobs.futures[job_id].result(timeout=5)
    job = client.get(f'/api/robustness-study-jobs/{job_id}').json()
    assert job['status']=='completed' and job['study_id']=='a'*32 and job['experiment_id'] is None
    assert client.get(f'/api/diversity-study-jobs/{job_id}').status_code==404
    assert client.get(f'/api/matched-study-jobs/{job_id}').status_code==404
    entered,release = threading.Event(),threading.Event()
    def fake(*args,cancel_check=None,**kwargs):
        entered.set(); assert release.wait(3); cancel_check()
    monkeypatch.setattr(robustness_study,'run_study',fake)
    assert client.post('/api/robustness-study-jobs',json={'top_k':5}).status_code==422
    assert client.post('/api/robustness-study-jobs',json={'dataset_id':'vk_lsvd'}).status_code==409
    job_id = client.post('/api/robustness-study-jobs',json={}).json()['id']
    try:
        assert entered.wait(3)
        client.post(f'/api/robustness-study-jobs/{job_id}/cancel')
        release.set();client.app.state.experiment_jobs.futures[job_id].result(timeout=5)
        job = client.get(f'/api/robustness-study-jobs/{job_id}').json()
        assert job['status']=='cancelled' and job['study_id'] is None and '不完整报告' in job['error']
    finally:
        release.set()
