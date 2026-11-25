"""Controlled training-label studies over one frozen ranking evaluation plan."""
import hashlib
import json
import os
import re
import statistics
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from sqlalchemy import select

from . import evaluation, experiment_artifacts, recommendation, storage

SEEDS = (42, 7, 2026)
VARIANTS = {'raw': ('原始训练标签', False, False), 'duration': ('时长分桶筛选', True, False),
            'multi': ('增加明确正向互动', False, True), 'combined': ('时长筛选 + 正向互动', True, True)}


def study_root():
    return Path(os.getenv('PULSELENS_STUDY_ROOT', str(storage.DATA / 'studies')))


def directory(study_id):
    if not re.fullmatch(r'[a-f0-9]{32}', study_id):
        raise ValueError('非法研究标识。')
    return study_root() / study_id


def evidence(engine, record):
    return experiment_artifacts.load_artifact(record['id'], record['config'].get('artifact', {}).get('sha256'))


def controls_for(engine, plan):
    """Reuse the latest matching run by time, never choose by test score."""
    from research.run_bpr import DEFAULT_CONFIGS, DEFAULT_CHECKPOINTS
    source = plan.protocol['source']
    with engine.connect() as conn:
        candidates = [dict(row) for row in conn.execute(select(storage.experiments).where(
            storage.experiments.c.dataset_id == source['dataset_id'], storage.experiments.c.algorithm == 'bpr',
            storage.experiments.c.status == 'completed').order_by(storage.experiments.c.created_at.desc())).mappings()]
    found = {}
    for record in candidates:
        config = record['config']
        seed = config.get('seed')
        selection = config.get('training', {}).get('selection', {})
        if seed not in SEEDS or seed in found or config.get('ablation_variant'):
            continue
        if config.get('protocol_fingerprint') != plan.fingerprint or config.get('snapshot_sha256') != source['snapshot_sha256']:
            continue
        if selection.get('search_configs') != list(DEFAULT_CONFIGS) or selection.get('epoch_checkpoints') != list(DEFAULT_CHECKPOINTS):
            continue
        if selection.get('test_used_for_selection') is not False:
            continue
        package = evidence(engine, record)
        if package['environment'].get('packages', {}).get('numpy') != np.__version__:
            continue
        # A reusable control must have been trained by this exact frozen model/runner.
        for relative in ('research/bpr.py', 'research/run_bpr.py', 'backend/app/evaluation.py', 'backend/app/recommendation.py'):
            saved = package['environment']['source_files'].get(relative, {})
            if saved.get('sha256') != hashlib.sha256((experiment_artifacts.PROJECT / relative).read_bytes()).hexdigest():
                break
        else:
            found[seed] = record
    return found


def factorial_effects(packages):
    output = []
    for seed in SEEDS:
        rows = {variant: {row['user_id']: row for row in packages[variant][seed]['evaluation']['test']['per_user']}
                for variant in VARIANTS}
        users = sorted(rows['raw'])
        if any(set(values) != set(users) for values in rows.values()):
            raise ValueError('消融组的评估用户不一致。')
        metrics = {}
        for metric in ('recall', 'ndcg'):
            values = {variant: np.asarray([rows[variant][user][metric] for user in users]) for variant in VARIANTS}
            differences = {
                'duration_main': ((values['duration'] - values['raw']) + (values['combined'] - values['multi'])) / 2,
                'multi_main': ((values['multi'] - values['raw']) + (values['combined'] - values['duration'])) / 2,
                'interaction': values['combined'] - values['duration'] - values['multi'] + values['raw']}
            metrics[metric] = {}
            for key, vector in differences.items():
                ci = evaluation.bootstrap_interval(vector, samples=2000)
                metrics[metric][key] = {'difference': float(vector.mean()), 'ci_lower': ci[0], 'ci_upper': ci[1]}
        output.append({'seed': seed, 'metrics': metrics})
    return output


def assemble_study(engine, plan, records, reused_ids):
    from research.duration_calibration import training_labels, retained_history_diagnostics
    raw_mask, raw_summary, _ = training_labels(plan.train, 'raw')
    raw_summary['retained_history'] = retained_history_diagnostics(plan, raw_mask)
    packages = {variant: {seed: evidence(engine, records[variant][seed]) for seed in SEEDS} for variant in VARIANTS}
    variants = []
    for variant, (label, duration, multi) in VARIANTS.items():
        runs, paired = [], []
        for seed in SEEDS:
            record = records[variant][seed]
            package = packages[variant][seed]
            test = package['evaluation']['test']
            control = packages['raw'][seed]['evaluation']['test']
            comparison = evaluation.paired_comparison(control, test)
            if comparison['protocol_fingerprint'] != plan.fingerprint:
                raise ValueError('消融组的评价协议发生变化。')
            training_summary = record['config'].get('training', {}).get('ablation', {})
            if variant == 'raw':
                training_summary = {**raw_summary, 'summary_origin': 'derived from fixed raw train labels; reused experiment unchanged',
                    'optimizer_triplet_updates': record['config']['training']['training_positive_pairs'] * record['config']['training']['selection']['selected']['epochs']}
            runs.append({'seed': seed, 'experiment_id': record['id'], 'metrics': record['metrics'],
                'artifact_sha256': record['config']['artifact']['sha256'],
                'reused_control': record['id'] in reused_ids,
                'training_summary': training_summary,
                'selected_model': record['config']['training']['selection']['selected']})
            paired.append({**comparison, 'seed': seed, 'training_seed': seed, 'bootstrap_seed': comparison['seed']})
        aggregate = {metric: {'mean': statistics.fmean(run['metrics'][metric] for run in runs),
            'std': statistics.stdev(run['metrics'][metric] for run in runs)} for metric in ('recall', 'ndcg', 'coverage')}
        variants.append({'variant': variant, 'label': label, 'duration_calibrated': duration,
            'multi_behavior': multi, 'runs': runs, 'aggregate': aggregate, 'paired': paired})
    calibration = records['duration'][SEEDS[0]]['config']['training']['ablation']['calibration_summary']
    source = plan.protocol['source']
    assembly_source = Path(__file__).read_bytes()
    return {'schema': 'fixed-target-ablation-v2', 'id': uuid.uuid4().hex, 'status': 'completed',
        'assembly_provenance': {'source_file': 'backend/app/ablation_study.py',
            'source_sha256': hashlib.sha256(assembly_source).hexdigest(), 'source_text': assembly_source.decode('utf8'),
            'numpy': np.__version__, 'purpose': 'aggregate existing immutable experiment evidence; no retraining'},
        'created_at': datetime.now(timezone.utc).isoformat(), 'dataset_id': source['dataset_id'],
        'dataset_version': source['dataset_version'], 'snapshot_sha256': source['snapshot_sha256'],
        'source_quality': source['source_quality'], 'protocol_fingerprint': plan.fingerprint,
        'top_k': plan.protocol['top_k'], 'seeds': list(SEEDS),
        'counts': {'test_users': len(plan.users['test']), 'target_events': plan.protocol['counts']['test']['target_events'],
                   'candidate_items': len(plan.catalog)},
        'variants': variants, 'factorial_effects': factorial_effects(packages),
        'calibration': {'method': 'upper_ecdf_capped_ratio', 'fit_partition': 'train',
            'duration_quantile_positions': [0, .25, .5, .75, 1], 'min_support': 100, 'threshold': .75,
            'positive_rule': '(watch>3 AND ECDF>=.75) OR explicitly known liked', 'fitted_summary': calibration},
        'control_policy': 'latest matching frozen raw BPR per seed by creation time; no selection by test metric',
        'search_budget': {'configs': 4, 'epoch_checkpoints': [10, 30], 'validation_checks_per_variant_seed': 8,
            'note': '相同模型搜索预算与轮数；训练正例数不同，梯度更新数不同，逐实验记录。'},
        'conclusion': '全部组使用固定评价目标；请结合逐种子配对区间、样本标准差及训练正例变化解读结果，不能据此宣称因果去偏或线上提升。',
        'limitations': ['分桶与ECDF仅拟合训练，q=.75事先固定，未按测试选择阈值。',
            '多行为只增加明确已知正向反馈；没有隐式排除负反馈。',
            '原始评价暖用户固定，筛选后零正例用户仍保留。',
            '三种子标准差与按用户置信区间描述不同不确定性，多项比较未作显著性校正。',
            '训练标签筛选同时改变正例量；这不是对时长偏差的因果校正。', '来源仍待上游核验。']}


def save_study(engine, manifest):
    target = directory(manifest['id'])
    data = json.dumps(manifest, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(',', ':')).encode()
    if target.exists():
        raise ValueError('研究凭证已存在，禁止覆盖。')
    target.mkdir(parents=True)
    path = target / 'study.json'
    path.write_bytes(data)
    sha = hashlib.sha256(data).hexdigest()
    summary = {key: manifest[key] for key in ['id', 'status', 'dataset_id', 'dataset_version', 'snapshot_sha256',
        'protocol_fingerprint', 'created_at', 'top_k', 'seeds', 'counts', 'source_quality']}
    summary['manifest_sha256'] = sha
    with engine.begin() as conn:
        conn.execute(storage.studies.insert().values(id=manifest['id'], dataset_id=manifest['dataset_id'],
            dataset_version=manifest['dataset_version'], protocol_fingerprint=manifest['protocol_fingerprint'],
            created_at=manifest['created_at'], manifest_sha256=sha, summary=summary))
    return manifest


def load_study(engine, study_id, verify_experiments=True):
    path = directory(study_id) / 'study.json'
    with engine.connect() as conn:
        record = conn.execute(select(storage.studies).where(storage.studies.c.id == study_id)).mappings().first()
    if not record or not path.is_file():
        raise ValueError('研究凭证不存在。')
    data = path.read_bytes()
    if len(data) > 8 * 1024 * 1024 or hashlib.sha256(data).hexdigest() != record['manifest_sha256']:
        raise ValueError('研究凭证指纹异常。')
    manifest = json.loads(data)
    if manifest['id'] != study_id or manifest['dataset_version'] != record['dataset_version']:
        raise ValueError('研究凭证身份不一致。')
    if verify_experiments:
        for variant in manifest['variants']:
            for run in variant['runs']:
                with engine.connect() as conn:
                    experiment = conn.execute(select(storage.experiments).where(storage.experiments.c.id == run['experiment_id'])).mappings().first()
                if not experiment or experiment['config'].get('artifact', {}).get('sha256') != run['artifact_sha256']:
                    raise ValueError('研究引用的实验凭证不一致。')
                package = evidence(engine, experiment)
                if package['experiment']['config']['protocol_fingerprint'] != manifest['protocol_fingerprint']:
                    raise ValueError('研究引用了不同评价协议。')
    return manifest


def run_study(engine, frame, dataset, top_k=10, cancel_check=None, progress=None):
    from research.run_ablation import execute_ablation
    from research.run_bpr import execute_bpr
    plan = evaluation.prepare_protocol(frame, dataset, top_k=top_k)
    if not plan.users['valid'] or not plan.users['test']:
        raise ValueError('消融研究需要固定协议下非空的验证与测试用户。')
    controls = controls_for(engine, plan)
    reused_ids = {record['id'] for record in controls.values()}
    records = {'raw': controls, **{variant: {} for variant in ('duration', 'multi', 'combined')}}
    done = 0
    for variant in VARIANTS:
        for seed in SEEDS:
            if cancel_check:
                cancel_check()
            if variant == 'raw' and seed in controls:
                if progress: progress(f'复用已核验原始标签基线 seed={seed}。')
                continue
            if progress: progress(f'运行 {VARIANTS[variant][0]}，seed={seed}；参数仅由验证选择。')
            result = (execute_bpr(frame, dataset, top_k, seed, cancel_check=cancel_check) if variant == 'raw'
                else execute_ablation(frame, dataset, top_k, seed, variant, cancel_check=cancel_check))
            records[variant][seed] = recommendation.persist_result(engine, result, cancel_check=cancel_check)
            done += 1
            if progress: progress(f'已保存 {done} 个新实验；当前组 {variant} / seed={seed}。')
    if cancel_check: cancel_check()
    manifest = assemble_study(engine, plan, records, reused_ids)
    if cancel_check: cancel_check()
    return save_study(engine, manifest)


def bundle_stream(engine, study_id):
    """A spooled stream bounds memory for the multi-model reproducibility ZIP."""
    manifest = load_study(engine, study_id)
    stream = tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024)
    try:
        with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            checksums = {}
            study_data = (directory(study_id) / 'study.json').read_bytes()
            archive.writestr('study.json', study_data)
            checksums['study.json'] = hashlib.sha256(study_data).hexdigest()
            for variant in manifest['variants']:
                for run in variant['runs']:
                    folder = experiment_artifacts.artifact_directory(run['experiment_id'])
                    package = experiment_artifacts.load_artifact(run['experiment_id'], run['artifact_sha256'])
                    for name in ['artifact.json', *[entry['name'] for entry in package.get('files', [])]]:
                        payload = (folder / name).read_bytes()
                        member = f"experiments/{run['experiment_id']}/{name}"
                        archive.writestr(member, payload)
                        checksums[member] = hashlib.sha256(payload).hexdigest()
            archive.writestr('checksums.json', json.dumps(checksums, sort_keys=True, indent=2))
        stream.seek(0)
        return stream
    except BaseException:
        stream.close()
        raise
