"""Official-week semantics must survive API, filtering and spreadsheet export."""
import io
import json

import pandas as pd
from sqlalchemy import select

from app import event_schema, pipeline, report_writer, storage


def activate_vk(client):
    rows = []
    # Out-of-order rows make the history test detect a regression to row-ID ordering.
    for week, split, duration in [(25, "validation", 30.), (26, "test", 61.), (0, "train", 10.)]:
        row = {"dataset_id": "vk_lsvd", "user_id": "7", "video_id": "9",
            "category": "", "watch_time": 15., "duration": duration, "watch_ratio": 15. / duration,
            "author_id": "8",
            "period": f"week_{week:02d}", "event_time": None, "title": "", "tags": "",
            "liked": False, "shared": True, "commented": False,
            "source_row_ids": [{"dataset": "vk_lsvd", "week": week, "split": split,
                "file": f"{split}/week_{week:02d}.parquet", "row": 4,
                "context": {"open_comments": True, "click_on_author": False}}],
            "known_fields": {key: key in {"liked", "shared", "collected", "disliked"} for key in event_schema.ACTIONS}}
        rows.append(row)
    return pipeline.publish_frame(client.app.state.engine, event_schema.defaults(pd.DataFrame(rows)),
        "vk_lsvd", "official VK test fixture", {"sampling": "fixed training users"},
        {"precise_time": False, "category": False, "watch_time": True, "like": True})


def test_official_week_is_not_an_epoch_or_a_duplicate_exposure_key(client):
    activate_vk(client)
    value = client.get("/api/overview?dataset_id=vk_lsvd&week=25").json()
    assert value["total_rows"] == 1
    assert value["categories"] == []
    assert [row["period"] for row in value["trend"]] == ["week_25"]
    assert not any("曝光最多" in row["title"] for row in value["insights"])
    records = client.get("/api/behaviors?dataset_id=vk_lsvd").json()["items"]
    assert len(records) == 3  # identical user/video across all three weeks is retained
    assert all(row["event_time"] is None for row in records)
    chosen = next(row for row in records if row["official_week"] == 25)
    assert chosen["official_split"] == "validation" and chosen["source_row"] == 4
    assert chosen["opened_comments"] is True and chosen["commented"] is False
    actions = {row["key"]: row for row in client.get("/api/actions?dataset_id=vk_lsvd").json()["actions"]}
    assert actions["commented"]["known"] == 0 and actions["commented"]["rate"] is None
    assert actions["opened_comments"]["positive"] == 3 and actions["clicked_author"]["rate"] == 0


def test_vk_filters_and_research_refuse_incompatible_protocol(client):
    activate_vk(client)
    for query in ["dataset_id=vk_lsvd&start=2022-09-16", "dataset_id=vk_lsvd&category=科技",
                  "dataset_id=vk_lsvd&week=27", "dataset_id=shortvideo&week=0"]:
        assert client.get("/api/overview?" + query).status_code == 422
    assert client.post("/api/experiments", json={"dataset_id": "vk_lsvd"}).status_code == 422
    assert client.get("/api/recommendations?dataset_id=vk_lsvd&user_id=7").status_code == 422
    detail = client.get("/api/users/7?dataset_id=vk_lsvd").json()
    assert detail["categories"] == [] and detail["top_category"] is None


def test_vk_profile_groups_filtered_durations_and_retains_source_metadata(client):
    activate_vk(client)
    url = "/api/users/7?dataset_id=vk_lsvd"
    all_weeks = client.get(url).json()
    assert all_weeks["views"] == 3
    assert [band["value"] for band in all_weeks["duration_bands"]] == [1, 1, 0, 1]
    assert [record["official_week"] for record in all_weeks["history"]] == [26, 25, 0]
    assert all(record["author_id"] == "8" and not record["title"] for record in all_weeks["history"])
    one_week = client.get(url + "&week=0").json()
    assert one_week["views"] == 1
    assert [band["value"] for band in one_week["duration_bands"]] == [1, 0, 0, 0]
    assert one_week["history"][0]["source_row"] == 4
    shortvideo = client.get("/api/users/a?dataset_id=shortvideo").json()
    assert shortvideo["categories"] and "duration_bands" not in shortvideo


def test_vk_csv_restores_raw_locator_and_week_scope_without_touching_shortvideo(client):
    with client.app.state.engine.connect() as conn:
        before = [tuple(row) for row in conn.execute(select(storage.behaviors).where(storage.behaviors.c.dataset_id == "shortvideo"))]
    activate_vk(client)
    response = client.get("/api/reports/export?dataset_id=vk_lsvd&week=26&kind=behaviors&format=csv")
    assert response.status_code == 200
    frame = pd.read_csv(io.BytesIO(response.content), keep_default_na=False)
    assert len(frame) == 1 and frame.meta_week.tolist() == [26]
    assert frame.event_time.tolist() == [""] and "official week" in frame.meta_time.iloc[0]
    assert json.loads(frame.source_context.iloc[0])["open_comments"] is True
    assert json.loads(frame.source_row_ids.iloc[0])[0]["split"] == "test"
    with client.app.state.engine.connect() as conn:
        after = [tuple(row) for row in conn.execute(select(storage.behaviors).where(storage.behaviors.c.dataset_id == "shortvideo"))]
    assert before == after


def test_legacy_vk_export_keeps_locators_after_a_batch_without_one(client, monkeypatch):
    activate_vk(client)
    monkeypatch.setattr(report_writer, "BATCH_SIZE", 1)
    table = storage.behaviors
    with client.app.state.engine.begin() as conn:
        conn.execute(table.update().where(table.c.dataset_id == "vk_lsvd", table.c.period == "week_26")
                     .values(source_row_ids=[]))
    response = client.get("/api/reports/export?kind=behaviors&format=csv&dataset_id=vk_lsvd")
    frame = pd.read_csv(io.BytesIO(response.content), keep_default_na=False)
    assert frame.period.tolist() == ["week_26", "week_25", "week_00"]
    assert json.loads(frame.source_context.iloc[0]) is None
    assert json.loads(frame.source_context.iloc[1])["open_comments"] is True
    assert frame.official_split.tolist() == ["", "validation", "train"]
