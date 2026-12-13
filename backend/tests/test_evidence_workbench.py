"""Regression cases for general uploads, literal searches and evidence downloads."""
import csv
import io

import openpyxl
import pytest


def upload(client, text, source="shortvideo"):
    return client.post("/api/import/upload", data={"dataset_id": source},
                       files={"file": ("sample.csv", text.encode(), "text/csv")})


def test_string_ids_and_alias_conflict(client):
    result = upload(client, "uid,pid,watch_time,duration,exposed_time\n001,007,3,12,1663300000\n1,007,3,12,1663300000")
    assert result.status_code == 200
    assert {r["user_id"] for r in client.get("/api/behaviors").json()["items"]} == {"001", "1"}
    bad = upload(client, "uid,user_id,pid,watch_time,duration,exposed_time\n001,1,007,3,12,1663300000")
    assert bad.status_code == 422 and "第 2 行" in bad.text
    assert client.get("/api/behaviors").json()["total"] == 2


def test_vk_upload_week_and_category(client):
    records = "uid,item_id,timespent,duration,week,category_id\n01,3,5,10,1,1\n02,4,5,10,week_1,1\n03,5,5,10,week_01,1"
    assert upload(client, records, "vk_lsvd").status_code == 200
    data = client.get("/api/behaviors?dataset_id=vk_lsvd&week=1").json()
    assert data["total"] == 3
    source = next(d for d in client.get("/api/datasets").json() if d["id"] == "vk_lsvd")
    assert "未核验" in source["description"]
    assert all(r["period"] == "week_01" and r["event_time"] is None
               and r["category"] != "舞蹈" and "official_split" not in r for r in data["items"])
    assert upload(client, records + "\n04,6,5,10,27,1", "vk_lsvd").status_code == 422


def test_precision_and_mixed_times(client):
    data = "user_id,pid,watch_time,duration,p_date\n01,45,13,20,2022-09-21\n02,7,12,20,2022-09-15"
    assert upload(client, data).status_code == 200
    rows = client.get("/api/behaviors").json()["items"]
    assert [r["user_id"] for r in rows] == ["01", "02"]
    assert all(r["event_time"] is None for r in rows)
    from app import storage
    assert storage.read_behaviors(client.app.state.engine, "shortvideo").event_time.isna().all()
    assert client.get("/api/users/01").json()["history"][0]["event_time"] is None
    mixed = "user_id,pid,watch_time,duration,exposed_time\n01,45,13,20,1663300000\n02,7,12,20,2022-09-16T08:00:00Z"
    assert upload(client, mixed).status_code == 200
    assert client.get("/api/behaviors").json()["total"] == 2


@pytest.mark.parametrize("q", ["a", "A", "%", "_", "视频1", "不存在"])
def test_matching_downloads(client, q):
    rows = client.get("/api/behaviors", params={"q": q, "page_size": 100}).json()
    if q in ("A", "%", "_", "不存在"):
        assert rows["total"] == 0
    for fmt in ("csv", "xlsx"):
        data = client.get("/api/reports/export", params={"kind": "behaviors", "q": q, "format": fmt})
        if fmt == "csv":
            values = list(csv.reader(io.StringIO(data.content.decode("utf-8-sig"))))
        else:
            values = list(openpyxl.load_workbook(io.BytesIO(data.content))["数据"].values)
        index = values[0].index("id")
        assert "known_fields" in values[0]
        assert [int(r[index]) for r in values[1:]] == [r["id"] for r in rows["items"]]


def test_summary_is_opt_in_and_uses_active_filters(client):
    info = client.get("/api/datasets?include_categories=true").json()
    assert {"科技", "生活"} == set(next(d for d in info if d["id"] == "shortvideo")["categories"])
    assert all("categories" not in d for d in client.get("/api/datasets").json())
    filters = {"category": "科技", "include_actions": "true"}
    result = client.get("/api/overview", params=filters).json()
    assert result["actions"] == client.get("/api/actions", params=filters).json()["actions"]
    assert client.get("/api/research/index?dataset_id=shortvideo").json()["available"] is False


def test_recall_contributions_conserve_both_denominators():
    from app.research_index import recall_decomposition

    small = {"target_ids": ["a"], "ranking": ["a"]}
    large = {"target_ids": list("abcdefghijk"), "ranking": []}
    value = recall_decomposition([(small, {**small, "ranking": []}),
                                  (large, {**large, "ranking": ["a", "b"]})])
    assert value["before"] == 1 and value["after"] == 2
    assert value["macro"] < 0 < value["micro"]
    for metric in ("macro", "micro"):
        assert sum(g[metric] for g in value["groups"]) == pytest.approx(value[metric], abs=1e-12)
    with pytest.raises(ValueError):
        recall_decomposition([(small, large)])


def test_mysql_profile_binds_an_identifier_as_text():
    from types import SimpleNamespace
    from sqlalchemy.dialects.mysql import pymysql
    from app import behavior_query

    dialect = pymysql.dialect()
    stmt = behavior_query.statement(SimpleNamespace(dialect=dialect), "shortvideo",
                                    None, None, None, None, None, user_id="00甲")
    compiled = stmt.compile(dialect=dialect)
    bindings = [p for name, p in compiled.binds.items() if p.value == "00甲"]
    assert bindings
    for param in bindings:
        processor = param.type.dialect_impl(dialect).bind_processor(dialect)
        assert processor is None or processor(param.value) == "00甲"
