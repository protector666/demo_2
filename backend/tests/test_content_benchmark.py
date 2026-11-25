import copy
import json
import math
import io
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app import content_benchmark as benchmark, content_model as model, content_protocol as protocol, evaluation, pipeline


@pytest.fixture
def content_data(tmp_path, monkeypatch):
    monkeypatch.setenv("PULSELENS_CONTENT_ROOT", str(tmp_path / "content"))
    rows = []
    train = [("a", "1", 5), ("a", "2", 6), ("b", "2", 5), ("b", "3", 5), ("c", "4", 5), ("d", "1", 0)]
    train += [("a", "1", 5)] * 15
    holdout = [("a", "3", 5), ("c", "2", 5), ("n", "1", 5), ("d", "2", 5),
        ("a", "3", 5), ("c", "2", 5), ("n", "1", 5), ("d", "4", 5), ("b", "5", 5)]
    for i, (user, item, watch) in enumerate(train + holdout, 1):
        rows.append({"dataset_id": "shortvideo", "user_id": user, "video_id": item, "event_time": float(i),
            "period": "1970-01-01", "title": {"1": "猫咪开心", "2": "猫咪快乐", "3": "狗狗快乐", "4": "猫咪视频", "5": "仅未来文本"}[item],
            "tags": "宠物", "category": "生活", "watch_time": float(watch), "duration": 10., "watch_ratio": watch / 10,
            "liked": user == "d", "commented": False, "shared": False,
            "known_fields": {"liked": user != "d"}, "source_row_ids": [str(i)]})
    frame = pd.DataFrame(rows)
    path = tmp_path / "snapshot.csv"
    pipeline.csv_frame(frame).to_csv(path, index=False, float_format="%.17g")
    frame = pipeline.deserialize(pd.read_csv(path, dtype=str, keep_default_na=False))
    dataset = {"id": "shortvideo", "version": "fixture", "snapshot_sha256": benchmark.digest(path), "quality": {"source_quality": {"status": "fixture"}}}
    return frame, dataset, path


def test_training_only_content_and_binary_positive_profile(content_data):
    frame, dataset, _ = content_data
    warm = evaluation.prepare_protocol(frame, dataset)
    fitted = model.ContentModel(warm)
    changed = copy.deepcopy(warm)
    changed.test["title"] = "超级未来泄漏特征"
    changed.valid["tags"] = "validation_secret"
    repeated = model.ContentModel(changed)
    assert fitted.vocabulary == repeated.vocabulary
    assert (fitted.matrix != repeated.matrix).nnz == 0
    assert all("未来" not in term for term in fitted.vocabulary)
    assert fitted.popularity[list(fitted.catalog).index("1")] == 1  # Fifteen repeated events do not add users.
    assert fitted.positives["d"] == set()  # Unknown true like and watch=0 are not positive.
    expected = np.asarray(fitted.matrix[[0, 1]].mean(axis=0)).ravel()
    expected /= np.linalg.norm(expected)
    np.testing.assert_allclose(fitted.profiles.getrow(fitted.user_index["a"]).toarray().ravel(), expected, atol=1e-15)
    for user in ("d", "n"):
        assert fitted.rank(user, 3) == model.Popularity(fitted).rank(user, 3)
    assert not (set(fitted.rank("a", 10)) & warm.seen["a"])
    assert len(fitted.rank("a", 10)) == 2
    with pytest.raises(ValueError):
        fitted.rank("a", 0)


def test_smooth_idf_log_tf_l2_and_empty_documents():
    matrix, terms, df, idf = model.features(["aaaa", "aabb", ""])
    assert "aa" in terms and "bb" not in terms
    assert idf[terms.index("aa")] == pytest.approx(math.log(4 / 3) + 1)
    np.testing.assert_allclose(np.sqrt(np.asarray(matrix.multiply(matrix).sum(axis=1))).ravel(), [1, 1, 0])
    empty, vocabulary, _, _ = model.features(["", "x"])
    assert empty.shape == (2, 0) and vocabulary == []


def test_metadata_earliest_nonempty_nan_and_budget(content_data, monkeypatch):
    frame, dataset, _ = content_data
    warm = evaluation.prepare_protocol(frame, dataset)
    warm.train.loc[warm.train.index[0], ["title", "tags"]] = np.nan
    metadata = model.metadata(warm.train, warm.catalog)
    first = next(row for row in metadata if row["video_id"] == "1")
    assert first["event_time"] > 1 and "nan" not in first["document"]
    assert model.text("Ａ\t B") == "a b"
    monkeypatch.setitem(model.RULES["budgets"], "characters", 1)
    with pytest.raises(ValueError, match="预算"):
        model.features(["too many characters"])


def test_low_history_has_new_fingerprint_complete_targets_and_frozen_seen(content_data):
    frame, dataset, _ = content_data
    warm = evaluation.prepare_protocol(frame, dataset)
    low = protocol.expanded(warm)
    assert warm.users["test"] == ["a"]
    assert low.users["test"] == ["a", "c", "d", "n"]
    assert low.targets["test"]["a"] == warm.targets["test"]["a"]
    assert low.targets["test"]["n"] == ("1",)  # Validation feedback never becomes seen history.
    counts = low.protocol["counts"]["test"]
    assert counts["positive_events"] == sum(counts[name] for name in ("cold_item_events", "seen_target_events", "duplicate_target_events", "target_events"))
    assert counts["cold_item_events"] == 1 and low.fingerprint != warm.fingerprint
    fitted = model.ContentModel(warm)
    assert {user: protocol.group_for(user, fitted.seen, fitted.positives) for user in low.users["test"]} == {"a": "warm", "c": "one_positive", "d": "no_positive", "n": "new_user"}


def test_one_frozen_publication_keeps_evidence_and_rejects_rerun(content_data):
    frame, dataset, path = content_data
    manifest = benchmark.execute(frame, dataset, path)
    folder, stored = benchmark.load(manifest["version"])
    assert stored == manifest and stored["model"]["fits"] == 1
    assert manifest["results"]["warm"]["users"] == 1 and manifest["results"]["low_history"]["users"] == 4
    assert all(group["users"] == 1 for group in manifest["groups"])
    assert (folder / "freeze.json").is_file() and (folder / "items.npz").is_file()
    assert len(benchmark.bundle(manifest["version"])) > 100
    with pytest.raises(ValueError, match="重复拟合"):
        benchmark.execute(frame, dataset, path)
    raw = bytearray((folder / "numbers.npz").read_bytes()); raw[5] ^= 1
    (folder / "numbers.npz").write_bytes(raw)
    with pytest.raises(ValueError, match="SHA256"):
        benchmark.load(manifest["version"])


def test_mid_compute_change_never_publishes(content_data):
    frame, dataset, path = content_data
    def change(value):
        if value["phase"] == "fit":
            path.write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError, match="计算期间"):
        benchmark.execute(frame, dataset, path, progress=change)
    assert not list(benchmark.root().glob("ct1-*"))
    assert list(benchmark.root().glob(".content-*/FAILED.json"))


def test_readonly_api_report_bundle_and_source_version(content_data, client):
    from sqlalchemy import select
    from app import storage
    frame, dataset, path = content_data
    assert not client.get('/api/research/content').json()['available']
    manifest = benchmark.execute(frame, dataset, path)
    with client.app.state.engine.connect() as connection:
        before = list(connection.execute(select(storage.reports)).mappings())
    status = client.get('/api/research/content').json()
    assert status['available'] and not status['matches_active']
    assert status['summary']['version'] == manifest['version']
    report = client.get(f'/api/research/content/{manifest["version"]}/report')
    assert report.status_code == 200 and 'text/html' in report.headers['content-type']
    bundle = client.get(f'/api/research/content/{manifest["version"]}/bundle')
    assert 'attachment' in bundle.headers['content-disposition']
    with zipfile.ZipFile(io.BytesIO(bundle.content)) as archive:
        assert json.loads(archive.read('manifest.json')) == manifest
        for item in manifest['files']:
            import hashlib
            assert hashlib.sha256(archive.read(item['name'])).hexdigest() == item['sha256']
    assert client.get('/api/research/content?dataset_id=vk_lsvd').status_code == 422
    assert client.get('/api/research/content/not-a-version/report').status_code == 422
    with client.app.state.engine.connect() as connection:
        assert list(connection.execute(select(storage.reports)).mappings()) == before
