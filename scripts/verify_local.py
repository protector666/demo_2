"""Independent source-to-API smoke checks. Requires an imported 100k-row sample.

Does not overwrite source data or import into the service. Writes a local QA file.
"""
import argparse
import csv
import io
import json
import math
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def fetch(base, route):
    with urllib.request.urlopen(base + route, timeout=30) as response:
        return response.read(), response.headers


def check(base):
    source = ROOT.parent / "数据集" / "Gemini_job" / "interaction_filtered.csv"
    events = {}
    with source.open(encoding="utf-8-sig", newline="") as handle:
        for index, row in enumerate(csv.DictReader(handle)):
            if index >= 100000:
                break
            key = (row["user_id"], row["pid"], row["exposed_time"])
            if key not in events:
                events[key] = row
            elif row["cvm_like"] in {"1", "True", "true"}:
                events[key]["cvm_like"] = "1"
    n = len(events)
    baseline = {
        "views": n,
        "users": len({key[0] for key in events}),
        "effective_rate": sum(float(r["watch_time"]) > 3 for r in events.values()) / n,
        "completion_rate": sum(float(r["watch_time"]) / float(r["duration"]) >= 0.9 for r in events.values()) / n,
        "like_rate": sum(r["cvm_like"] in {"1", "True", "true"} for r in events.values()) / n,
        "avg_watch_time": sum(float(r["watch_time"]) for r in events.values()) / n,
    }
    started = time.perf_counter()
    overview = json.loads(fetch(base, "/api/overview?dataset_id=shortvideo")[0])
    api_seconds = time.perf_counter() - started
    values = {k["key"]: k["value"] for k in overview["kpis"]}
    for key, expected in baseline.items():
        assert math.isclose(values[key], expected, rel_tol=1e-10), (key, expected, values[key])
    datasets = json.loads(fetch(base, "/api/datasets")[0])
    short = next(d for d in datasets if d["id"] == "shortvideo")
    assert short["quality"]["raw_rows"] == 100000, "This check expects the default 100k raw sample"
    assert short["quality"]["duplicates"] == 100000 - n
    small = json.loads(fetch(base, "/api/behaviors?dataset_id=shortvideo&page_size=3&page=2")[0])
    assert len(small["items"]) == 3 and small["total"] == n and small["page"] == 2
    high = json.loads(fetch(base, "/api/overview?dataset_id=shortvideo&completion_threshold=1")[0])
    high_rate = next(k["value"] for k in high["kpis"] if k["key"] == "completion_rate")
    assert high_rate <= baseline["completion_rate"]
    definitions = json.loads(fetch(base, "/api/metrics?dataset_id=shortvideo")[0])
    assert next(m for m in definitions if m["key"] == "click_rate")["supported"] is False
    for route in ["/api/overview?dataset_id=vk_lsvd", "/api/overview?completion_threshold=2"]:
        try:
            fetch(base, route)
            raise AssertionError(f"Expected explicit error: {route}")
        except urllib.error.HTTPError as error:
            assert error.code in {404, 409, 422}, (route, error.code)
    csv_data, headers = fetch(base, "/api/reports/export?dataset_id=shortvideo&kind=behaviors&format=csv&start=2022-09-16&end=2022-09-16")
    assert "attachment" in headers.get("Content-Disposition", "")
    assert len(csv_data) > 100
    excel, _ = fetch(base, "/api/reports/export?dataset_id=shortvideo&kind=overview&format=xlsx")
    assert excel.startswith(b"PK"), "XLSX must be an actual ZIP workbook"
    from openpyxl import load_workbook
    workbook = load_workbook(io.BytesIO(excel), read_only=True)
    sheets = workbook.sheetnames
    assert len(sheets) >= 2, "Report should include metadata/definitions"
    result = {"status": "passed", "raw_rows": 100000, "independent_baseline": baseline,
              "api_overview_seconds": round(api_seconds, 4), "xlsx_sheets": sheets,
              "checks": ["independent csv aggregation matches API", "pagination", "threshold monotonicity",
                         "CTR unavailable", "VK unavailable error", "invalid threshold rejected", "CSV attachment", "XLSX metadata"]}
    output = ROOT / "docs" / "qa-results.json"
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    check(parser.parse_args().base.rstrip("/"))
