import csv
import hashlib
import io
import tarfile

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app import analytics, kuairand_ingestion as kuai
from app.main import create_app


def csv_bytes(columns, rows):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(columns)
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


@pytest.fixture
def release(tmp_path, monkeypatch):
    path = tmp_path / kuai.ARCHIVE
    cols = ["user_id", "video_id", "date", "hourmin", "time_ms", "play_time_ms", "duration_ms",
        "is_click", "is_rand", "tab", "is_like", "is_comment", "is_forward", "is_follow", "is_hate"]
    known = (3, 17, 20220411, 1900, 1649675512388, 4100, 4000, 1, 0, 1, 1, 0, 0, 1, 0)
    unknown = (3, 18, 20220411, 1900, 1649675512389, 3100, 0, 0, 1, 0, 0, 1, 1, 0, 0)
    names = list(kuai.LOGS)
    members = {names[0]: csv_bytes(cols, [known, known]), names[1]: csv_bytes(cols, []),
        names[2]: csv_bytes(cols, [unknown]), kuai.BASIC: csv_bytes(["video_id", "author_id"], [(17, 42), (18, 43)])}
    with tarfile.open(path, "w:gz") as archive:
        for name, content in members.items():
            member = tarfile.TarInfo(kuai.DATA_PREFIX + name)
            member.size = len(content)
            archive.addfile(member, io.BytesIO(content))
    (tmp_path / kuai.CAPTIONS).write_bytes(csv_bytes(["final_video_id", "caption", "show_cover_text"],
        [(17, "球赛，精彩集锦\n下一行", ""), (18, "", "封面文案")]))
    category_cols = [f"{level}_level_category_{field}" for level in ("first", "second", "third", "fourth")
                     for field in ("id", "name", "prob")]
    (tmp_path / kuai.CATEGORIES).write_bytes(csv_bytes(["final_video_id", *category_cols],
        [(17, "7.0", "运动", 0.9, "12.0", "篮球", 0.8, *(-124, "UNKNOWN", 0) * 2)]))
    monkeypatch.setattr(kuai, "RELEASE_MD5",
        {name: hashlib.md5((tmp_path / name).read_bytes(), usedforsecurity=False).hexdigest() for name in kuai.RELEASE_MD5})
    monkeypatch.setenv("PULSELENS_VERSION_ROOT", str(tmp_path / "versions"))
    return tmp_path


def test_kuairand_snapshot_and_api_preserve_rows_and_known_denominators(release):
    app = create_app(f"sqlite:///{release / 'test.db'}")
    params = {"dataset_id": kuai.DATASET_ID}
    with TestClient(app) as client:
        imported = kuai.import_kuairand(app.state.engine, release)
        assert imported["clean_rows"] == 3
        assert imported["metadata_join"] == {"items": 2, "category_items": 1, "caption_items": 2,
            "category_rows": 2, "caption_rows": 3}
        overview = client.get("/api/overview", params=params).json()
        assert overview["total_rows"] == 3
        completion = next(kpi for kpi in overview["kpis"] if kpi["key"] == "completion_rate")
        assert (completion["numerator"], completion["denominator"], completion["value"]) == (2, 2, 1.0)
        actions = {row["key"]: row for row in client.get("/api/actions", params=params).json()["actions"]}
        assert (actions["followed"]["positive"], actions["followed"]["known"]) == (2, 3)
        assert actions["collected"]["unknown"] == 3 and actions["collected"]["rate"] is None
        user = client.get("/api/users/3", params=params).json()
        unclassified, first, second = user["history"]
        assert unclassified["duration"] is None and unclassified["watch_ratio"] is None
        assert unclassified["title"] == "封面文案" and unclassified["exposure_policy"] == "random"
        assert unclassified["watch_time"] == 3.1 and unclassified["commented"] and unclassified["shared"]
        assert first["category_paths"][1]["category_name"] == "篮球"
        assert first["event_time"] == 1649675512.388 and first["title"] == "球赛，精彩集锦\n下一行"
        assert {first["source_row"], second["source_row"]} == {0, 1}
        assert client.get("/api/bias", params={**params, "category": "未分类"}).json()["scatter"] == []
        assert client.get("/api/users/3", params={**params, "category": "未分类"}).json()["completion_rate"] is None
        assert client.get("/api/recommendations", params={**params, "user_id": "3"}).status_code == 422
        assert client.post("/api/experiment-jobs", json=params).status_code == 422
        report = client.get("/api/reports/export", params={**params, "kind": "behaviors", "category": "未分类"})
        assert report.status_code == 200
        exported, = csv.DictReader(io.StringIO(report.content.decode("utf-8-sig")))
        assert exported["title"] == "封面文案" and exported["duration"] == ""
        assert exported["exposure_policy"] == "random" and exported["source_row"] == "0"
        assert "time_ms / 1000" in exported["meta_time"]
        versions = client.get(f"/api/datasets/{kuai.DATASET_ID}/versions").json()
        assert versions[0]["version"] == imported["version"] and versions[0]["current"]


def test_kuairand_budget_and_checksum_fail_before_replacing_a_version(release):
    app = create_app(f"sqlite:///{release / 'test.db'}")
    with TestClient(app) as client:
        kuai.import_kuairand(app.state.engine, release)
        with pytest.raises(ValueError, match="超过"):
            kuai.import_kuairand(app.state.engine, release, max_events=2)
        (release / kuai.CAPTIONS).write_bytes(b"modified")
        with pytest.raises(ValueError, match="MD5"):
            kuai.import_kuairand(app.state.engine, release)
        datasets = {row["id"]: row for row in client.get("/api/datasets").json()}
        assert datasets[kuai.DATASET_ID]["rows"] == 3
        assert datasets["shortvideo"]["rows"] == datasets["vk_lsvd"]["rows"] == 0


def test_kuairand_exposure_scope_is_shared_by_analytics_profiles_and_exports(release):
    app = create_app(f"sqlite:///{release / 'test.db'}")
    params = {"dataset_id": kuai.DATASET_ID}
    with TestClient(app) as client:
        kuai.import_kuairand(app.state.engine, release)
        overview = client.get("/api/overview", params=params).json()
        standard, random = overview["exposure_comparison"]
        assert (standard["exposure_policy"], standard["views"], standard["completion_denominator"]) == ("standard", 2, 2)
        assert (random["exposure_policy"], random["views"], random["completion_denominator"]) == ("random", 1, 0)
        assert random["completion_rate"] is None and random["like_denominator"] == 1
        assert standard["start"] == standard["end"] == "2022-04-11"
        assert overview["exposure_shared_window"] == {"start": "2022-04-11", "end": "2022-04-11", "shared_days": 1}
        assert [row["views"] for row in overview["exposure_daily"]] == [2, 1]

        scope = {**params, "exposure_policy": "random", "start": "2022-04-11", "category": "未分类"}
        overview = client.get("/api/overview", params=scope).json()
        assert overview["total_rows"] == 1 and overview["filters"]["exposure_policy"] == "random"
        assert "exposure_comparison" not in overview
        assert "exposure_daily" not in overview and "exposure_shared_window" not in overview
        behavior = client.get("/api/behaviors", params=scope).json()
        assert behavior["total"] == 1 and behavior["items"][0]["exposure_policy"] == "random"
        actions = {row["key"]: row for row in client.get("/api/actions", params=scope).json()["actions"]}
        assert (actions["liked"]["positive"], actions["shared"]["positive"]) == (0, 1)
        users = client.get("/api/users", params=scope).json()
        assert users["total"] == 1 and users["items"][0]["views"] == 1
        detail = client.get("/api/users/3", params=scope).json()
        assert detail["views"] == 1 and detail["history"][0]["exposure_policy"] == "random"
        assert client.get("/api/bias", params=scope).json()["scatter"] == []
        assert client.get("/api/behaviors", params={**scope, "exposure_policy": "standard"}).json()["total"] == 0
        assert client.get("/api/behaviors", params={**scope, "start": "2022-04-12"}).json()["total"] == 0

        report = client.get("/api/reports/export", params={**scope, "kind": "behaviors"})
        assert report.status_code == 200
        exported, = csv.DictReader(io.StringIO(report.content.decode("utf-8-sig")))
        assert exported["exposure_policy"] == exported["meta_exposure_policy"] == "random"
        report = client.get("/api/reports/export", params={**params, "kind": "overview", "format": "xlsx"})
        assert report.status_code == 200
        workbook = load_workbook(io.BytesIO(report.content), read_only=True)
        try:
            assert dict(list(workbook["口径与来源"].values)[1:])["exposure_policy"] == "all"
            header, *body = list(workbook["曝光方式"].values)
            assert [row[header.index("views")] for row in body] == [2, 1]
            header, *body = list(workbook["逐日曝光"].values)
            assert [row[header.index("period")] for row in body] == ["2022-04-11", "2022-04-11"]
            assert [row[header.index("completion_denominator")] for row in body] == [2, 0]
            assert [row[header.index("completion_rate")] for row in body] == [1, None]
        finally:
            workbook.close()
        for invalid in ({**params, "exposure_policy": "unknown"},
                        {"dataset_id": "vk_lsvd", "exposure_policy": "random"},
                        {"dataset_id": "shortvideo", "exposure_policy": "standard"}):
            assert client.get("/api/overview", params=invalid).status_code == 422


def test_daily_exposure_preserves_sparse_dates_and_computes_real_shared_window():
    frame = pd.DataFrame([
        ("2022-04-09", "standard", 4, 1.0, True, True),
        ("2022-04-10", "standard", 2, 0.5, False, True),
        ("2022-04-10", "random", 1, None, False, False),
        ("2022-04-12", "random", 0, 0.0, False, True),
    ], columns=["period", "exposure_policy", "watch_time", "watch_ratio", "liked", "label_known"])
    frame["user_id"] = "3"
    frame["known_fields"] = frame.label_known.map(lambda known: {"liked": known})
    rows, window = analytics.daily_exposure_comparison(frame, 0.9)
    assert window == {"start": "2022-04-10", "end": "2022-04-10", "shared_days": 1}
    assert [row["period"] for row in rows[::2]] == ["2022-04-09", "2022-04-10", "2022-04-11", "2022-04-12"]
    assert [row["views"] for row in rows] == [1, 0, 1, 1, 0, 0, 0, 1]
    assert [row["completion_rate"] for row in rows] == [1, None, 0, None, None, None, None, 0]
    assert rows[3]["like_rate"] is None and rows[3]["like_denominator"] == 0
    assert rows[7]["avg_watch_time"] == 0
    frame.loc[1, "period"] = "2022-04-11"
    _, disjoint = analytics.daily_exposure_comparison(frame, 0.9)
    assert disjoint is None  # The date bounds overlap, but the observed dates do not.
    assert analytics.daily_exposure_comparison(frame.iloc[:0], 0.9) == ([], None)
