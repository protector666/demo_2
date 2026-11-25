"""Exploratory per-user positive-pair controls against immutable duration arms."""
import hashlib
import io
import json
import statistics
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from sqlalchemy import select

from . import ablation_study, evaluation, experiment_artifacts, recommendation, storage

SCHEMA = 'matched-support-v1'
SEEDS = ablation_study.SEEDS
COMPARISONS = {'duration': '时长筛选', 'combined': '时长筛选 + 正向互动'}
FROZEN_SOURCES = ('research/bpr.py', 'research/run_bpr.py', 'research/run_ablation.py',
                  'research/duration_calibration.py', 'backend/app/evaluation.py', 'backend/app/recommendation.py')
# Capture the implementation actually loaded, even if a developer edits the file
# while a long-running worker is training. Final manifests bind executed source.
ASSEMBLY_SOURCE = Path(__file__).read_bytes()


def checked_record(engine, run, plan, variant, seed, *, matched=False):
    from research.run_bpr import DEFAULT_CONFIGS, DEFAULT_CHECKPOINTS
    with engine.connect() as conn:
        row = conn.execute(select(storage.experiments).where(storage.experiments.c.id == run['experiment_id'])).mappings().first()
    if not row or row['status'] != 'completed' or row['algorithm'] != 'bpr':
        raise ValueError('匹配研究引用的完成模型不存在。')
    record, source = dict(row), plan.protocol['source']
    config = record['config']
    selection = config.get('training', {}).get('selection', {})
    expected_variant = f'matched_{variant}' if matched else variant
    if (config.get('seed') != seed or config.get('ablation_variant') != expected_variant
        or config.get('protocol_fingerprint') != plan.fingerprint
        or config.get('snapshot_sha256') != source['snapshot_sha256']
        or selection.get('search_configs') != list(DEFAULT_CONFIGS)
        or selection.get('epoch_checkpoints') != list(DEFAULT_CHECKPOINTS)
        or selection.get('test_used_for_selection') is not False
        or config.get('artifact', {}).get('sha256') != run['artifact_sha256']):
        raise ValueError('模型的标签、种子、快照、评价协议或验证预算不兼容。')
    package = ablation_study.evidence(engine, record)
    if package['environment']['packages'].get('numpy') != np.__version__:
        raise ValueError('模型的NumPy环境不兼容。')
    sources = FROZEN_SOURCES + (('research/matched_labels.py', 'research/run_matched.py') if matched else ())
    for relative in sources:
        saved = package['environment']['source_files'].get(relative, {})
        if saved.get('sha256') != hashlib.sha256((experiment_artifacts.PROJECT / relative).read_bytes()).hexdigest():
            raise ValueError(f'模型的冻结训练或评估源码不兼容：{relative}')
    return record


def parent_for(engine, plan):
    with engine.connect() as conn:
        rows = list(conn.execute(select(storage.studies).where(
            storage.studies.c.protocol_fingerprint == plan.fingerprint,
            storage.studies.c.dataset_version == plan.protocol['source']['dataset_version'])
            .order_by(storage.studies.c.created_at.desc())).mappings())
    for row in rows:
        if row['summary'].get('schema') not in (None, 'fixed-target-ablation-v2'):
            continue
        parent = ablation_study.load_study(engine, row['id'])
        if parent.get('schema') != 'fixed-target-ablation-v2':
            continue
        targets = {}
        for variant in COMPARISONS:
            arm = next(item for item in parent['variants'] if item['variant'] == variant)
            if [run['seed'] for run in arm['runs']] != list(SEEDS):
                raise ValueError('上阶段研究的训练种子不完整。')
            targets[variant] = {run['seed']: checked_record(engine, run, plan, variant, run['seed']) for run in arm['runs']}
        return parent, row['manifest_sha256'], targets
    raise ValueError('需要先完成兼容的固定目标四组消融研究；不会静默重训或变更目标组。')


def references(manifest):
    return {run[f'{role}_experiment_id']: run[f'{role}_artifact_sha256']
            for comparison in manifest['comparisons'] for run in comparison['runs'] for role in ('target', 'control')}


def assemble(engine, plan, parent, parent_sha, targets, controls):
    from research.matched_labels import matched_training_labels
    comparisons = []
    for variant, label in COMPARISONS.items():
        runs = []
        for seed in SEEDS:
            target, control = targets[variant][seed], controls[variant][seed]
            target = checked_record(engine, {'experiment_id': target['id'],
                'artifact_sha256': target['config']['artifact']['sha256']}, plan, variant, seed)
            control = checked_record(engine, {'experiment_id': control['id'],
                'artifact_sha256': control['config']['artifact']['sha256']}, plan, variant, seed, matched=True)
            _, expected, _, selection_bytes = matched_training_labels(plan.train, f'matched_{variant}', seed)
            target_training = target['config']['training']['ablation']
            control_training = control['config']['training']['matched']
            if any(control_training.get(key) != value for key, value in expected.items()):
                raise ValueError('匹配研究的抽样摘要与训练快照重建不一致。')
            selection_path = experiment_artifacts.artifact_directory(control['id']) / 'selection.npz'
            with np.load(io.BytesIO(selection_bytes), allow_pickle=False) as expected_selection, np.load(selection_path, allow_pickle=False) as saved_selection:
                if (set(expected_selection.files) != set(saved_selection.files)
                    or any(not np.array_equal(expected_selection[name], saved_selection[name]) for name in expected_selection.files)):
                    raise ValueError('匹配研究的逐用户数量或抽样NPZ凭证与重建不一致。')
            if (target_training['selected_positive_pairs'] != expected['target_positive_pairs']
                or target_training['train_pair_sha256'] != expected['target_train_pair_sha256']
                or target_training['selected_positive_pairs'] != control_training['selected_positive_pairs']
                or control_training['train_pair_sha256'] != expected['train_pair_sha256']
                or not control_training['per_user_counts_match'] or not control_training['mandatory_pairs_retained']):
                raise ValueError('每用户正例对数匹配或明确反馈保留核验失败。')
            left = ablation_study.evidence(engine, control)['evaluation']['test']
            right = ablation_study.evidence(engine, target)['evaluation']['test']
            paired = evaluation.paired_comparison(left, right)
            if paired['protocol_fingerprint'] != plan.fingerprint:
                raise ValueError('匹配研究评价协议不一致。')
            runs.append({'seed': seed, 'protocol_fingerprint': plan.fingerprint,
                'target_experiment_id': target['id'], 'control_experiment_id': control['id'],
                'target_artifact_sha256': target['config']['artifact']['sha256'],
                'control_artifact_sha256': control['config']['artifact']['sha256'],
                'target_metrics': target['metrics'], 'control_metrics': control['metrics'],
                'target_training': target_training, 'control_training': control_training,
                'target_selected': target['config']['training']['selection']['selected'],
                'control_selected': control['config']['training']['selection']['selected'],
                'paired': {**paired, 'seed': seed, 'training_seed': seed, 'bootstrap_seed': paired['seed']},
                'support': {'target_pairs': target_training['selected_positive_pairs'],
                    'control_pairs': control_training['selected_positive_pairs'],
                    'per_user_counts_match': True, 'mandatory_pairs_retained': True}})
        aggregate = {role: {metric: {'mean': statistics.fmean(run[f'{role}_metrics'][metric] for run in runs),
            'std': statistics.stdev(run[f'{role}_metrics'][metric] for run in runs)}
            for metric in ('recall', 'ndcg', 'coverage')} for role in ('target', 'control')}
        comparisons.append({'id': variant, 'label': label, 'target_variant': variant,
            'control_variant': f'matched_{variant}', 'runs': runs, 'aggregate': aggregate})
    source, code = plan.protocol['source'], ASSEMBLY_SOURCE
    return {'schema': SCHEMA, 'id': uuid.uuid4().hex, 'status': 'completed',
        'created_at': datetime.now(timezone.utc).isoformat(), 'dataset_id': source['dataset_id'],
        'dataset_version': source['dataset_version'], 'snapshot_sha256': source['snapshot_sha256'],
        'protocol_fingerprint': plan.fingerprint, 'protocol': plan.protocol, 'top_k': plan.protocol['top_k'],
        'source_quality': source['source_quality'], 'seeds': list(SEEDS),
        'parent_study': {'id': parent['id'], 'manifest_sha256': parent_sha},
        'counts': {'test_users': len(plan.users['test']), 'target_events': plan.protocol['counts']['test']['target_events'],
            'candidate_items': len(plan.catalog)}, 'comparisons': comparisons,
        'assembly_provenance': {'source_file': 'backend/app/matched_study.py',
            'source_sha256': hashlib.sha256(code).hexdigest(), 'source_text': code.decode('utf8'), 'numpy': np.__version__},
        'sampling': {'partition': 'train', 'unit': 'distinct user-item positive pair', 'scope': 'each training user',
            'selection_seed': 'same as training seed', 'method': 'stable SHA256 ranking with mandatory known positive feedback',
            'pool': {'duration': 'raw', 'combined': 'multi'}, 'test_used_for_sampling': False},
        'direction': 'target minus matched control',
        'limitations': ['逐用户匹配正例对数，BPR按对去重；事件条数可能不同。',
            '验证网格和检查点一致，但最终轮数与总梯度更新数可能不同，逐组列出。',
            '选择种子和优化种子相同；三次联合随机实现不能分离掩码方差与优化方差。',
            '目标组来自上一阶段，不按测试指标挑选；这是探索性后续比较，未校正多重比较。',
            '固定原始评价用户、目标及候选，不能据此宣称因果去偏或线上提升。', '来源仍待上游核验。']}


def save(engine, manifest):
    folder = ablation_study.directory(manifest['id'])
    data = json.dumps(manifest, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(',', ':')).encode()
    folder.mkdir(parents=True, exist_ok=False)
    (folder / 'study.json').write_bytes(data)
    summary = {key: manifest[key] for key in ('schema', 'id', 'status', 'dataset_id', 'dataset_version',
        'snapshot_sha256', 'protocol_fingerprint', 'created_at', 'top_k', 'seeds', 'counts', 'source_quality', 'parent_study')}
    sha = hashlib.sha256(data).hexdigest()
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
        raise ValueError('正例对数匹配研究不存在。')
    path = folder / 'study.json'
    if not path.is_file() or path.stat().st_size > 8 * 1024 * 1024:
        raise ValueError('匹配研究文件缺失或大小异常。')
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != row['manifest_sha256']:
        raise ValueError('匹配研究凭证指纹异常。')
    manifest = json.loads(data)
    if manifest['id'] != study_id or manifest['schema'] != SCHEMA or manifest['dataset_version'] != row['dataset_version']:
        raise ValueError('匹配研究身份异常。')
    with engine.connect() as conn:
        parent = conn.execute(select(storage.studies.c.manifest_sha256).where(
            storage.studies.c.id == manifest['parent_study']['id'])).scalar()
        records = {r['id']: dict(r) for r in conn.execute(select(storage.experiments).where(
            storage.experiments.c.id.in_(references(manifest)))).mappings()}
    if parent != manifest['parent_study']['manifest_sha256']:
        raise ValueError('上阶段研究引用指纹异常。')
    ablation_study.load_study(engine, manifest['parent_study']['id'])
    for experiment_id, sha in references(manifest).items():
        if experiment_id not in records or records[experiment_id]['config'].get('artifact', {}).get('sha256') != sha:
            raise ValueError('匹配研究实验引用异常。')
        package = experiment_artifacts.load_artifact(experiment_id, sha)
        if package['experiment']['config']['protocol_fingerprint'] != manifest['protocol_fingerprint']:
            raise ValueError('匹配研究评价协议异常。')
    return manifest


def run_study(engine, frame, dataset, top_k=10, cancel_check=None, progress=None):
    from research.run_matched import execute_matched
    plan = evaluation.prepare_protocol(frame, dataset, top_k=top_k)
    parent, parent_sha, targets = parent_for(engine, plan)
    if progress: progress(f"复用上阶段目标组 {parent['id']}；固定评价目标，逐用户匹配正例对数。")
    controls = {variant: {} for variant in COMPARISONS}
    with engine.connect() as conn:
        candidates = [dict(row) for row in conn.execute(select(storage.experiments).where(
            storage.experiments.c.dataset_id == dataset['id'], storage.experiments.c.status == 'completed')
            .order_by(storage.experiments.c.created_at.desc())).mappings()]
    for variant in COMPARISONS:
        for seed in SEEDS:
            if cancel_check: cancel_check()
            for candidate in candidates:
                if candidate['config'].get('matched_variant') != f'matched_{variant}' or candidate['config'].get('seed') != seed:
                    continue
                try:
                    controls[variant][seed] = checked_record(engine, {'experiment_id': candidate['id'],
                        'artifact_sha256': candidate['config']['artifact']['sha256']}, plan, variant, seed, matched=True)
                except ValueError:
                    continue
                break
            if seed in controls[variant]:
                if progress: progress(f'复用已核验匹配组 {variant} / seed={seed}，未重新训练。')
                continue
            if progress: progress(f'训练匹配组 {variant} / seed={seed}，仅按验证选择模型。')
            result = execute_matched(frame, dataset, top_k, seed, f'matched_{variant}', cancel_check=cancel_check)
            controls[variant][seed] = recommendation.persist_result(engine, result, cancel_check=cancel_check)
            if progress: progress(f'保存匹配组 {variant} / seed={seed}。')
    if cancel_check: cancel_check()
    manifest = assemble(engine, plan, parent, parent_sha, targets, controls)
    if cancel_check: cancel_check()
    return save(engine, manifest)


def bundle_stream(engine, study_id):
    manifest = load(engine, study_id)
    stream = tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024)
    try:
        with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            checksums = {}
            files = {'study.json': ablation_study.directory(study_id) / 'study.json',
                'parent-study.json': ablation_study.directory(manifest['parent_study']['id']) / 'study.json'}
            for experiment_id, sha in references(manifest).items():
                package = experiment_artifacts.load_artifact(experiment_id, sha)
                for name in ['artifact.json', *[entry['name'] for entry in package.get('files', [])]]:
                    files[f'experiments/{experiment_id}/{name}'] = experiment_artifacts.artifact_directory(experiment_id) / name
            for name, path in files.items():
                payload = path.read_bytes()
                archive.writestr(name, payload)
                checksums[name] = hashlib.sha256(payload).hexdigest()
            archive.writestr('checksums.json', json.dumps(checksums, sort_keys=True, indent=2))
        stream.seek(0)
        return stream
    except BaseException:
        stream.close()
        raise
