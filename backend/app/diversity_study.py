"""Validation-selected diversity reranking of three immutable BPR models."""
import hashlib
import copy
import json
import re
import shutil
import statistics
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from sqlalchemy import select

from . import ablation_study, artifact_paths, evaluation, experiment_artifacts, storage

SCHEMA = 'diversity-reranking-v1'
SEEDS = (42, 7, 2026)
ASSEMBLY_SOURCE = Path(__file__).read_bytes()
RECIPE = {'candidate_pool_size': 100, 'top_k': 10, 'lambda_grid': [0, .1, .2, .3, .5],
    'validation_ndcg_retention': .95, 'selection_partition': 'valid', 'test_used_for_selection': False,
    'relevance': 'descending BPR candidate rank normalized to [0,1]',
    'redundancy': '.5 max category-root Jaccard + .5 max same-known-author',
    'greedy_score': '(1-lambda)*relevance - lambda*redundancy',
    'unknown_similarity': 0, 'metadata_partition': 'train',
    'objective': '.5 category_ild_fixed_denominator + .5 known_unique_authors/list_length',
    'selection_tie_break': 'maximum validation objective, then smaller lambda',
    'pool_scope': 'top100 eligible items from full train-exposure BPR catalog; rerank Top10 only',
    'lambda_convention': 'diversity strength; 0 reproduces original Top10'}
SOURCES = ('research/diversity.py', 'research/run_diversity.py', 'research/bpr.py', 'backend/app/evaluation.py',
           'backend/app/diversity_study.py')
METRICS = ('recall', 'ndcg', 'coverage', 'category_ild', 'author_unique_ratio', 'objective',
           'category_known_slot_ratio', 'author_known_slot_ratio')


def fingerprint(controls):
    sources = {name: hashlib.sha256(ASSEMBLY_SOURCE if name == 'backend/app/diversity_study.py'
        else (experiment_artifacts.PROJECT/name).read_bytes()).hexdigest() for name in SOURCES}
    return evaluation.digest({'recipe': RECIPE, 'sources': sources,
        'baselines': {str(seed): record['config']['artifact']['sha256'] for seed, record in controls.items()}})


def baselines_for(engine, plan):
    controls = ablation_study.controls_for(engine, plan)
    if set(controls) != set(SEEDS):
        raise ValueError('需要同协议、同快照且可核验的原始BPR种子42/7/2026；不会自动重训或挑选测试最高分模型。')
    return controls


def public_run(result, recipe_fp):
    run = {key: value for key, value in result.items() if not key.startswith('_')}
    paired = run['paired']
    run['paired'] = {**paired, 'seed': run['seed'], 'training_seed': run['seed'], 'bootstrap_seed': paired['seed']}
    run['recipe_fingerprint'] = recipe_fp
    return run


def assemble(plan, controls, results, recipe_fp):
    from research.run_diversity import select_weight
    if [row['seed'] for row in results] != list(SEEDS):
        raise ValueError('多样性研究的三个基线种子不完整。')
    runs = [public_run(result, recipe_fp) for result in results]
    for run, evidence in zip(runs, results):
        if run['protocol_fingerprint'] != plan.fingerprint or run['paired']['protocol_fingerprint'] != plan.fingerprint:
            raise ValueError('多样性研究评价协议不一致。')
        if run['base_experiment_id'] != controls[run['seed']]['id'] or run['base_artifact_sha256'] != controls[run['seed']]['config']['artifact']['sha256']:
            raise ValueError('多样性研究基线模型引用不一致。')
        if (run['selection']['partition'] != 'valid' or run['selection']['test_used_for_selection'] is not False
            or run['selected_lambda'] not in RECIPE['lambda_grid']
            or run['selection']['grid'] != RECIPE['lambda_grid']
            or run['selection']['retention_ratio'] != RECIPE['validation_ndcg_retention']):
            raise ValueError('多样性参数必须只由固定验证网格选择。')
        curve = run['validation_curve']
        if [row['lambda'] for row in curve] != RECIPE['lambda_grid']:
            raise ValueError('验证网格不完整或顺序异常。')
        expected_curve = copy.deepcopy(curve)
        weight = select_weight(expected_curve, curve[0]['metrics']['ndcg'], RECIPE['validation_ndcg_retention'])
        if (weight != run['selected_lambda'] or run['selection']['selected_lambda'] != weight
            or run['selection']['baseline_ndcg'] != curve[0]['metrics']['ndcg']
            or run['selection']['minimum_ndcg'] != RECIPE['validation_ndcg_retention']*curve[0]['metrics']['ndcg']
            or any(left['feasible'] != right['feasible'] or left['selected'] != right['selected'] for left, right in zip(curve, expected_curve))):
            raise ValueError('重排强度、可行标记或验证选择结果与固定规则不一致。')
        saved = evidence['_evaluation']
        if set(saved) != {'baseline_valid', 'baseline_test', 'reranked_valid', 'reranked_test', 'validation_grid'}:
            raise ValueError('研究只能保存验证网格与最终选中配置的测试结果。')
        if [row['lambda'] for row in saved['validation_grid']] != RECIPE['lambda_grid']:
            raise ValueError('逐用户验证凭证缺少完整网格。')
        for aggregate_row, grid_row in zip(curve, saved['validation_grid']):
            if (aggregate_row['metrics'] != grid_row['evaluation']['metrics']
                or aggregate_row['diversity'] != grid_row['evaluation']['diversity']
                or grid_row['evaluation']['split'] != 'valid'
                or [row['user_id'] for row in grid_row['evaluation']['per_user']] != plan.users['valid']):
                raise ValueError('验证汇总与逐用户凭证不一致。')
        selected_valid = next(row['evaluation'] for row in saved['validation_grid'] if row['lambda'] == weight)
        if saved['reranked_valid'] != selected_valid or saved['baseline_valid'] != saved['validation_grid'][0]['evaluation']:
            raise ValueError('所选验证结果与完整验证网格不一致。')
        for role in ('baseline', 'reranked'):
            if (run[f'{role}_test']['metrics'] != saved[f'{role}_test']['metrics']
                or run[f'{role}_test']['diversity'] != saved[f'{role}_test']['diversity']
                or saved[f'{role}_test']['split'] != 'test'):
                raise ValueError('测试汇总与所选配置逐用户凭证不一致。')
        expected_pair = evaluation.paired_comparison(saved['baseline_test'], saved['reranked_test'])
        if (run['paired']['metrics'] != expected_pair['metrics'] or run['paired']['bootstrap_seed'] != expected_pair['seed']
            or run['paired']['training_seed'] != run['seed']):
            raise ValueError('测试配对区间或种子身份与逐用户凭证不一致。')
        if run['metadata_summary'] != results[0]['metadata_summary']:
            raise ValueError('各种子使用的训练元数据不一致。')
    aggregate = {}
    for role in ('baseline', 'reranked'):
        aggregate[role] = {}
        for metric in METRICS:
            values = [run[f'{role}_test']['metrics' if metric in ('recall', 'ndcg', 'coverage') else 'diversity'][metric] for run in runs]
            aggregate[role][metric] = {'mean': statistics.fmean(values), 'std': statistics.stdev(values)}
    source = plan.protocol['source']
    return {'schema': SCHEMA, 'id': uuid.uuid4().hex, 'status': 'completed',
        'created_at': datetime.now(timezone.utc).isoformat(), 'dataset_id': source['dataset_id'],
        'dataset_version': source['dataset_version'], 'snapshot_sha256': source['snapshot_sha256'],
        'protocol_fingerprint': plan.fingerprint, 'protocol': plan.protocol, 'recipe_fingerprint': recipe_fp,
        'top_k': 10, 'seeds': list(SEEDS), 'source_quality': source['source_quality'], 'recipe': RECIPE,
        'counts': {'test_users': len(plan.users['test']), 'validation_users': len(plan.users['valid']),
            'target_events': plan.protocol['counts']['test']['target_events'], 'candidate_items': len(plan.catalog)},
        'metadata': {'summary': results[0]['metadata_summary'], 'artifact': 'seed42-metadata.npz'},
        'runs': runs, 'aggregate': aggregate,
        'direction': 'reranked minus baseline', 'environment': experiment_artifacts.environment(),
        'assembly_provenance': {'source_file': 'backend/app/diversity_study.py',
            'source_sha256': hashlib.sha256(ASSEMBLY_SOURCE).hexdigest(), 'source_text': ASSEMBLY_SOURCE.decode('utf8'), 'numpy': np.__version__},
        'limitations': ['仅在原BPR前100个未见候选内重排Top10，无法召回池外目标。',
            '95% NDCG保留约束只作用于验证集，不保证测试损失小于5%。',
            '类别为训练段观测的多根ID集合；作者只采用训练段唯一且非空ID，冲突视为未知。',
            '未知元数据相似度置零是排序约定；保守目标不把未知计为多样性，条件指标与覆盖率另列。',
            '三个已有种子与用户bootstrap无法涵盖来源缺陷、全部训练随机性或长期用户体验。',
            '这是已有重排方法的应用评估，没有新训练、原创算法、因果或线上收益结论。', '来源仍待上游核验。']}


def _valid_name(name):
    return bool(re.fullmatch(r'[A-Za-z0-9_-]+\.(?:npz|json)', name))


def save(engine, manifest, payloads):
    target = ablation_study.directory(manifest['id'])
    if target.exists():
        raise ValueError('多样性研究凭证已存在，禁止覆盖。')
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = artifact_paths.staging_directory(target.parent, '.diversity-')
    try:
        files = []
        for name, data in payloads.items():
            if not _valid_name(name) or name == 'study.json' or not isinstance(data, bytes) or len(data) > experiment_artifacts.MAX_FILE_BYTES:
                raise ValueError('多样性研究产物格式或大小异常。')
            (temporary/name).write_bytes(data)
            files.append({'name': name, 'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data)})
        manifest['files'] = sorted(files, key=lambda row: row['name'])
        data = json.dumps(manifest, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(',', ':')).encode()
        if len(data) > 8*1024*1024:
            raise ValueError('多样性研究清单超过8MiB。')
        (temporary/'study.json').write_bytes(data)
        temporary.rename(target)
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
    sha = hashlib.sha256(data).hexdigest()
    summary = {key: manifest[key] for key in ('schema', 'id', 'status', 'created_at', 'dataset_id', 'dataset_version',
        'snapshot_sha256', 'protocol_fingerprint', 'recipe_fingerprint', 'top_k', 'seeds', 'counts', 'source_quality')}
    summary['manifest_sha256'] = sha
    with engine.begin() as conn:
        conn.execute(storage.studies.insert().values(id=manifest['id'], dataset_id=manifest['dataset_id'],
            dataset_version=manifest['dataset_version'], protocol_fingerprint=manifest['protocol_fingerprint'],
            created_at=manifest['created_at'], manifest_sha256=sha, summary=summary))
    return manifest


def load(engine, study_id):
    folder = ablation_study.directory(study_id)
    with engine.connect() as conn:
        row = conn.execute(select(storage.studies).where(storage.studies.c.id == study_id)).mappings().first()
    if not row or row['summary'].get('schema') != SCHEMA:
        raise ValueError('多样性重排研究不存在。')
    path = folder/'study.json'
    if not path.is_file() or path.stat().st_size > 8*1024*1024:
        raise ValueError('多样性研究清单缺失或大小异常。')
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != row['manifest_sha256']:
        raise ValueError('多样性研究清单指纹异常。')
    manifest = json.loads(data)
    if manifest['id'] != study_id or manifest['schema'] != SCHEMA or manifest['dataset_version'] != row['dataset_version']:
        raise ValueError('多样性研究身份异常。')
    for entry in manifest['files']:
        if not _valid_name(entry['name']) or entry['name'] == 'study.json':
            raise ValueError('研究产物文件名非法。')
        saved = folder/entry['name']
        if not saved.is_file() or saved.stat().st_size != entry['bytes'] or hashlib.sha256(saved.read_bytes()).hexdigest() != entry['sha256']:
            raise ValueError('多样性研究产物指纹异常。')
    for run in manifest['runs']:
        with engine.connect() as conn:
            config = conn.execute(select(storage.experiments.c.config).where(storage.experiments.c.id == run['base_experiment_id'])).scalar()
        if not config or config.get('artifact', {}).get('sha256') != run['base_artifact_sha256']:
            raise ValueError('基线实验引用指纹异常。')
        package = experiment_artifacts.load_artifact(run['base_experiment_id'], run['base_artifact_sha256'])
        if package['experiment']['config']['protocol_fingerprint'] != manifest['protocol_fingerprint']:
            raise ValueError('基线实验协议不一致。')
    for source in manifest['environment']['source_files'].values():
        if hashlib.sha256(source['text'].encode('utf8')).hexdigest() != source['sha256']:
            raise ValueError('保存的研究源码指纹异常。')
    return manifest


def run_study(engine, frame, dataset, top_k=10, cancel_check=None, progress=None):
    from research.run_diversity import execute_diversity
    if top_k != 10:
        raise ValueError('当前多样性研究固定Top10。')
    if cancel_check: cancel_check()
    plan = evaluation.prepare_protocol(frame, dataset, top_k=10)
    controls = baselines_for(engine, plan)
    recipe_fp = fingerprint(controls)
    with engine.connect() as conn:
        existing = list(conn.execute(select(storage.studies.c.summary).where(
            storage.studies.c.protocol_fingerprint == plan.fingerprint).order_by(storage.studies.c.created_at.desc())).scalars())
    for summary in existing:
        if summary.get('schema') == SCHEMA and summary.get('recipe_fingerprint') == recipe_fp:
            if progress: progress('复用相同模型、配方与源码的完整多样性研究，未重复计算。')
            result = load(engine, summary['id'])
            if cancel_check: cancel_check()
            return result
    results, payloads = [], {}
    for seed in SEEDS:
        if cancel_check: cancel_check()
        record = controls[seed]
        package = ablation_study.evidence(engine, record)
        if progress: progress(f'复用原BPR seed={seed}；构建前100候选并仅按验证集选择重排强度。')
        result = execute_diversity(frame, dataset, package,
            experiment_artifacts.artifact_directory(record['id'])/'model.npz', seed,
            cancel_check=cancel_check, base_artifact_sha256=record['config']['artifact']['sha256'])
        results.append(result)
        for name, data in result['_artifacts'].items():
            payloads[f'seed{seed}-{name}'] = data
        payloads[f'seed{seed}-evaluation.json'] = json.dumps(result['_evaluation'], ensure_ascii=False,
            sort_keys=True, allow_nan=False, separators=(',', ':')).encode()
        if progress: progress(f'已完成seed={seed}验证选择与单次所选测试评价；没有重新训练BPR。')
    if cancel_check: cancel_check()
    manifest = assemble(plan, controls, results, recipe_fp)
    if cancel_check: cancel_check()
    return save(engine, manifest, payloads)


def bundle_stream(engine, study_id):
    manifest = load(engine, study_id)
    stream = tempfile.SpooledTemporaryFile(max_size=8*1024*1024)
    try:
        with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            files = {'study.json': ablation_study.directory(study_id)/'study.json'}
            files.update({entry['name']: ablation_study.directory(study_id)/entry['name'] for entry in manifest['files']})
            for run in manifest['runs']:
                base_id = run['base_experiment_id']
                package = experiment_artifacts.load_artifact(base_id, run['base_artifact_sha256'])
                for name in ['artifact.json', *[row['name'] for row in package.get('files', [])]]:
                    files[f'baselines/{base_id}/{name}'] = experiment_artifacts.artifact_directory(base_id)/name
            checksums = {}
            for name, path in files.items():
                data = path.read_bytes()
                archive.writestr(name, data)
                checksums[name] = hashlib.sha256(data).hexdigest()
            archive.writestr('checksums.json', json.dumps(checksums, sort_keys=True, indent=2))
        stream.seek(0)
        return stream
    except BaseException:
        stream.close()
        raise
