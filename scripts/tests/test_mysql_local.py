"""Instance-manager boundaries without connecting to any MySQL server."""
import importlib.util
import json
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import redirect_stderr

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("mysql_local", ROOT / "scripts/mysql_local.py")
local = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(local)


class MySQLLocalTests(unittest.TestCase):
    def config(self):
        return {"schema": local.SCHEMA, "project_root": str(ROOT), "host": "127.0.0.1", "port": 3337,
                "mysqld": str(local.DEFAULT_MYSQLD), "datadir": str(local.PRIVATE / "data"),
                "admin_user": "root", "admin_password": "private-root-secret", "app_user": "pulselens_local",
                "app_password": "private-app-secret", "databases": list(local.DATABASES),
                "server_uuid": "owned-uuid", "initialized": True}

    def test_config_rejects_global_port_remote_host_and_foreign_root(self):
        for field, value in (("port", 3306), ("host", "0.0.0.0"), ("project_root", str(ROOT.parent)),
                             ("datadir", str(ROOT / "unrelated-data")), ("databases", ["mysql"])):
            config = self.config()
            config[field] = value
            with self.assertRaises(local.LocalMySQLError):
                local.validate_config(config)

    def test_identity_rejects_wrong_uuid_datadir_or_port(self):
        config = self.config()
        identity = {"server_uuid": "owned-uuid", "datadir": config["datadir"], "port": 3337, "version": "8.4.8"}
        local.verify_identity(config, identity)
        for field, value in (("server_uuid", "another-server"), ("datadir", str(ROOT / "other")), ("port", 3306)):
            with self.assertRaises(local.LocalMySQLError):
                local.verify_identity(config, {**identity, field: value})

    def test_arguments_use_only_loopback_owned_paths_and_no_password(self):
        config = self.config()
        args = local.server_arguments(config, True)
        self.assertEqual("--no-defaults", args[1])
        self.assertIn("--bind-address=127.0.0.1", args)
        self.assertIn("--port=3337", args)
        self.assertIn("--mysqlx=OFF", args)
        self.assertFalse(any("--install" in value or "--skip-grant-tables" in value for value in args))
        self.assertNotIn(config["admin_password"], " ".join(args))
        self.assertNotIn(config["app_password"], " ".join(args))

    def test_bootstrap_has_only_scoped_app_grants_and_rejects_sql_password_characters(self):
        config = self.config()
        sql = local.bootstrap_sql(config)
        self.assertNotIn("ON *.*", sql)
        self.assertNotIn("GRANT OPTION", sql)
        self.assertEqual(3, sql.count("GRANT SELECT"))
        for database in local.DATABASES:
            self.assertIn("`" + database + "`.*", sql)
        config["app_password"] = "quote'injection"
        with self.assertRaises(local.LocalMySQLError):
            local.bootstrap_sql(config)

    def test_connection_library_rejects_database_outside_namespace(self):
        with patch.object(local, "load_config", return_value=self.config()):
            for database in ("mysql", "other_project", "pulselens_verify;DROP DATABASE mysql"):
                with self.assertRaises(local.LocalMySQLError):
                    local.connection_kwargs(database)
                with self.assertRaises(local.LocalMySQLError):
                    local.config_url(database)
            kwargs = local.connection_kwargs("pulselens_verify")
            self.assertEqual("pulselens_local", kwargs["user"])
            self.assertEqual(3337, kwargs["port"])
            self.assertTrue(kwargs["ssl_verify_cert"])
            self.assertFalse(kwargs["ssl_verify_identity"])
            self.assertEqual(str(local.PRIVATE / "data/ca.pem"), kwargs["ssl_ca"])

    def test_public_status_never_serializes_credentials(self):
        runtime = ROOT / ".runtime/mysql-manager-tests"
        runtime.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=runtime) as directory, patch.object(local, "PUBLIC", Path(directory) / "status.json"):
            result = local.public_status(self.config())
            text = json.dumps(result)
            self.assertNotIn("private-root-secret", text)
            self.assertNotIn("private-app-secret", text)
            self.assertNotIn("password", text)

    def test_private_json_refuses_to_leak_into_stdout_and_roundtrips(self):
        runtime = ROOT / ".runtime/mysql-manager-tests"
        runtime.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=runtime) as directory:
            target = Path(directory) / "secret.json"
            local.private_json(target, {"password": "private-secret"})
            self.assertEqual({"password": "private-secret"}, json.loads(target.read_text(encoding="utf8")))
            self.assertEqual(["secret.json"], [path.name for path in target.parent.iterdir()])

    def test_alias_rejects_existing_regular_directory_and_relative_or_unicode_paths(self):
        runtime = ROOT / ".runtime/mysql-manager-tests"
        runtime.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=runtime) as directory:
            # The checkout is Unicode, so an existing directory also fails the
            # ASCII precondition before it could ever be treated as a junction.
            for path in (Path(directory), Path("relative-alias"), Path("C:/中文-alias")):
                with self.assertRaises(local.LocalMySQLError):
                    local.validate_alias(path)

    def test_launch_arguments_preserve_explicit_ascii_alias_spelling(self):
        config = self.config()
        config["path_alias"] = "C:/allowed-ascii/pulselens-mysql-local"
        args = local.server_arguments(config, True)
        joined = " ".join(args)
        self.assertIn(str(Path(config["path_alias"]) / "data"), joined)
        self.assertNotIn(config["datadir"], joined)

    def test_credentials_directory_must_not_grant_other_users_access(self):
        value = {"protected": True, "owner_sid": "owner", "allow_sids": ["owner", "S-1-3-4", "S-1-5-18", "S-1-5-32-544"]}
        local.validate_private_acl(value)
        for changed in ({**value, "protected": False}, {**value, "allow_sids": value["allow_sids"] + ["S-1-5-11"]}):
            with self.assertRaises(local.LocalMySQLError):
                local.validate_private_acl(changed)

    def test_process_parent_binding_accepts_mysql_supervisor_worker_only(self):
        runtime = ROOT / ".runtime/mysql-manager-tests"
        runtime.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=runtime) as directory:
            private = Path(directory)
            (private / "mysqld.pid").write_text("44", encoding="ascii")
            process = {"pid": 44, "parent_pid": 33, "executable": str(local.DEFAULT_MYSQLD), "created_at": "time"}
            with patch.object(local, "PRIVATE", private), patch.object(local, "process_details", return_value=process):
                self.assertEqual(44, local.verify_process(self.config(), 33)["pid"])
                with self.assertRaises(local.LocalMySQLError):
                    local.verify_process(self.config(), 22)
                with patch.object(local, "process_details", return_value={**process, "executable": str(ROOT / "other.exe")}):
                    with self.assertRaises(local.LocalMySQLError):
                        local.verify_process(self.config(), 33)

    def test_manager_lock_rejects_concurrent_operations_without_removing_first_lock(self):
        runtime = ROOT / ".runtime/mysql-manager-tests"
        runtime.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=runtime) as directory:
            private = Path(directory) / "private"
            with patch.object(local, "PRIVATE", private), patch.object(local, "private_acl_summary"):
                with local.manager_lock():
                    with self.assertRaises(local.LocalMySQLError), local.manager_lock():
                        pass
                    self.assertTrue((private / "manager.lock").is_file())
                self.assertFalse((private / "manager.lock").exists())

    def test_cli_does_not_print_driver_exception_credentials(self):
        error = local.pymysql.MySQLError("secret-that-must-not-be-printed")
        stderr = io.StringIO()
        with patch.object(local, "start", side_effect=error), redirect_stderr(stderr):
            code = local.main(["start"])
        self.assertEqual(1, code)
        self.assertNotIn("secret-that-must-not-be-printed", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
