"""Guard report output and prove that read-only checks compare the full copy."""
import copy
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT / "scripts"))
SPEC = importlib.util.spec_from_file_location("mysql_verifier_review", PROJECT / "scripts/verify_mysql.py")
verifier = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verifier)


class MySQLVerifierTests(unittest.TestCase):
    def setUp(self):
        parent = PROJECT / ".runtime/mysql-review-tests"
        parent.mkdir(parents=True, exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(dir=parent)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        for relative in ("docs", "backend/data/studies/fixed", ".runtime/mysql-local", ".runtime/mysql-reports"):
            (self.root / relative).mkdir(parents=True, exist_ok=True)
        self.inputs = {
            "backend/data/pulselens.db": b"unchanged database bytes",
            ".runtime/mysql-local/credentials.json": b"private fixture only",
            "backend/data/studies/fixed/study.json": b"immutable study bytes",
            "docs/pinned.json": b"pinned evidence bytes",
        }
        for relative, payload in self.inputs.items():
            (self.root / relative).write_bytes(payload)
        baseline = {"files": [{"path": "backend/data/studies/fixed/study.json"}, {"path": "docs/pinned.json"}]}
        (self.root / "docs/release-baseline.json").write_text(json.dumps(baseline), encoding="utf8")
        self.root_patch = patch.object(verifier, "ROOT", self.root)
        self.root_patch.start()
        self.addCleanup(self.root_patch.stop)

    def test_invalid_outputs_are_rejected_before_work_and_keep_inputs_unchanged(self):
        targets = [*self.inputs, "docs/release-baseline.json"]
        for relative in targets:
            with self.subTest(relative=relative):
                target = self.root / relative
                before = target.read_bytes()
                with patch.object(verifier, "run") as work, redirect_stderr(io.StringIO()):
                    result = verifier.main(["--output", str(target)])
                self.assertEqual(2, result)
                work.assert_not_called()
                self.assertEqual(before, target.read_bytes())

    def test_existing_unpinned_document_is_not_silently_overwritten(self):
        target = self.root / "docs/notes.json"
        target.write_bytes(b"existing notes")
        with self.assertRaises(ValueError):
            verifier.validate_output(target)
        self.assertEqual(b"existing notes", target.read_bytes())

    def test_latest_report_and_scratch_report_are_valid_destinations(self):
        latest = self.root / "docs/mysql-runtime-verification.json"
        latest.write_bytes(b"old report")
        scratch = self.root / ".runtime/mysql-reports/isolated.json"
        self.assertEqual(latest, verifier.validate_output(latest))
        self.assertEqual(scratch, verifier.validate_output(scratch))
        with patch.object(verifier, "run", return_value={"status": "passed", "mode": "read_only"}) as work, redirect_stdout(io.StringIO()):
            self.assertEqual(0, verifier.main(["--output", str(latest)]))
        work.assert_called_once()
        self.assertEqual("passed", json.loads(latest.read_text(encoding="utf8"))["status"])

    def test_pinned_latest_report_remains_protected(self):
        target = self.root / "docs/mysql-runtime-verification.json"
        target.write_bytes(b"historical proof")
        baseline = {"files": [{"path": "docs/mysql-runtime-verification.json"}]}
        (self.root / "docs/release-baseline.json").write_text(json.dumps(baseline), encoding="utf8")
        with self.assertRaises(ValueError):
            verifier.validate_output(target)
        self.assertEqual(b"historical proof", target.read_bytes())

    def read_only_result(self, *, changed_table=None, report_history_differs=False, changed_baseline_table=None, study_count=4):
        counts = {"dataset_info": 2, "behavior_log": 150000, "model_experiment": 25,
                  "research_study": study_count, "dataset_version": 2, "experiment_job": 0, "report_record": 9}
        raw = {name: {"rows": count, "sha256": "raw-" + name} for name, count in counts.items()}
        baseline = {"schema": "pulselens-release-acceptance-v1", "version": "1.8.0",
                    "database_tables": copy.deepcopy(raw)}
        if changed_baseline_table:
            baseline["database_tables"][changed_baseline_table]["sha256"] = "baseline differs at unchanged count"
        source = {"schema": "pulselens-semantic-snapshot-v1",
                  "tables": {name: {"rows": count, "sha256": "source-" + name} for name, count in counts.items()},
                  "sha256": "source-semantic"}
        target = copy.deepcopy(source)
        if changed_table:
            target["tables"][changed_table]["sha256"] = "corrupted non-numeric field"
        if report_history_differs:
            target["tables"]["report_record"] = {"rows": 11, "sha256": "two-local-exports"}
        def snapshot(value):
            return copy.deepcopy(source if str(value).startswith("sqlite") else target)
        fake_engine = SimpleNamespace(dispose=lambda: None)
        with ExitStack() as stack:
            stack.enter_context(patch.object(verifier, "release_baseline", return_value=baseline))
            stack.enter_context(patch.object(verifier, "sqlite_state", side_effect=lambda: copy.deepcopy(raw)))
            stack.enter_context(patch.object(verifier, "engine", return_value=fake_engine))
            stack.enter_context(patch.object(verifier.storage, "validate_mysql_schema", return_value={"status": "passed"}))
            stack.enter_context(patch.object(verifier, "numeric_fidelity", return_value={"status": "passed"}))
            stack.enter_context(patch.object(verifier, "protocol_fidelity", return_value={"status": "passed"}))
            stack.enter_context(patch.object(verifier, "api_checks", return_value={"status": "passed"}))
            stack.enter_context(patch.object(verifier.mysql_local, "config_url", return_value="mysql+pymysql://fixture@127.0.0.1/pulselens_verify"))
            stack.enter_context(patch.object(verifier.transfer, "snapshot_digest", side_effect=snapshot))
            return verifier.run(SimpleNamespace(exercise=False, base_url="http://127.0.0.1:8011", backup_dir=self.root / "unused"))

    def test_non_numeric_behavior_corruption_is_rejected(self):
        self.assertEqual("failed", self.read_only_result(changed_table="behavior_log")["status"])

    def test_changed_job_state_is_rejected(self):
        self.assertEqual("failed", self.read_only_result(changed_table="experiment_job")["status"])

    def test_new_independent_study_uses_reviewed_baseline_count(self):
        report = self.read_only_result(study_count=5)
        self.assertEqual("passed", report["status"])
        self.assertEqual(5, report["source_sqlite_before"]["research_study"]["rows"])

    def test_independent_report_history_does_not_make_an_identical_copy_fail(self):
        self.assertEqual("passed", self.read_only_result(report_history_differs=True)["status"])

    def test_current_baseline_version_and_vk_augmented_behavior_count_are_used(self):
        report = self.read_only_result()
        self.assertEqual("passed", report["status"])
        self.assertEqual("1.8.0", report["version"])
        self.assertEqual(150000, report["source_sqlite_before"]["behavior_log"]["rows"])

    def test_every_pinned_release_table_is_compared_before_mysql_work(self):
        for table in verifier.RELEASE_TABLES:
            with self.subTest(table=table), self.assertRaisesRegex(ValueError, "pinned baseline"):
                self.read_only_result(changed_baseline_table=table)


if __name__ == "__main__":
    unittest.main()
