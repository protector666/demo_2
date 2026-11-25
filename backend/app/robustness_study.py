"""Immutable retrospective subgroup reports over a verified diversity study."""
import hashlib
import json
import re
import shutil
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select

from . import ablation_study, artifact_paths, diversity_study, evaluation, experiment_artifacts, robustness_report, storage

SCHEMA = 'subgroup-robustness-v1'
ASSEMBLY_SOURCE = Path(__file__).read_bytes()
RECIPE = {'top_k':10,'activity':'train-user exposure count linear quartiles; ties upper-inclusive',
    'duration':'train-item finite positive duration median; unweighted catalog quartiles; unknown retained',
    'target_count':[1,'2-5','6+'],'target_count_scope':'retrospective outcome-based diagnostic only',
    'target_subset_denominator':True,'ranking_policy':'unchanged full Top10 for every subgroup',
    'low_support_users':30,'bootstrap_samples':2000,'bootstrap_seed':1729,
    'test_used_for_selection':False,'diagnostic_only':True,'multiple_comparisons_adjusted':False,
    'empty_metrics':'null','seed_pooling':False}
SOURCES = ('research/robustness.py','research/run_robustness.py','backend/app/robustness_study.py',
           'backend/app/robustness_report.py','backend/app/evaluation.py')


def parent_for(engine, plan):
    with engine.connect() as conn:
        summaries = list(conn.execute(select(storage.studies.c.summary).where(
            storage.studies.c.protocol_fingerprint==plan.fingerprint,
            storage.studies.c.dataset_version==plan.protocol['source']['dataset_version'])
            .order_by(storage.studies.c.created_at.desc())).scalars())
    for summary in summaries:
        if summary.get('schema') != diversity_study.SCHEMA:
            continue
        parent = diversity_study.load(engine,summary['id'])
        if (parent['snapshot_sha256']!=plan.protocol['source']['snapshot_sha256']
            or parent['top_k']!=10 or parent['seeds']!=[42,7,2026]):
            continue
        return parent,summary['manifest_sha256']
    raise ValueError('需要同快照、同协议且完成的三种子多样性研究；不会自动重训、重排或按测试成绩挑选来源。')


def fingerprint(parent_sha):
    sources = {name:hashlib.sha256(ASSEMBLY_SOURCE if name=='backend/app/robustness_study.py'
        else (experiment_artifacts.PROJECT/name).read_bytes()).hexdigest() for name in SOURCES}
    return evaluation.digest({'recipe':RECIPE,'source_study_sha256':parent_sha,'sources':sources})


def source_evaluations(parent):
    entries = {entry['name']:entry for entry in parent['files']}
    output = {}
    for seed in parent['seeds']:
        name = f'seed{seed}-evaluation.json'
        entry = entries.get(name)
        if not entry:
            raise ValueError('源研究缺少完整逐用户凭证。')
        path = ablation_study.directory(parent['id'])/name
        if path.stat().st_size!=entry['bytes'] or hashlib.sha256(path.read_bytes()).hexdigest()!=entry['sha256']:
            raise ValueError('源研究逐用户凭证指纹异常。')
        output[seed] = json.loads(path.read_bytes())
    return output


def verify_group_evidence(plan, parent, result, cancel_check=None):
    from research.robustness import aggregate_runs, digest, evaluate_group
    evidence = result['_evidence']
    if (evidence['protocol_fingerprint']!=plan.fingerprint or evidence['top_k']!=10
        or [row['id'] for row in evidence['dimensions']]!=[row['id'] for row in result['dimensions']]):
        raise ValueError('分组逐用户凭证协议或维度不一致。')
    full = {run['seed']:{row['user_id']:row for row in run['per_user']} for run in evidence['overall']['runs']}
    if set(full)!={42,7,2026} or any(sorted(rows)!=plan.users['test'] for rows in full.values()):
        raise ValueError('全部固定用户的逐用户凭证不完整。')
    originals = source_evaluations(parent)
    for seed,rows in full.items():
        for role in ('baseline','reranked'):
            original = {row['user_id']:row for row in originals[seed][f'{role}_test']['per_user']}
            if any(row[f'{role}_ranking']!=original[user]['ranking'] for user,row in rows.items()):
                raise ValueError('分组分析不得改变源研究的Top10列表。')
    groups = [(result['overall'],evidence['overall'])]
    for dimension,detail in zip(result['dimensions'],evidence['dimensions']):
        if [group['id'] for group in dimension['groups']]!=[group['id'] for group in detail['groups']]:
            raise ValueError('分组明细与公示组别不一致。')
        groups.extend(zip(dimension['groups'],detail['groups']))
    for group,detail in groups:
        if [run['seed'] for run in detail['runs']]!=[42,7,2026] or [run['seed'] for run in group['runs']]!=[42,7,2026]:
            raise ValueError('分组明细种子不完整。')
        membership = {row['user_id']:tuple(row['target_ids']) for row in detail['runs'][0]['per_user']}
        if any(user not in plan.targets['test'] or not targets or len(set(targets))!=len(targets)
            or not set(targets)<=set(plan.targets['test'][user]) for user,targets in membership.items()):
            raise ValueError('分组目标必须为固定评价目标的非空子集。')
        target_map = {user:{item:plan.target_times['test'][user][item] for item in targets} for user,targets in sorted(membership.items())}
        if group['id']=='all' and target_map!=plan.target_times['test']:
            raise ValueError('总体凭证必须保持全部固定评价目标。')
        if (len(membership)!=group['n_users'] or sum(map(len,membership.values()))!=group['n_targets']
            or digest(target_map)!=group['target_user_sha256']):
            raise ValueError('分组用户、子集目标或目标指纹不一致。')
        checked = []
        for public,saved in zip(group['runs'],detail['runs']):
            seed = public['seed']
            left = {user:{'ranking':row['baseline_ranking']} for user,row in full[seed].items()}
            right = {user:{'ranking':row['reranked_ranking']} for user,row in full[seed].items()}
            expected,expected_detail = evaluate_group(membership,left,right,plan.target_times['test'],10,plan.fingerprint,seed,cancel_check)
            if public!=expected or saved!=expected_detail:
                raise ValueError('分组汇总、区间或未改变的Top10列表与逐用户凭证不一致。')
            checked.append(expected)
        if group['aggregate']!=aggregate_runs(checked):
            raise ValueError('三种子均值或标准差与逐种子结果不一致。')


def assemble(plan, parent, parent_sha, result, recipe_fp, cancel_check=None):
    if (result['protocol_fingerprint']!=plan.fingerprint or result['top_k']!=10 or result['seeds']!=[42,7,2026]
        or [dimension['id'] for dimension in result['dimensions']]!=['activity','target_count','duration']):
        raise ValueError('分组研究协议、种子或维度不一致。')
    if result['counts']['test_users']!=len(plan.users['test']) or result['counts']['target_events']!=plan.protocol['counts']['test']['target_events']:
        raise ValueError('分组研究计数与固定评价队列不一致。')
    for dimension in result['dimensions']:
        if sum(group['n_targets'] for group in dimension['groups'])!=result['counts']['target_events']:
            raise ValueError('分组必须完整划分用户—目标对。')
        if not dimension['user_overlap'] and sum(group['n_users'] for group in dimension['groups'])!=result['counts']['test_users']:
            raise ValueError('用户队列分组必须互斥且完整。')
        if dimension['user_overlap'] is not (dimension['id']=='duration') or dimension['unit']!=('target_subset' if dimension['id']=='duration' else 'user_cohort'):
            raise ValueError('时长分组的用户重叠与目标子集分母声明不一致。')
        for group in dimension['groups']:
            if group['low_support'] is not (group['n_users']<30) or [run['seed'] for run in group['runs']]!=[42,7,2026]:
                raise ValueError('分组支持量或种子身份异常。')
            for run in group['runs']:
                if (run['protocol_fingerprint']!=plan.fingerprint or run['paired']['training_seed']!=run['seed']
                    or run['paired']['bootstrap_seed']!=1729 or run['paired']['bootstrap_samples']!=2000
                    or run['paired']['paired_users']!=group['n_users'] or run['paired']['direction']!='reranked minus baseline'):
                    raise ValueError('分组区间的样本、方向或种子身份不一致。')
                if not group['n_users'] and any(run[role][metric] is not None for role in ('baseline','reranked') for metric in ('recall','ndcg')):
                    raise ValueError('空组指标必须为null，不得写成零成绩。')
    verify_group_evidence(plan,parent,result,cancel_check)
    source = plan.protocol['source']
    return {**{key:value for key,value in result.items() if not key.startswith('_')},
        'schema':SCHEMA,'id':uuid.uuid4().hex,'status':'completed','created_at':datetime.now(timezone.utc).isoformat(),
        'dataset_id':source['dataset_id'],'dataset_version':source['dataset_version'],'snapshot_sha256':source['snapshot_sha256'],
        'source_quality':source['source_quality'],'protocol':plan.protocol,'recipe':RECIPE,'recipe_fingerprint':recipe_fp,
        'source_study':{'id':parent['id'],'manifest_sha256':parent_sha,'recipe_fingerprint':parent['recipe_fingerprint']},
        'direction':'reranked minus baseline','environment':experiment_artifacts.environment(),
        'assembly_provenance':{'source_file':'backend/app/robustness_study.py',
            'source_sha256':hashlib.sha256(ASSEMBLY_SOURCE).hexdigest(),'source_text':ASSEMBLY_SOURCE.decode('utf8')},
        'limitations':['事后描述性分组与多项比较未作校正，不能据此宣称稳定人群收益或因果效应。',
            '时长组按目标子集计算，用户可能重叠，不能把分组用户数求和当作不同用户总数。',
            '测试目标数量分组为事后难度诊断，不是部署特征。',
            'n<30只作提示；稀疏命中或常数差值可能产生退化区间，不证明总体差异为零。',
            '三种子重复相同用户，未作为三倍独立样本；用户区间不覆盖全部训练、分桶或来源不确定性。',
            '只复用源研究冻结结果，没有新训练、排序推理、测试选参或线上CTR证据。']}


def valid_name(name):
    return bool(re.fullmatch(r'[A-Za-z0-9_-]+\.(?:npz|json|md|html|csv)',name))


def save(engine, manifest, payloads):
    target = ablation_study.directory(manifest['id'])
    if target.exists():
        raise ValueError('分组研究凭证已存在，禁止覆盖。')
    target.parent.mkdir(parents=True,exist_ok=True)
    temporary = artifact_paths.staging_directory(target.parent, '.robustness-')
    try:
        files = []
        for name,data in payloads.items():
            if not valid_name(name) or name=='study.json' or not isinstance(data,bytes) or len(data)>experiment_artifacts.MAX_FILE_BYTES:
                raise ValueError('分组研究文件格式或大小异常。')
            (temporary/name).write_bytes(data)
            files.append({'name':name,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()})
        manifest['files'] = sorted(files,key=lambda row:row['name'])
        data = json.dumps(manifest,ensure_ascii=False,sort_keys=True,allow_nan=False,separators=(',',':')).encode()
        if len(data)>8*1024*1024:
            raise ValueError('分组研究清单超过8MiB。')
        (temporary/'study.json').write_bytes(data)
        temporary.rename(target)
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
    sha = hashlib.sha256(data).hexdigest()
    summary = {key:manifest[key] for key in ('schema','id','status','created_at','dataset_id','dataset_version',
        'snapshot_sha256','protocol_fingerprint','recipe_fingerprint','top_k','seeds','counts','source_quality','source_study')}
    summary['manifest_sha256'] = sha
    with engine.begin() as conn:
        conn.execute(storage.studies.insert().values(id=manifest['id'],dataset_id=manifest['dataset_id'],
            dataset_version=manifest['dataset_version'],protocol_fingerprint=manifest['protocol_fingerprint'],
            created_at=manifest['created_at'],manifest_sha256=sha,summary=summary))
    return manifest


def load(engine, study_id):
    folder = ablation_study.directory(study_id)
    with engine.connect() as conn:
        row = conn.execute(select(storage.studies).where(storage.studies.c.id==study_id)).mappings().first()
    if not row or row['summary'].get('schema')!=SCHEMA:
        raise ValueError('分组稳健性研究不存在。')
    path = folder/'study.json'
    if not path.is_file() or path.stat().st_size>8*1024*1024:
        raise ValueError('分组研究清单缺失或大小异常。')
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest()!=row['manifest_sha256']:
        raise ValueError('分组研究清单指纹异常。')
    manifest = json.loads(data)
    if manifest['id']!=study_id or manifest['schema']!=SCHEMA or manifest['dataset_version']!=row['dataset_version']:
        raise ValueError('分组研究身份异常。')
    for entry in manifest['files']:
        if not valid_name(entry['name']) or entry['name']=='study.json':
            raise ValueError('分组研究文件名非法。')
        saved = folder/entry['name']
        if not saved.is_file() or saved.stat().st_size!=entry['bytes'] or hashlib.sha256(saved.read_bytes()).hexdigest()!=entry['sha256']:
            raise ValueError('分组报告或分析凭证指纹异常。')
    with engine.connect() as conn:
        parent_sha = conn.execute(select(storage.studies.c.manifest_sha256).where(storage.studies.c.id==manifest['source_study']['id'])).scalar()
    if parent_sha!=manifest['source_study']['manifest_sha256']:
        raise ValueError('来源研究指纹异常。')
    parent = diversity_study.load(engine,manifest['source_study']['id'])
    if parent['protocol_fingerprint']!=manifest['protocol_fingerprint'] or parent['recipe_fingerprint']!=manifest['source_study']['recipe_fingerprint']:
        raise ValueError('来源研究协议或配方不一致。')
    for source in manifest['environment']['source_files'].values():
        if hashlib.sha256(source['text'].encode()).hexdigest()!=source['sha256']:
            raise ValueError('保存的研究源码指纹异常。')
    return manifest


def run_study(engine, frame, dataset, top_k=10, cancel_check=None, progress=None):
    from research.run_robustness import execute_robustness
    if top_k!=10:
        raise ValueError('当前分组分析固定Top10。')
    if cancel_check: cancel_check()
    plan = evaluation.prepare_protocol(frame,dataset,top_k=10)
    parent,parent_sha = parent_for(engine,plan)
    recipe_fp = fingerprint(parent_sha)
    with engine.connect() as conn:
        summaries = list(conn.execute(select(storage.studies.c.summary).where(storage.studies.c.protocol_fingerprint==plan.fingerprint)
            .order_by(storage.studies.c.created_at.desc())).scalars())
    for summary in summaries:
        if summary.get('schema')==SCHEMA and summary.get('recipe_fingerprint')==recipe_fp:
            if progress: progress('复用相同源研究、分组配方与源码的完整报告，未重复计算。')
            result = load(engine,summary['id'])
            if cancel_check: cancel_check()
            return result
    if progress: progress(f"核验源研究{parent['id']}，只读取冻结结果；不重新训练或排序推理。")
    evaluations = source_evaluations(parent)
    result = execute_robustness(frame,dataset,parent,evaluations,cancel_check=cancel_check)
    if cancel_check: cancel_check()
    manifest = assemble(plan,parent,parent_sha,result,recipe_fp,cancel_check)
    payloads = {**result['_artifacts'],**robustness_report.build_reports(manifest),
        'groups-evidence.json':json.dumps(result['_evidence'],ensure_ascii=False,sort_keys=True,allow_nan=False,separators=(',',':')).encode()}
    if cancel_check: cancel_check()
    if progress: progress('分组、配对区间与HTML/Markdown/CSV报告已生成；保存不可变凭证。')
    return save(engine,manifest,payloads)


def bundle_stream(engine, study_id):
    manifest = load(engine,study_id)
    parent = diversity_study.load(engine,manifest['source_study']['id'])
    stream = tempfile.SpooledTemporaryFile(max_size=8*1024*1024)
    try:
        with zipfile.ZipFile(stream,'w',compression=zipfile.ZIP_DEFLATED) as archive:
            files = {'study.json':ablation_study.directory(study_id)/'study.json',
                'source-study.json':ablation_study.directory(parent['id'])/'study.json'}
            files.update({entry['name']:ablation_study.directory(study_id)/entry['name'] for entry in manifest['files']})
            for seed in parent['seeds']:
                files[f'source-seed{seed}-evaluation.json'] = ablation_study.directory(parent['id'])/f'seed{seed}-evaluation.json'
            checksums = {}
            for name,path in files.items():
                data = path.read_bytes(); archive.writestr(name,data)
                checksums[name] = hashlib.sha256(data).hexdigest()
            archive.writestr('checksums.json',json.dumps(checksums,sort_keys=True,indent=2))
        stream.seek(0)
        return stream
    except BaseException:
        stream.close(); raise
