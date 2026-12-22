import base64
import json
import os
import stat
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import ablation_study, artifact_paths, diversity_study, experiment_artifacts, pipeline, robustness_study


def test_staging_directories_are_unique_and_publish_without_changing_bytes(tmp_path):
    first = artifact_paths.staging_directory(tmp_path, '.experiment-')
    second = artifact_paths.staging_directory(tmp_path, '.experiment-')
    assert first != second and first.parent == second.parent == tmp_path
    payload = b'fixed evidence\x00\xff'
    (first / 'artifact.json').write_bytes(payload)
    target = tmp_path / 'published'
    first.rename(target)
    assert (target / 'artifact.json').read_bytes() == payload
    assert second.is_dir() and not first.exists()


def test_staging_requires_existing_artifact_parent(tmp_path):
    with pytest.raises(FileNotFoundError):
        artifact_paths.staging_directory(tmp_path / 'missing', '.snapshot-')


@pytest.mark.parametrize('prefix', ['', '..', '../outside-', '..\\outside-', '/outside-', 'C:\\outside-', '.snapshot-\x00', 'snapshot-', None])
def test_staging_rejects_non_leaf_prefix_without_writing(tmp_path, prefix):
    with pytest.raises(ValueError, match='prefix'):
        artifact_paths.staging_directory(tmp_path, prefix)
    assert not list(tmp_path.iterdir())


def test_future_environment_captures_publication_helper():
    source = experiment_artifacts.environment()['source_files']['backend/app/artifact_paths.py']
    assert source['text'].encode('utf8') == Path(artifact_paths.__file__).read_bytes()
    assert source['sha256'] == experiment_artifacts.digest(source['text'].encode('utf8'))


def test_all_four_publishers_use_staging_without_model_computation(client, sample, monkeypatch):
    create = artifact_paths.staging_directory
    prefixes = []

    def record(parent, prefix):
        prefixes.append(prefix)
        return create(parent, prefix)

    monkeypatch.setattr(artifact_paths, 'staging_directory', record)
    engine = client.app.state.engine
    artifact = experiment_artifacts.save_artifact({'id': 'a' * 32}, {'test': 'publication only'})
    assert experiment_artifacts.load_artifact('a' * 32, artifact['sha256'])['evaluation'] == {'test': 'publication only'}
    for publisher, identity in ((diversity_study, 'b' * 32), (robustness_study, 'c' * 32)):
        manifest = {'id': identity, 'schema': publisher.SCHEMA, 'status': 'completed',
            'created_at': '2026-11-15T00:00:00+00:00', 'dataset_id': 'shortvideo',
            'dataset_version': 'publication-test', 'snapshot_sha256': '0' * 64,
            'protocol_fingerprint': '1' * 64, 'recipe_fingerprint': '2' * 64,
            'top_k': 10, 'seeds': [42, 7, 2026], 'counts': {}, 'source_quality': {}, 'source_study': {}}
        publisher.save(engine, manifest, {'evidence.json': b'{"publication_test":true}'})
        assert (ablation_study.directory(identity) / 'evidence.json').read_bytes() == b'{"publication_test":true}'
    snapshot = pipeline.save_snapshot(engine, sample, 'shortvideo', 'test', {}, {}, version='publication-test')
    assert pipeline.sha256_file(pipeline.snapshot_directory('shortvideo', 'publication-test') / 'data.csv') == snapshot['snapshot_sha256']
    assert prefixes == ['.experiment-', '.diversity-', '.robustness-', '.snapshot-']


@pytest.mark.skipif(os.name != 'nt', reason='Windows directory ACL inheritance')
def test_windows_collision_never_overwrites_existing_directory(tmp_path, monkeypatch):
    occupied = tmp_path / '.study-occupied'
    occupied.mkdir()
    (occupied / 'keep').write_text('unchanged', encoding='utf8')
    ids = iter(['occupied', 'unique'])
    monkeypatch.setattr(artifact_paths.uuid, 'uuid4', lambda: SimpleNamespace(hex=next(ids)))
    result = artifact_paths.staging_directory(tmp_path, '.study-')
    assert result == tmp_path / '.study-unique'
    assert (occupied / 'keep').read_text(encoding='utf8') == 'unchanged'


def windows_acl(path, monkeypatch):
    monkeypatch.setenv('PULSELENS_ACL_TEST_PATH', str(path))
    script = r"""
    $ErrorActionPreference = 'Stop'
    Import-Module (Join-Path $PSHOME 'Modules\Microsoft.PowerShell.Security\Microsoft.PowerShell.Security.psd1')
    $acl = Get-Acl -LiteralPath $env:PULSELENS_ACL_TEST_PATH
    @{ protected = $acl.AreAccessRulesProtected; rules = @($acl.Access | ForEach-Object {
        @{ identity = $_.IdentityReference.Value; inherited = $_.IsInherited }
    }) } | ConvertTo-Json -Compress -Depth 4
    """
    encoded = base64.b64encode(script.encode('utf-16le')).decode('ascii')
    result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', encoded],
        capture_output=True, check=True,
        timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
    return json.loads(result.stdout)


@pytest.mark.skipif(os.name != 'nt', reason='Windows directory ACL inheritance')
@pytest.mark.parametrize('prefix', ['.experiment-', '.diversity-', '.robustness-', '.snapshot-'])
def test_windows_published_acl_inherits_controlled_parent(tmp_path, prefix, monkeypatch):
    # Real filesystem behavior catches Python 3.13+ mkdtemp(mode=0700), which
    # creates a protected owner-only DACL even when the parent is readable.
    parent_acl = windows_acl(tmp_path, monkeypatch)
    temporary = artifact_paths.staging_directory(tmp_path, prefix)
    (temporary / 'evidence').write_bytes(b'readable after publication')
    target = tmp_path / 'published'
    temporary.rename(target)
    directory_acl = windows_acl(target, monkeypatch)
    file_acl = windows_acl(target / 'evidence', monkeypatch)
    parent_identities = {rule['identity'] for rule in parent_acl['rules']}
    for acl in (directory_acl, file_acl):
        assert acl['protected'] is False
        assert acl['rules'] and all(rule['inherited'] for rule in acl['rules'])
        assert {rule['identity'] for rule in acl['rules']} <= parent_identities
    assert (target / 'evidence').read_bytes() == b'readable after publication'


@pytest.mark.skipif(os.name == 'nt', reason='POSIX permission bits')
def test_posix_staging_and_published_directory_remain_private(tmp_path):
    temporary = artifact_paths.staging_directory(tmp_path, '.snapshot-')
    assert stat.S_IMODE(temporary.stat().st_mode) == 0o700
    target = tmp_path / 'published'
    temporary.rename(target)
    assert stat.S_IMODE(target.stat().st_mode) == 0o700


@pytest.mark.skipif(os.name != "nt", reason="Windows directory inheritance")
def test_workspace_backup_and_restore_inherit_destination_rules(tmp_path, monkeypatch):
    from scripts import workspace_backup

    parent = tmp_path / "destination"
    parent.mkdir()
    archive, restored = parent / "archive", parent / "restored"
    with workspace_backup.new_directory(tmp_path / "source", archive) as staging:
        (staging / "data").mkdir()
        (staging / "data" / "example").write_bytes(b"sample")
    with workspace_backup.new_directory(archive, restored) as staging:
        workspace_backup.copy_files(archive / "data", staging, ["example"])
    for path in (archive, restored, restored / "example"):
        acl = windows_acl(path, monkeypatch)
        assert not acl["protected"]
        assert acl["rules"] and all(rule["inherited"] for rule in acl["rules"])
    assert (restored / "example").read_bytes() == b"sample"
