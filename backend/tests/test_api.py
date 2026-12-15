import io

import pandas as pd
from openpyxl import load_workbook

from app import analytics, storage
from app.ingestion import import_frame
from app.main import safe_cell


def kpis(response):
    return {item["key"]: item for item in response.json()["kpis"]}


def test_health_identifies_owned_server_instance(client):
    response = client.get("/api/health").json()
    assert response["service"] == "pulselens"
    assert response["process_id"] > 0
    assert len(response["instance_id"]) == 32
    assert client.get("/api/health").json()["instance_id"] == response["instance_id"]


def test_exact_effective_and_completion_boundaries(client):
    response = client.get("/api/overview")
    assert response.status_code == 200
    values = kpis(response)
    assert values["views"]["value"] == 30
    # Watch==3 is not effective, while ratio==.9 is complete.
    assert values["effective_rate"]["numerator"] == 20
    assert values["effective_rate"]["value"] == 20 / 30
    assert values["completion_rate"]["numerator"] == 20
    assert values["effective_rate"]["denominator"] == 30
    assert client.get("/api/overview?completion_threshold=1").json()["kpis"][3]["numerator"] == 10


def test_filters_and_pagination_apply_to_same_event_population(client):
    response = client.get("/api/overview?category=生活&start=2022-09-16&end=2022-09-16")
    assert response.status_code == 200
    total = kpis(response)["views"]["value"]
    events = client.get("/api/behaviors?category=生活&start=2022-09-16&end=2022-09-16&page_size=2").json()
    assert events["total"] == total
    assert len(events["items"]) == min(2, total)
    assert all(row["category"] == "生活" for row in events["items"])
    assert client.get("/api/overview?start=2022-09-18&end=2022-09-17").status_code == 422
    assert client.get("/api/behaviors?page_size=1000").status_code == 422


def test_unavailable_source_and_empty_filtered_results_are_explicit(client):
    assert client.get("/api/overview?dataset_id=vk_lsvd").status_code == 409
    assert kpis(client.get("/api/overview?category=不存在"))["views"]["value"] == 0
    assert kpis(client.get("/api/overview?category=不存在"))["completion_rate"]["value"] is None
    assert client.get("/api/bias?category=不存在").json()["correlation"] is None


def test_bias_sample_is_independent_of_scan_order(client, sample):
    engine = client.app.state.engine
    frame = pd.concat([sample] * 25, ignore_index=True)
    frame["event_time"] = 1663300000 + frame.index
    frame["watch_time"] = (frame.index + 1) / 100
    import_frame(engine, frame, "shortvideo", "sample order")

    def scatter(direction):
        projected = storage.read_behaviors(engine, "shortvideo", projection="bias", order="id", direction=direction)
        return analytics.bias(projected)["scatter"]

    response = client.get("/api/bias").json()
    assert response["total_rows"] == 750
    assert len(response["scatter"]) == 700
    assert response["scatter"] == scatter("asc") == scatter("desc")


def test_missing_likes_yields_unavailable_not_zero(client, sample):
    import_frame(client.app.state.engine, sample.drop(columns="liked"), "shortvideo", "no likes")
    assert kpis(client.get("/api/overview"))["like_rate"]["value"] is None
    definitions = client.get("/api/metrics").json()
    assert next(x for x in definitions if x["key"] == "like_rate")["supported"] is False
    assert next(x for x in definitions if x["key"] == "click_rate")["supported"] is False


def test_real_experiment_is_reproducible_and_excludes_seen(client):
    body = {"dataset_id": "shortvideo", "algorithm": "itemknn", "top_k": 1, "seed": 42}
    first = client.post("/api/experiments", json=body)
    assert first.status_code == 200, first.text
    second = client.post("/api/experiments", json=body).json()
    assert first.json()["metrics"] == second["metrics"]
    assert first.json()["metrics"]["recall"] == 1
    # User a has only one relevant train item, so is not evaluable.
    assert first.json()["config"]["evaluated_users"] == 2
    result = client.get("/api/recommendations?user_id=a&top_k=3").json()
    assert [item["video_id"] for item in result["items"]] == ["3"]
    cold = client.get("/api/recommendations?user_id=unknown&top_k=1").json()["items"][0]
    assert cold["method"] == "popularity_fallback"
    assert cold["similarity_score"] == 0
    assert "回退" in cold["reason"]
    assert len(client.get("/api/experiments").json()) == 2
    assert client.post("/api/experiments", json={**body, "algorithm": "sasrec"}).status_code == 422


def test_report_preserves_provenance_and_blocks_formulas(client):
    response = client.get("/api/reports/export?kind=behaviors&format=csv&category=科技")
    assert response.status_code == 200
    report = pd.read_csv(io.BytesIO(response.content))
    assert "meta_dataset_version" in report
    assert report.title.str.startswith("'").any()
    assert set(report.category) == {"科技"}
    xlsx = client.get("/api/reports/export?kind=behaviors&format=xlsx")
    book = load_workbook(io.BytesIO(xlsx.content))
    assert "口径与来源" in book.sheetnames
    assert all(cell.data_type != "f" for row in book["数据"] for cell in row)
    assert len(client.get("/api/reports").json()) == 2


def test_overview_workbook_includes_filtered_category_and_trend_sheets(client):
    response = client.get("/api/reports/export?kind=overview&format=xlsx&category=科技")
    workbook = load_workbook(io.BytesIO(response.content))
    assert {"数据", "分类表现", "时间趋势", "口径与来源"}.issubset(workbook.sheetnames)
    categories = pd.read_excel(io.BytesIO(response.content), sheet_name="分类表现")
    assert set(categories.name) == {"科技"}
    trend = pd.read_excel(io.BytesIO(response.content), sheet_name="时间趋势")
    assert int(trend.views.sum()) == int(categories.views.sum())


def test_report_cell_sanitizes_xml_controls_before_formula_check():
    assert safe_cell("\x00  =1+1") == "'  =1+1"
    assert safe_cell("正常\x01标题\n换行") == "正常标题\n换行"


def test_upload_rejects_bad_files_and_never_mutates_existing_version(client):
    before = client.get("/api/datasets").json()[0]["version"]
    response = client.post("/api/import/upload", data={"dataset_id": "shortvideo"}, files={"file": ("bad.csv", b"user_id,pid\n1,2\n", "text/csv")})
    assert response.status_code == 422
    assert client.get("/api/datasets").json()[0]["version"] == before


def test_cross_origin_mutation_is_blocked_before_upload(client):
    response = client.post("/api/import/upload", headers={"Origin": "https://attacker.example"},
        files={"file": ("bad.csv", b"user_id,pid\n1,2\n", "text/csv")})
    assert response.status_code == 403
    for origin in ["http://testserver", "http://127.0.0.1:5173", "http://localhost:5173"]:
        response = client.post("/api/experiments", headers={"Origin": origin},
            json={"algorithm": "popularity", "top_k": 1})
        assert response.status_code == 200, response.text


def test_experiment_report_describes_its_own_scope(client):
    client.post("/api/experiments", json={"algorithm": "popularity", "top_k": 1})
    response = client.get("/api/reports/export?kind=experiments&start=2022-09-16&category=生活")
    report = pd.read_csv(io.BytesIO(response.content))
    assert report.iloc[0].meta_start == "不适用"
    assert report.iloc[0].meta_category == "不适用"
    assert "自己的" in report.iloc[0].meta_filter_scope
    assert report.iloc[0].dataset_version.startswith("v2-")


def test_unverified_timestamps_are_exported_as_unverified(client, sample):
    import_frame(client.app.state.engine, sample.drop(columns="event_time"), "shortvideo", "date-only source")
    response = client.get("/api/reports/export?kind=behaviors")
    report = pd.read_csv(io.BytesIO(response.content))
    assert not report.meta_precise_time.any()
    assert client.post("/api/experiments", json={"algorithm": "popularity"}).status_code == 422
    definition = next(row for row in client.get("/api/metrics").json() if row["key"] == "ndcg")
    assert definition["supported"] is False
