"""One immutable, validation-selected VK benchmark; independent of old models."""
import hashlib
import html
import io
import json
import os
import platform
import re
import shutil
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import select

from . import artifact_paths, evaluation, pipeline, recommendation, storage, vk_evaluation, vk_rankers

SCHEMA = 'vk-official-benchmark-v1'
SOURCE_BYTES = Path(__file__).read_bytes()
EXECUTED_SOURCES = {'vk_evaluation.py': vk_evaluation.SOURCE_BYTES, 'vk_rankers.py': vk_rankers.SOURCE_BYTES,
    'vk_benchmark.py': SOURCE_BYTES, 'evaluation.py': Path(evaluation.__file__).read_bytes()}


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False).encode('utf8')


def directory(study_id):
    if not isinstance(study_id, str) or not re.fullmatch('[a-f0-9]{32}', study_id):
        raise ValueError('非法VK研究标识。')
    return Path(os.getenv('PULSELENS_STUDY_ROOT', str(storage.DATA / 'studies'))) / study_id


def recipe():
    return {'rules': vk_rankers.RECIPE, 'source_sha256': {key: hashlib.sha256(value).hexdigest() for key, value in EXECUTED_SOURCES.items()},
        'numpy': np.__version__, 'pandas': pd.__version__, 'python': platform.python_version()}


def summary(manifest):
    return {key: manifest[key] for key in ('schema', 'id', 'status', 'created_at', 'dataset_id', 'dataset_version',
        'snapshot_sha256', 'protocol_fingerprint', 'recipe_fingerprint', 'top_k', 'counts', 'selection', 'results', 'paired', 'limitations')}


def validate_evidence(plan, evidence):
    if evidence.get('protocol') != plan.protocol or evidence.get('recipe_rules') != vk_rankers.RECIPE:
        raise ValueError('VK保存协议或模型配方不符。')
    expected = {'popularity-valid': 'valid', 'popularity-test': 'test', 'itemknn-test': 'test',
        **{f'itemknn-{n}-valid': 'valid' for n in vk_rankers.NEIGHBOR_GRID}}
    if set(evidence.get('evaluations', {})) != set(expected):
        raise ValueError('VK验证网格或测试结果不完整。')
    for key, split in expected.items():
        value = evidence['evaluations'][key]
        if value != vk_evaluation.score_rows(plan, split, value['per_user']):
            raise ValueError('VK保存指标、目标或用户与实际排名不符。')
    grid = [{'neighbors': n, 'metrics': evidence['evaluations'][f'itemknn-{n}-valid']['metrics']}
        for n in vk_rankers.NEIGHBOR_GRID]
    if any(row['metrics']['ndcg'] is None for row in grid):
        raise ValueError('VK验证用户为空，不能选择参数。')
    selected = min(grid, key=lambda row: (-row['metrics']['ndcg'], row['neighbors']))['neighbors']
    selection = {'partition': 'valid', 'metric': 'macro NDCG@10', 'grid': grid, 'neighbors': selected,
        'tie_break': 'lower neighbors', 'test_used_for_selection': False}
    if evidence.get('selection') != selection:
        raise ValueError('VK参数必须由完整验证网格选择，不能按测试成绩选参。')
    paired = vk_evaluation.paired(evidence['evaluations']['popularity-test'], evidence['evaluations']['itemknn-test'])
    return selection, paired


def html_report(manifest):
    def pct(value):
        return '未定义' if value is None else f'{value * 100:.4f}%'
    rows = ''.join('<tr><th>' + name + '</th>' + ''.join(f'<td>{pct(manifest["results"][name][key])}</td>' for key in ('recall', 'ndcg', 'coverage')) + '</tr>'
        for name in ('popularity', 'itemknn'))
    intervals = ''.join(f"<li>{key}: ItemKNN − Popularity = {value['difference']*100:.4f} 个百分点，95%配对区间 [{value['ci_lower']*100:.4f}, {value['ci_upper']*100:.4f}]。</li>"
        for key in ('recall', 'ndcg') for value in [manifest['paired']['metrics'][key]])
    warnings = ''.join(f'<li>{html.escape(text)}</li>' for text in manifest['limitations'])
    counts = html.escape(json.dumps(manifest['counts'], ensure_ascii=False, sort_keys=True, indent=2))
    return f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>VK 官方划分基线</title><style>body{{font:16px/1.8 system-ui,sans-serif;max-width:980px;margin:40px auto;padding:0 24px;color:#202b43}}h1{{color:#655ae8}}table{{border-collapse:collapse;width:100%}}td,th{{padding:12px;border-bottom:1px solid #dbe2ef;text-align:left}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;background:#f4f6fc;padding:18px}}code{{overflow-wrap:anywhere}}@media print{{body{{margin:0}}}}</style><h1>VK-LSVD 官方周次推荐基线</h1><p>版本 <code>{html.escape(manifest['dataset_version'])}</code>；协议 <code>{manifest['protocol_fingerprint']}</code>。</p><p>train=week_00–24，valid=week_25，test=week_26；固定Top10。模型只使用训练信息，验证NDCG选近邻数 {manifest['selection']['neighbors']}，测试仅评价选定方案。</p><table><tr><th>模型</th><th>Recall@10</th><th>NDCG@10</th><th>目录覆盖率</th></tr>{rows}</table><ul>{intervals}</ul><h2>排除与分母</h2><pre>{counts}</pre><h2>解释边界</h2><ul>{warnings}</ul></html>'''.encode('utf8')


def _publish(engine, manifest, evidence, cancel_check):
    target = directory(manifest['id'])
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = artifact_paths.staging_directory(target.parent, '.vkbenchmark-')
    try:
        files = {'evaluation.json': json_bytes(evidence), 'report.html': html_report(manifest),
            'protocol.json': json_bytes(evidence['protocol']), **{f'source-{key}': value for key, value in EXECUTED_SOURCES.items()}}
        manifest['files'] = [{'name': name, 'bytes': len(payload), 'sha256': hashlib.sha256(payload).hexdigest()} for name, payload in sorted(files.items())]
        for name, payload in files.items():
            (temporary / name).write_bytes(payload)
        data = json_bytes(manifest)
        (temporary / 'study.json').write_bytes(data)
        cancel_check()
        temporary.rename(target)
        cancel_check()
        with engine.begin() as conn:
            conn.execute(storage.studies.insert().values(id=manifest['id'], dataset_id='vk_lsvd',
                dataset_version=manifest['dataset_version'], protocol_fingerprint=manifest['protocol_fingerprint'],
                created_at=manifest['created_at'], manifest_sha256=hashlib.sha256(data).hexdigest(), summary=summary(manifest)))
        return manifest
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)


def load(engine, study_id):
    folder = directory(study_id)
    with engine.connect() as conn:
        record = conn.execute(select(storage.studies).where(storage.studies.c.id == study_id)).mappings().first()
    if not record or record['summary'].get('schema') != SCHEMA:
        raise ValueError('VK官方划分研究不存在或类型不符。')
    data = (folder / 'study.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != record['manifest_sha256']:
        raise ValueError('VK研究清单指纹不符。')
    manifest = json.loads(data)
    if manifest.get('schema') != SCHEMA or manifest.get('id') != study_id or summary(manifest) != record['summary']:
        raise ValueError('VK研究清单与登记摘要不一致。')
    if (record['dataset_id'] != 'vk_lsvd' or record['dataset_version'] != manifest['dataset_version']
            or record['protocol_fingerprint'] != manifest['protocol_fingerprint']):
        raise ValueError('VK研究的数据库来源登记不一致。')
    expected = {'evaluation.json', 'report.html', 'protocol.json', *{f'source-{name}' for name in EXECUTED_SOURCES}}
    entries = manifest.get('files', [])
    if len(entries) != len(expected) or {item['name'] for item in entries} != expected:
        raise ValueError('VK研究文件集合不完整。')
    for item in entries:
        payload = (folder / item['name']).read_bytes()
        if len(payload) != item['bytes'] or hashlib.sha256(payload).hexdigest() != item['sha256']:
            raise ValueError('VK研究文件指纹不符：' + item['name'])
    dataset = manifest['dataset']
    if (dataset.get('id') != 'vk_lsvd' or dataset.get('version') != manifest['dataset_version']
            or dataset.get('snapshot_sha256') != manifest['snapshot_sha256']
            or set(manifest['recipe']['source_sha256']) != set(EXECUTED_SOURCES)
            or any(hashlib.sha256((folder / f'source-{name}').read_bytes()).hexdigest() != sha
                for name, sha in manifest['recipe']['source_sha256'].items())):
        raise ValueError('VK快照身份或执行源码凭证不一致。')
    path = pipeline.snapshot_directory('vk_lsvd', manifest['dataset_version']) / 'data.csv'
    if pipeline.sha256_file(path) != manifest['snapshot_sha256']:
        raise ValueError('VK研究来源快照指纹不符。')
    plan = vk_evaluation.prepare(pipeline.deserialize(pd.read_csv(path, dtype=str, keep_default_na=False)), dataset)
    evidence = json.loads((folder / 'evaluation.json').read_bytes())
    selection, paired = validate_evidence(plan, evidence)
    results = {name: evidence['evaluations'][f'{name}-test']['metrics'] for name in ('popularity', 'itemknn')}
    if (manifest['protocol_fingerprint'] != plan.fingerprint or manifest['counts'] != plan.protocol['counts']
            or manifest['selection'] != selection or manifest['paired'] != paired or manifest['results'] != results
            or manifest['recipe_fingerprint'] != evaluation.digest(manifest['recipe'])
            or manifest['recipe']['rules'] != vk_rankers.RECIPE
            or json.loads((folder / 'protocol.json').read_bytes()) != plan.protocol
            or (folder / 'report.html').read_bytes() != html_report(manifest)):
        raise ValueError('VK研究公示结果与固定协议或保存证据不符。')
    return manifest


def run_study(engine, frame, dataset, top_k=10, cancel_check=lambda: None, progress=None):
    if top_k != 10:
        raise ValueError('VK基线固定Top10，不能在测试结果上搜索K。')
    dataset = recommendation.snapshot_dataset(engine, dataset)
    plan = vk_evaluation.prepare(frame, dataset)
    if not plan.users['valid'] or not plan.users['test']:
        raise ValueError('VK官方划分没有足够的共同合格验证/测试用户，请扩充独立数据版本。')
    frozen_recipe = recipe()
    recipe_fp = evaluation.digest(frozen_recipe)
    with engine.connect() as conn:
        previous = list(conn.execute(select(storage.studies).where(storage.studies.c.dataset_id == 'vk_lsvd',
            storage.studies.c.protocol_fingerprint == plan.fingerprint).order_by(storage.studies.c.created_at.desc())).mappings())
    for row in previous:
        if row['summary'].get('schema') == SCHEMA and row['summary'].get('recipe_fingerprint') == recipe_fp:
            cancel_check()
            if progress:
                progress('复用相同快照、协议与源码配方的已核验VK结果，不重复拟合。')
            return load(engine, row['id'])
    cancel_check()
    values = {}
    pop = vk_rankers.Ranker(plan, 'popularity', cancel_check)
    knn = vk_rankers.Ranker(plan, 'itemknn', cancel_check)
    values['popularity-valid'] = vk_evaluation.evaluate(plan, pop, 'valid', cancel_check=cancel_check)
    for neighbors in vk_rankers.NEIGHBOR_GRID:
        if progress:
            progress(f'仅在官方验证周评估ItemKNN近邻数={neighbors}。')
        values[f'itemknn-{neighbors}-valid'] = vk_evaluation.evaluate(plan, knn, 'valid', neighbors, cancel_check)
    grid = [{'neighbors': n, 'metrics': values[f'itemknn-{n}-valid']['metrics']} for n in vk_rankers.NEIGHBOR_GRID]
    selected = min(grid, key=lambda row: (-row['metrics']['ndcg'], row['neighbors']))['neighbors']
    selection = {'partition': 'valid', 'metric': 'macro NDCG@10', 'grid': grid, 'neighbors': selected,
        'tie_break': 'lower neighbors', 'test_used_for_selection': False}
    if progress:
        progress(f'验证选定近邻数={selected}；现在仅评价Popularity与所选ItemKNN的官方测试周。')
    values['popularity-test'] = vk_evaluation.evaluate(plan, pop, 'test', cancel_check=cancel_check)
    values['itemknn-test'] = vk_evaluation.evaluate(plan, knn, 'test', selected, cancel_check)
    evidence = {'protocol': plan.protocol, 'recipe_rules': vk_rankers.RECIPE, 'selection': selection, 'evaluations': values}
    _, paired = validate_evidence(plan, evidence)
    manifest = {'schema': SCHEMA, 'id': uuid.uuid4().hex, 'status': 'completed', 'created_at': datetime.now(timezone.utc).isoformat(),
        'dataset_id': 'vk_lsvd', 'dataset_version': dataset['version'], 'snapshot_sha256': dataset['snapshot_sha256'],
        'dataset': dataset, 'source_quality': dataset['quality']['source_quality'], 'protocol_fingerprint': plan.fingerprint,
        'recipe': frozen_recipe, 'recipe_fingerprint': recipe_fp, 'top_k': 10, 'counts': plan.protocol['counts'],
        'selection': selection, 'results': {name: values[f'{name}-test']['metrics'] for name in ('popularity', 'itemknn')},
        'paired': paired, 'limitations': ['本地固定用户子样本、训练可见目录内的暖用户新目标评估，不是全平台成绩。',
            '采用项目自定相关标签和候选规则，并非复刻官方挑战赛完整协议；不与ShortVideo绝对成绩混榜。',
            '用户bootstrap只描述该样本内用户差异，不涵盖来源、抽样、模型选择或平台曝光机制的不确定性。',
            '保留255秒边界和未知反馈；没有精确时间、内容类别、真实视频CTR或线上A/B证据。']}
    return _publish(engine, manifest, evidence, cancel_check)


def bundle(engine, study_id):
    manifest = load(engine, study_id)
    stream = tempfile.SpooledTemporaryFile(max_size=8*1024*1024)
    try:
        with zipfile.ZipFile(stream, 'w', zipfile.ZIP_DEFLATED) as archive:
            checksums = {}
            for name in ['study.json', *[item['name'] for item in manifest['files']]]:
                payload = (directory(study_id) / name).read_bytes()
                archive.writestr(name, payload)
                checksums[name] = hashlib.sha256(payload).hexdigest()
            archive.writestr('checksums.json', json_bytes(checksums))
        stream.seek(0)
        return stream
    except BaseException:
        stream.close()
        raise
