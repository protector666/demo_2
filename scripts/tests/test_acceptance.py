"""Negative acceptance checks: tampering must never become a release PASS."""
import hashlib
import copy
import importlib.util
import io
import json
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("acceptance", ROOT / "scripts/verify_acceptance.py")
acceptance = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(acceptance)


@contextmanager
def writable(path):
    connection = sqlite3.connect(path)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


class AcceptanceTests(unittest.TestCase):
    def setUp(self):
        runtime = ROOT / ".runtime/acceptance-tests"
        runtime.mkdir(parents=True, exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(dir=runtime)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def test_gemini_flags_cannot_mask_missing_files_or_other_version(self):
        inputs = {key: {"sha256": key} for key in ("interactions", "categories", "dictionary", "recovered", "recovery_manifest")}
        audit = {"inputs": inputs, "files": [1, 2, 3], "taxonomy": {"counts": {"total_rows": 3}}}
        path = self.root / "docs/gemini-source-catalog.json"
        path.parent.mkdir(); path.write_text(json.dumps(audit))
        dataset = {"id": "shortvideo", "version": "v1", "rows": 2, "users": 1, "items": 2,
            "quality": {"source_quality": {"source_sha256": "interactions", "recovered_sha256": "recovered",
                "recovery_manifest_sha256": "recovery_manifest"}}}
        value = {"available": True, "audit": audit, "audit_sha256": acceptance.sha256(path),
            "freshness": {"mode": "metadata_only", "inputs_match": True,
                "checks": [{"key": key, "status": "metadata_matches"} for key in inputs]},
            "active": {**{key: dataset[key] for key in ("version", "rows", "users", "items")}, "lineage_matches": True}}
        checker = acceptance.Acceptance(self.root, {}); checker.datasets = [dataset]
        class Client:
            def json(self, path): return self.value
        client = Client(); client.value = value
        self.assertEqual(checker.gemini_catalog(client)["full_expanded_rows"], 3)
        for change in ("missing", "changed", "version"):
            client.value = copy.deepcopy(value)
            if change == "missing": client.value["freshness"]["checks"].pop()
            elif change == "changed": client.value["freshness"]["checks"][0]["status"] = "missing"
            else: client.value["active"]["version"] = "other-source-version"
            with self.assertRaises(ValueError): checker.gemini_catalog(client)

    def test_independent_source_protocol_does_not_inherit_shortvideo_fingerprint(self):
        value = {"id":"vk-study", "schema":"vk-official-benchmark-v1", "protocol_fingerprint":"vk-fingerprint"}
        path = self.root / "study.json"
        path.write_text(json.dumps(value), encoding="utf8")
        item = {"id":"vk-study", "schema":value["schema"], "route":"vk-benchmarks", "path":"study.json",
                "sha256":acceptance.sha256(path), "protocol_fingerprint":"vk-fingerprint"}
        checker = acceptance.Acceptance(self.root, {"protocol_fingerprint":"shortvideo-fingerprint", "studies":[item,{"id":"other-study"}]})
        class Client:
            def json(self, url): return [{"id":"vk-study","manifest_sha256":item["sha256"]}] if url.endswith('vk-benchmarks') else value
            def get(self, url, expected):
                assert url.endswith('other-study') and expected == 409
        self.assertEqual("vk-study", checker.study(Client(),item)["id"])

    def test_readonly_connection_rejects_writes_and_does_not_create_missing_db(self):
        database = self.root / "fixture.sqlite"
        with writable(database) as connection:
            connection.execute("CREATE TABLE report_record (id TEXT)")
        with acceptance.connect_readonly(database) as connection:
            with self.assertRaises(sqlite3.OperationalError):
                connection.execute("INSERT INTO report_record VALUES ('changed')")
        with self.assertRaises(sqlite3.OperationalError), acceptance.connect_readonly(self.root / "absent.sqlite"):
            pass
        self.assertFalse((self.root / "absent.sqlite").exists())

    def test_logical_digest_ignores_page_layout_but_catches_same_count_edit(self):
        database = self.root / "fixture.sqlite"
        with writable(database) as connection:
            connection.execute("CREATE TABLE behavior_log (id INTEGER PRIMARY KEY, watch_time REAL)")
            connection.executemany("INSERT INTO behavior_log VALUES (?, ?)", [(2, 4.5), (1, 3.0)])
        with acceptance.connect_readonly(database) as connection:
            original = acceptance.table_digest(connection, "behavior_log")
        with writable(database) as connection:
            connection.execute("VACUUM")
        with acceptance.connect_readonly(database) as connection:
            self.assertEqual(original, acceptance.table_digest(connection, "behavior_log"))
        with writable(database) as connection:
            connection.execute("UPDATE behavior_log SET watch_time=5 WHERE id=2")
        with acceptance.connect_readonly(database) as connection:
            changed = acceptance.table_digest(connection, "behavior_log")
        self.assertEqual(original["rows"], changed["rows"])
        self.assertNotEqual(original["sha256"], changed["sha256"])

    def test_inventory_rejects_missing_changed_and_escape_paths(self):
        source = self.root / "model.npz"
        source.write_bytes(b"original")
        entry = {"path": "model.npz", "bytes": 8, "sha256": acceptance.sha256(source)}
        check = acceptance.Acceptance(self.root, {"files": [entry]})
        check.inventory()
        source.write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError, "changed"):
            check.inventory()
        source.unlink()
        with self.assertRaisesRegex(ValueError, "missing"):
            check.inventory()
        for path in ("../escape.json", str(self.root.parent / "outside.json"), "..\\escape.json"):
            with self.assertRaises(ValueError):
                acceptance.contained(self.root, path)

    def test_offline_db_mismatch_is_failed_and_baseline_is_not_refreshed(self):
        database = self.root / "fixture.sqlite"
        with writable(database) as connection:
            for table in acceptance.TABLES:
                columns = "dataset_id TEXT, version TEXT" if table == "dataset_version" else "id TEXT"
                connection.execute(f"CREATE TABLE {table} ({columns})")
        baseline = self.root / "baseline.json"
        source = self.root / "code.py"
        source.write_bytes(b"saved")
        value = {"schema": "pulselens-release-acceptance-v1", "version": "1.6.0",
                 "files": [{"path": "code.py", "bytes": 5, "sha256": acceptance.sha256(source)}],
                 "database_tables": {"dataset_info": {"rows": 99, "sha256": "wrong"}}}
        baseline.write_text(json.dumps(value), encoding="utf8")
        before = baseline.read_bytes()
        result = acceptance.run(self.root, baseline, database)
        self.assertEqual("failed", result["status"])
        self.assertIn("SQLite release state and integrity", result["failed_checks"])
        self.assertEqual(before, baseline.read_bytes())
        self.assertFalse(any(row["name"] == "stable live service" for row in result["checks"]))

    def test_overview_accepts_actual_six_kpis_without_a_ctr_card(self):
        check = acceptance.Acceptance(self.root, {})
        check.expected_kpis = {"views": 10, "users": 2, "items": 5, "avg_watch_time": 4.0,
                               "effective_count": 6, "completion_count": 3}
        payload = {"total_rows": 10, "kpis": [{"key": key, "value": value} for key, value in
                   {"views": 10, "users": 2, "effective_rate": 0.6, "completion_rate": 0.3,
                    "avg_watch_time": 4.0, "like_rate": 0.1}.items()]}

        class Client:
            def json(self, path):
                return [{"key": "click_rate", "supported": False}] if path == "/api/metrics" else payload
        check.overview(Client())
        payload["kpis"].append({"key": "click_rate", "value": 0.1})
        with self.assertRaisesRegex(ValueError, "CTR"):
            check.overview(Client())

    def test_unexpected_api_shape_records_failure_instead_of_escaping(self):
        check = acceptance.Acceptance(self.root, {})
        def malformed():
            return next(iter([]))
        check.check("missing metric", malformed)
        self.assertEqual("failed", check.checks[0]["status"])

    def test_duplicate_feedback_keys_are_rejected(self):
        check = acceptance.Acceptance(self.root, {})
        check.expected_kpis = {"views": 10}
        class Client:
            def json(self, path):
                return {"total_rows": 10, "actions": [{"key": "liked", "positive": 1, "known": 10,
                                                       "unknown": 0, "rate": 0.1}] * 6}
        with self.assertRaisesRegex(ValueError, "keys duplicated"):
            check.actions(Client())

    def vk_client(self, *, ready=True):
        check = acceptance.Acceptance(self.root, {})
        check.datasets = [{"id": "vk_lsvd", "status": "ready" if ready else "not_imported", "rows": 10,
                           "time_granularity": "week", "capabilities": {"category": False, "precise_time": False}}]
        check.expected_vk = {"rows": 10, "non_null_precise_times": 0, "week25_rows": 3}
        payloads = {
            "/api/overview?category=__acceptance_missing_category__": {"total_rows": 0, "kpis": [
                {"key": "views", "value": 0}, {"key": "completion_rate", "value": None}]},
            "/api/overview?dataset_id=vk_lsvd": {"total_rows": 10, "categories": [], "kpis": [{"key": "views", "value": 10}]},
            "/api/overview?dataset_id=vk_lsvd&week=25": {"total_rows": 3, "filters": {"week": 25}, "trend": [{"period": "week_25"}]},
            "/api/behaviors?dataset_id=vk_lsvd&week=25&page_size=2": {"total": 3, "items": [
                {"event_time": None, "period": "week_25", "official_week": 25, "official_split": "validation"} for _ in range(2)]},
            "/api/metrics?dataset_id=vk_lsvd": [{"key": "click_rate", "supported": False}, {"key": "ndcg", "supported": False}],
        }
        errors = {"/api/overview?dataset_id=unknown": 422,
                  "/api/overview?start=2022-09-22&end=2022-09-15": 422,
                  "/api/overview?completion_threshold=2": 422, "/api/behaviors?page_size=1000": 422,
                  "/api/users/__acceptance_missing_user__": 404}
        if ready:
            errors.update({path: 422 for path in (
                "/api/overview?dataset_id=vk_lsvd&start=2022-09-16", "/api/overview?dataset_id=vk_lsvd&start=not-a-date",
                "/api/overview?dataset_id=vk_lsvd&week=-1", "/api/overview?dataset_id=vk_lsvd&week=27",
                "/api/overview?dataset_id=vk_lsvd&category=anything")})
        else:
            errors["/api/overview?dataset_id=vk_lsvd"] = 409
        owner = self
        class Client:
            def __init__(self):
                self.requests, self.payloads = [], copy.deepcopy(payloads)
            def json(self, path):
                self.requests.append(("GET", path, 200))
                return self.payloads[path]
            def get(self, path, expected=200):
                owner.assertEqual(errors[path], expected)
                self.requests.append(("GET", path, expected))
                return b"{}", {}
        return check, Client()

    def test_ready_vk_uses_week_scope_and_readonly_metric_gates(self):
        check, client = self.vk_client()
        result = check.errors(client)
        self.assertEqual(10, result["explicit_error_cases"])
        self.assertEqual(3, result["vk"]["week25_rows"])
        self.assertFalse(result["vk"]["current_experiment_protocol_supported"])
        self.assertTrue(all(method == "GET" for method, _, _ in client.requests))
        self.assertFalse(any(status == 409 for _, _, status in client.requests))

    def test_unavailable_vk_retains_409_without_reading_ready_views(self):
        check, client = self.vk_client(ready=False)
        result = check.errors(client)
        self.assertEqual(6, result["explicit_error_cases"])
        self.assertIn(("GET", "/api/overview?dataset_id=vk_lsvd", 409), client.requests)
        self.assertFalse(any("/api/metrics" in path for _, path, _ in client.requests))

    def test_ready_vk_rejects_fabricated_semantics_and_enabled_training_metric(self):
        for changed in ("categories", "timestamp", "source_week", "ndcg", "ctr", "sql_timestamp", "rows"):
            with self.subTest(changed=changed):
                check, client = self.vk_client()
                if changed == "categories":
                    client.payloads["/api/overview?dataset_id=vk_lsvd"]["categories"] = [{"name": "invented"}]
                elif changed == "timestamp":
                    client.payloads["/api/behaviors?dataset_id=vk_lsvd&week=25&page_size=2"]["items"][0]["event_time"] = 123.0
                elif changed == "source_week":
                    client.payloads["/api/behaviors?dataset_id=vk_lsvd&week=25&page_size=2"]["items"][0]["official_week"] = 24
                elif changed == "ndcg":
                    client.payloads["/api/metrics?dataset_id=vk_lsvd"][1]["supported"] = True
                elif changed == "ctr":
                    client.payloads["/api/overview?dataset_id=vk_lsvd"]["kpis"].append({"key": "click_rate", "value": 0.1})
                elif changed == "sql_timestamp":
                    check.expected_vk["non_null_precise_times"] = 1
                else:
                    client.payloads["/api/overview?dataset_id=vk_lsvd"]["total_rows"] = 9
                with self.assertRaises(ValueError):
                    check.errors(client)

    def test_repeated_pagination_records_are_rejected(self):
        check = acceptance.Acceptance(self.root, {})
        check.expected_kpis = {"views": 10}
        class Client:
            def json(self, path):
                return {"items": [{"id": 1}, {"id": 2}], "page": 2, "total": 10}
        with self.assertRaisesRegex(ValueError, "repeats records"):
            check.queries(Client())

    def test_cli_protects_baseline_database_and_inventory_inputs(self):
        baseline = self.root / "baseline.json"
        model = self.root / "model.json"
        database = self.root / "fixture.json"
        model.write_bytes(b"model")
        database.write_bytes(b"database")
        # Main uses the project root for paths, including temporary test inputs.
        value = {"files": [{"path": model.relative_to(ROOT).as_posix()}]}
        baseline.write_text(json.dumps(value), encoding="utf8")
        for target in (baseline, database, model):
            before = target.read_bytes()
            code = acceptance.main(["--baseline", str(baseline), "--database", str(database), "--output", str(target)])
            self.assertEqual(2, code)
            self.assertEqual(before, target.read_bytes())

    def test_network_client_rejects_remote_origins_and_redirects(self):
        for url in ("https://127.0.0.1", "http://example.org", "http://127.0.0.1@evil.org",
                    "http://localhost/api", "http://localhost?query=1", "http://user@localhost"):
            with self.assertRaises(ValueError):
                acceptance.LocalClient(url)
        client = acceptance.LocalClient("http://127.0.0.1:8000")
        with self.assertRaises(ValueError):
            client.get("//evil.org")
        self.assertIsNone(acceptance.NoRedirect().redirect_request(None, None, 302, "", {}, "http://evil.org"))

    def zip_fixture(self, tampered=False, extra=False):
        def digest(data):
            return hashlib.sha256(data).hexdigest()
        report = b"<html>report</html>"
        (self.root / "docs").mkdir()
        (self.root / "docs/thesis-experiment-report.html").write_bytes(report)
        parent = {"id": "parent", "files": [{"name": "seed42-evaluation.json", "sha256": digest(b"original")}]}
        parent_data = acceptance.canonical(parent)
        study = {"seeds": [42], "files": [{"name": "report.html", "sha256": digest(report)}],
                 "source_study": {"id": "parent", "manifest_sha256": digest(parent_data)}}
        files = {"report.html": report, "study.json": acceptance.canonical(study), "source-study.json": parent_data,
                 "source-seed42-evaluation.json": b"tampered" if tampered else b"original"}
        if extra:
            files["unexpected.bin"] = b"extra"
        files["checksums.json"] = acceptance.canonical({name: digest(value) for name, value in files.items()})
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            for name, payload in files.items():
                archive.writestr(name, payload)
        return stream.getvalue(), study

    def test_zip_accepts_original_bound_source_chain(self):
        payload, study = self.zip_fixture()
        result = acceptance.verify_zip(payload, study, self.root)
        self.assertEqual(5, result["members"])

    def test_zip_rejects_self_consistent_tampered_parent_evaluation(self):
        payload, study = self.zip_fixture(tampered=True)
        with self.assertRaisesRegex(ValueError, "parent seed evidence"):
            acceptance.verify_zip(payload, study, self.root)

    def test_zip_rejects_extra_member_even_with_valid_checksum(self):
        payload, study = self.zip_fixture(extra=True)
        with self.assertRaisesRegex(ValueError, "unexpected"):
            acceptance.verify_zip(payload, study, self.root)


if __name__ == "__main__":
    unittest.main()
