"""Immutable, hash-checked evidence for offline ranking experiments."""
import hashlib
import importlib.metadata
import io
import json
import os
import platform
import re
import shutil
import zipfile
from pathlib import Path

from . import artifact_paths, storage

PROJECT = Path(__file__).resolve().parents[2]
MAX_FILE_BYTES = 200 * 1024 * 1024


def artifact_root():
    return Path(os.getenv('PULSELENS_EXPERIMENT_ROOT', str(storage.DATA / 'experiments')))


def artifact_directory(experiment_id):
    if not re.fullmatch(r'[a-f0-9]{32}', experiment_id):
        raise ValueError('非法实验标识。')
    return artifact_root() / experiment_id


def digest(data):
    return hashlib.sha256(data).hexdigest()


def environment():
    packages = {}
    for name in ['numpy', 'pandas', 'scipy', 'scikit-learn', 'sqlalchemy', 'lightgbm']:
        try:
            packages[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            pass
    sources = {}
    for relative in ['backend/app/ranking_models.py', 'backend/app/evaluation.py', 'backend/app/recommendation.py',
                     'backend/app/experiment_artifacts.py', 'research/bpr.py', 'research/run_bpr.py',
                     'research/duration_calibration.py', 'research/run_ablation.py', 'backend/app/ablation_study.py',
                     'research/matched_labels.py', 'research/run_matched.py', 'backend/app/matched_study.py',
                     'research/diversity.py', 'research/run_diversity.py', 'backend/app/diversity_study.py',
                     'research/robustness.py', 'research/run_robustness.py', 'backend/app/robustness_study.py',
                     'backend/app/robustness_report.py', 'backend/app/artifact_paths.py']:
        path = PROJECT / relative
        if path.is_file():
            data = path.read_bytes()
            sources[relative] = {'sha256': digest(data), 'text': data.decode('utf8')}
    return {'python': platform.python_version(), 'platform': platform.system(),
            'packages': packages, 'source_files': sources}


def save_artifact(result, evaluation):
    """Write evidence before its DB record, never overwrite an existing id."""
    target = artifact_directory(result['id'])
    files = []
    model_files = result.get('_model_artifacts', {})
    for name, data in model_files.items():
        if not re.fullmatch(r'[a-zA-Z0-9_-]+\.npz', name) or not isinstance(data, bytes):
            raise ValueError('模型产物只能是有明确名称的NPZ字节。')
        if len(data) > MAX_FILE_BYTES:
            raise ValueError('单个模型产物超过200MiB。')
        files.append({'name': name, 'sha256': digest(data), 'bytes': len(data)})
    public = {key: value for key, value in result.items() if not key.startswith('_')}
    package = {'schema_version': 1, 'experiment': public, 'evaluation': evaluation,
               'environment': environment(), 'files': files,
               'limitations': ['离线结果不等于线上CTR或因果提升。', '来源核验状态见固定数据版本凭证。']}
    data = json.dumps(package, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(',', ':')).encode('utf8')
    if len(data) > MAX_FILE_BYTES:
        raise ValueError('实验凭证超过200MiB。')
    if target.exists():
        raise ValueError('实验凭证已存在，禁止覆盖。')
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = artifact_paths.staging_directory(target.parent, '.experiment-')
    try:
        (temporary / 'artifact.json').write_bytes(data)
        for name, payload in model_files.items():
            (temporary / name).write_bytes(payload)
        temporary.rename(target)
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
    return {'artifact_id': result['id'], 'sha256': digest(data), 'available': True, 'files': files,
            'download_url': f"/api/experiments/{result['id']}/artifact",
            'bundle_url': f"/api/experiments/{result['id']}/bundle"}


def load_artifact(experiment_id, expected_sha256):
    if not expected_sha256:
        raise ValueError('历史实验未保存可验证的凭证指纹。')
    folder = artifact_directory(experiment_id)
    path = folder / 'artifact.json'
    if not path.is_file():
        raise ValueError('实验凭证不存在。')
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError('实验凭证大小异常。')
    data = path.read_bytes()
    if digest(data) != expected_sha256:
        raise ValueError('实验凭证指纹不一致，拒绝读取。')
    package = json.loads(data)
    if package['experiment']['id'] != experiment_id:
        raise ValueError('实验凭证身份不一致。')
    for entry in package.get('files', []):
        name = entry['name']
        if not re.fullmatch(r'[a-zA-Z0-9_-]+\.npz', name):
            raise ValueError('模型凭证文件名非法。')
        model = folder / name
        if not model.is_file() or model.stat().st_size != entry['bytes'] or digest(model.read_bytes()) != entry['sha256']:
            raise ValueError('模型文件指纹不一致，拒绝读取。')
    return package


def bundle_bytes(experiment_id, expected_sha256):
    package = load_artifact(experiment_id, expected_sha256)
    folder = artifact_directory(experiment_id)
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('artifact.json', (folder / 'artifact.json').read_bytes())
        for entry in package.get('files', []):
            archive.writestr(entry['name'], (folder / entry['name']).read_bytes())
        archive.writestr('checksums.json', json.dumps({'artifact.json': expected_sha256,
            **{entry['name']: entry['sha256'] for entry in package.get('files', [])}}, indent=2))
    return output.getvalue()
