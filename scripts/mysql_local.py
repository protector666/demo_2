"""Manage only PulseLens's private, loopback MySQL verification instance.

The installed MySQL84 service and its data/configuration are never used here.
Credentials stay in ignored, owner-private .runtime/mysql-local. Library callers
may use config_url()/connection_kwargs(); never print those return values.
"""
import argparse
import base64
import configparser
import json
import os
import secrets
import socket
import stat
import subprocess
import sys
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

import pymysql

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / ".runtime/mysql-local"
CONFIG = PRIVATE / "credentials.json"
PUBLIC = ROOT / ".runtime/mysql-local-status.json"
DEFAULT_MYSQLD = Path(r"C:\Program Files\MySQL\MySQL Server 8.4\bin\mysqld.exe")
DATABASES = ("pulselens_verify", "pulselens_restored", "pulselens_rollback")
SCHEMA = "pulselens-private-mysql-v1"


class LocalMySQLError(RuntimeError):
    """Safe error message: never includes a connection URL or SQL parameters."""


def require(condition, message):
    if not condition:
        raise LocalMySQLError(message)


def contained(path):
    path = Path(path).resolve()
    require(path.is_relative_to(ROOT.resolve()) and path != ROOT.resolve(), "Managed path escaped the project.")
    return path


def validate_private_acl(summary):
    allowed = {summary["owner_sid"], "S-1-3-4", "S-1-5-18", "S-1-5-32-544"}
    require(summary["protected"] and set(summary["allow_sids"]) <= allowed,
            "Private MySQL directory must have owner-only protected permissions (plus SYSTEM/Administrators); no credential was written.")


def private_acl_summary():
    path = "'" + str(PRIVATE).replace("'", "''") + "'"
    command = "$ErrorActionPreference='Stop'; Import-Module (Join-Path $PSHOME 'Modules\\Microsoft.PowerShell.Security\\Microsoft.PowerShell.Security.psd1') -Force; $a=Get-Acl -LiteralPath " + path + "; @{protected=$a.AreAccessRulesProtected; owner_sid=$a.GetOwner([System.Security.Principal.SecurityIdentifier]).Value; allow_sids=@($a.Access | Where-Object AccessControlType -eq 'Allow' | ForEach-Object {$_.IdentityReference.Translate([System.Security.Principal.SecurityIdentifier]).Value})} | ConvertTo-Json -Compress"
    result = subprocess.run(["powershell.exe", "-NoProfile", "-EncodedCommand",
                             base64.b64encode(command.encode("utf-16le")).decode("ascii")],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    require(result.returncode == 0, "Cannot verify the private credential-directory permissions.")
    summary = json.loads(result.stdout.decode("utf-8-sig"))
    validate_private_acl(summary)
    return summary


def private_json(path, value):
    temporary = path.with_name("." + path.name + "-" + uuid.uuid4().hex)
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf8") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def validate_config(value):
    require(value.get("schema") == SCHEMA, "Unknown private instance configuration.")
    require(Path(value["project_root"]).resolve() == ROOT.resolve(), "Private instance belongs to another checkout.")
    require(value["host"] == "127.0.0.1" and isinstance(value["port"], int)
            and 1024 <= value["port"] <= 65535 and value["port"] != 3306,
            "The private instance must use its own loopback port, never 3306.")
    require(Path(value["datadir"]).resolve() == contained(PRIVATE / "data"), "Unexpected managed data directory.")
    require(tuple(value["databases"]) == DATABASES, "Unexpected managed database names.")
    require(value["app_user"] == "pulselens_local" and value["admin_user"] == "root", "Unexpected instance accounts.")
    require(value["admin_password"] and value["app_password"], "Private instance credentials are incomplete.")
    if value.get("path_alias"):
        validate_alias(Path(value["path_alias"]))
    return value


def validate_alias(alias):
    require(alias.is_absolute() and str(alias).isascii(), "The explicit MySQL path alias must be an absolute ASCII path.")
    require(os.path.lexists(alias), "The saved MySQL path alias is missing; recreate it explicitly with --path-alias.")
    info = alias.lstat()
    require(getattr(info, "st_reparse_tag", None) == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003),
            "Existing path alias is not a directory junction; it was not changed.")
    require(alias.resolve() == PRIVATE.resolve(), "Path alias points elsewhere; it was not changed.")
    return alias


def ensure_alias(alias):
    # Only this explicit path may be created. No drives are substituted and no
    # existing external directory is moved, reset, removed or overwritten.
    alias = Path(os.path.abspath(alias))
    require(alias.is_absolute() and str(alias).isascii(), "The explicit MySQL path alias must be an absolute ASCII path.")
    if os.path.lexists(alias):
        return validate_alias(alias)
    require(alias.parent.is_dir(), "The explicit ASCII alias parent must already exist.")
    quote = lambda text: "'" + str(text).replace("'", "''") + "'"
    command = "$ErrorActionPreference='Stop'; New-Item -ItemType Junction -Path " + quote(alias) + " -Target " + quote(PRIVATE) + " | Out-Null"
    result = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand",
                             base64.b64encode(command.encode("utf-16le")).decode("ascii")],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    require(result.returncode == 0, "Could not create the explicit ASCII junction; no existing path was changed.")
    return validate_alias(alias)


def launch_root(config):
    # Preserve the ASCII spelling passed to mysqld rather than resolving it back
    # to the physical Unicode checkout path. Identity checks do resolve it.
    return Path(config.get("path_alias") or PRIVATE)


def load_config():
    """Return private configuration to a caller running as its owner. Do not log."""
    require(CONFIG.is_file(), "Private MySQL is not initialized; run mysql-start.cmd.")
    return validate_config(json.loads(CONFIG.read_text(encoding="utf8")))


def connection_kwargs(database=None, admin=False):
    config = load_config()
    require(database is None or database in DATABASES, "Database is outside this verification instance's namespace.")
    return {"host": config["host"], "port": config["port"],
            "user": config["admin_user"] if admin else config["app_user"],
            "password": config["admin_password"] if admin else config["app_password"],
            "database": database, "charset": "utf8mb4", "autocommit": True,
            "connect_timeout": 2, "read_timeout": 20, "write_timeout": 20,
            "ssl_ca": str(PRIVATE / "data/ca.pem"), "ssl_verify_cert": True, "ssl_verify_identity": False}


def config_url(database, admin=False):
    """Return a secret SQLAlchemy URL string for direct use, never for printing."""
    from sqlalchemy.engine import URL
    config = load_config()
    require(database in DATABASES, "Database is outside this verification instance's namespace.")
    return URL.create("mysql+pymysql", username=config["admin_user"] if admin else config["app_user"],
                      password=config["admin_password"] if admin else config["app_password"],
                      host=config["host"], port=config["port"], database=database,
                      query={"charset": "utf8mb4", "ssl_ca": str(PRIVATE / "data/ca.pem"),
                             "ssl_check_hostname": "false"}).render_as_string(hide_password=False)


def port_open(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.3)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def verify_identity(config, identity):
    require(identity["server_uuid"] == config["server_uuid"], "Port belongs to another MySQL server; no action taken.")
    require(Path(identity["datadir"]).resolve() == Path(config["datadir"]).resolve(), "Server data directory differs; no action taken.")
    require(identity["port"] == config["port"], "Server port differs; no action taken.")
    require(identity["version"].startswith("8.4."), "This verifier supports the installed MySQL 8.4 instance only.")
    return identity


def server_identity(connection):
    with connection.cursor() as cursor:
        cursor.execute("SELECT @@server_uuid, @@datadir, @@port, @@version, @@bind_address")
        server_uuid, datadir, port, version, bind_address = cursor.fetchone()
    return {"server_uuid": server_uuid, "datadir": datadir, "port": int(port),
            "version": version, "bind_address": bind_address}


def process_details(process_id):
    require(isinstance(process_id, int) and process_id > 0, "Invalid managed process identifier.")
    command = "$ErrorActionPreference='Stop'; $p=Get-CimInstance Win32_Process -Filter 'ProcessId=" + str(process_id) + "'; if(-not $p){throw 'Process missing'}; @{pid=[int]$p.ProcessId; parent_pid=[int]$p.ParentProcessId; executable=$p.ExecutablePath; created_at=$p.CreationDate.ToUniversalTime().ToString('o')} | ConvertTo-Json -Compress"
    result = subprocess.run(["powershell.exe", "-NoProfile", "-EncodedCommand",
                             base64.b64encode(command.encode("utf-16le")).decode("ascii")],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    require(result.returncode == 0, "Cannot verify the managed MySQL process identity; no action taken.")
    return json.loads(result.stdout.decode("utf-8-sig"))


def verify_process(config, launcher_pid=None):
    path = PRIVATE / "mysqld.pid"
    require(path.is_file(), "Managed server PID file is missing.")
    process = process_details(int(path.read_text(encoding="ascii").strip()))
    require(Path(process["executable"]).resolve() == Path(config["mysqld"]).resolve(),
            "Managed PID now has a different executable; no action taken.")
    # MySQL 8.4 on Windows can supervise a worker child. The PID file refers to
    # that worker rather than the Popen supervisor process.
    if launcher_pid is not None:
        require(process["pid"] == launcher_pid or process["parent_pid"] == launcher_pid,
                "Ready server is not the launched process or its worker; no action taken.")
    return process


def public_status(config, identity=None, state="stopped"):
    value = {"status": state, "host": config["host"], "port": config["port"],
             "datadir": config["datadir"], "databases": list(DATABASES),
             "server_uuid": config.get("server_uuid"), "service_registered": False,
             "installed_mysql84_service_untouched": True}
    if config.get("path_alias"):
        value["path_alias"] = config["path_alias"]
    if identity:
        value.update({key: identity[key] for key in ("server_uuid", "version", "bind_address")})
        process = verify_process(config)
        value["process_id"] = process["pid"]
        value["supervisor_process_id"] = process["parent_pid"]
        value["process_started_at"] = process["created_at"]
    PUBLIC.parent.mkdir(exist_ok=True)
    PUBLIC.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf8")
    return value


@contextmanager
def manager_lock():
    PRIVATE.parent.mkdir(exist_ok=True)
    PRIVATE.mkdir(mode=0o700, exist_ok=True)
    contained(PRIVATE)
    private_acl_summary()
    path = PRIVATE / "manager.lock"
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError as error:
        raise LocalMySQLError("Another instance-manager operation is in progress; inspect the private lock if a previous process crashed.") from error
    try:
        with os.fdopen(descriptor, "w", encoding="ascii") as stream:
            stream.write(str(os.getpid()))
        yield
    finally:
        path.unlink(missing_ok=True)


def new_config(mysqld, port):
    require(1024 <= port <= 65535 and port != 3306, "Choose a private port other than 3306.")
    require(mysqld.is_file() and mysqld.name.lower() == "mysqld.exe", "Installed MySQL mysqld.exe was not found.")
    require(not port_open(port), "Private port is occupied; no instance was initialized.")
    require(not any(path.name != "manager.lock" for path in PRIVATE.iterdir()),
            "Unknown files exist in the private instance directory; refusing to initialize over them.")
    value = {"schema": SCHEMA, "project_root": str(ROOT), "host": "127.0.0.1", "port": port,
             "mysqld": str(mysqld.resolve()), "datadir": str(contained(PRIVATE / "data")),
             "admin_user": "root", "admin_password": secrets.token_urlsafe(36),
             "app_user": "pulselens_local", "app_password": secrets.token_urlsafe(36),
             "databases": list(DATABASES), "initialized": False}
    validate_config(value)
    private_json(CONFIG, value)
    return value


def initialize(config):
    datadir = Path(config["datadir"])
    require(not datadir.exists(), "Incomplete instance initialization exists; inspect it without deleting data automatically.")
    command = [config["mysqld"], "--no-defaults", "--initialize",
               "--basedir=" + str(Path(config["mysqld"]).parents[1]),
               "--datadir=" + str(launch_root(config) / "data"), "--log-error=" + str(launch_root(config) / "initialize.log")]
    with (PRIVATE / "initialize-process.log").open("wb") as log:
        result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT,
                                timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    require(result.returncode == 0, "MySQL initialization failed; inspect the private initialize logs locally.")
    automatic = configparser.ConfigParser()
    automatic.read(datadir / "auto.cnf", encoding="utf8")
    config["server_uuid"] = automatic["auto"]["server-uuid"]
    config["initialized"] = True
    private_json(CONFIG, config)


def bootstrap_sql(config):
    # Generated urlsafe credentials have no SQL quoting characters. Secrets are
    # written only under the owner-private directory, never in process arguments.
    for key in ("admin_password", "app_password"):
        require(all(character.isalnum() or character in "_-" for character in config[key]), "Unexpected generated password format.")
    statements = [f"ALTER USER 'root'@'localhost' IDENTIFIED BY '{config['admin_password']}';",
                  f"CREATE USER IF NOT EXISTS 'pulselens_local'@'127.0.0.1' IDENTIFIED BY '{config['app_password']}';"]
    for database in DATABASES:
        statements.extend([f"CREATE DATABASE IF NOT EXISTS `{database}` CHARACTER SET utf8mb4 COLLATE utf8mb4_bin;",
                           f"GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, REFERENCES ON `{database}`.* TO 'pulselens_local'@'127.0.0.1';"])
    return "\n".join(statements) + "\n"


def server_arguments(config, bootstrap):
    launch = launch_root(config)
    args = [config["mysqld"], "--no-defaults", "--console", "--basedir=" + str(Path(config["mysqld"]).parents[1]),
            "--datadir=" + str(launch / "data"), "--bind-address=127.0.0.1", "--port=" + str(config["port"]),
            "--mysqlx=OFF", "--skip-log-bin", "--innodb-buffer-pool-size=64M", "--performance-schema=OFF",
            "--max-connections=20", "--pid-file=" + str(launch / "mysqld.pid"),
            "--log-error=" + str(launch / "server.log")]
    if bootstrap:
        args.append("--init-file=" + str(launch / "bootstrap.sql"))
    return args


def start(mysqld=DEFAULT_MYSQLD, port=3337, path_alias=None):
    with manager_lock():
        config = load_config() if CONFIG.exists() else new_config(Path(mysqld), port)
        require(config["port"] == port, "Configured private port differs; no action taken.")
        if path_alias:
            alias = Path(os.path.abspath(path_alias))
            require(not config.get("path_alias") or Path(config["path_alias"]) == alias, "A different alias is already recorded; no configuration changed.")
            alias = ensure_alias(alias)
            config["path_alias"] = str(alias)
            private_json(CONFIG, config)
        if port_open(port):
            try:
                with pymysql.connect(**connection_kwargs(admin=True)) as connection:
                    identity = verify_identity(config, server_identity(connection))
                    require(identity["bind_address"] == "127.0.0.1", "Private server is not restricted to loopback.")
            except pymysql.MySQLError as error:
                raise LocalMySQLError("Private port is occupied or authentication failed; refusing to replace the server.") from error
            if not config.get("bootstrapped", False):
                finish_bootstrap(config)
            return public_status(config, identity, "running")
        if not config["initialized"]:
            initialize(config)
        bootstrap = not config.get("bootstrapped", False)
        boot_path = PRIVATE / "bootstrap.sql"
        if bootstrap:
            # This private file may remain if initialization was interrupted.
            # Recreate it from the same owned configuration, never append SQL.
            boot_path.unlink(missing_ok=True)
            with boot_path.open("x", encoding="utf8") as stream:
                stream.write(bootstrap_sql(config))
        with (PRIVATE / "server-process.log").open("ab") as log:
            process = subprocess.Popen(server_arguments(config, bootstrap), stdin=subprocess.DEVNULL,
                                       stdout=log, stderr=subprocess.STDOUT, close_fds=True,
                                       cwd=config["datadir"],
                                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        ready = False
        for _ in range(200):
            if process.poll() is not None:
                break
            try:
                with pymysql.connect(**connection_kwargs(admin=True)) as connection:
                    identity = verify_identity(config, server_identity(connection))
                    require(identity["bind_address"] == "127.0.0.1", "Private server is not restricted to loopback.")
                    worker = verify_process(config, process.pid)
                ready = True
                break
            except pymysql.MySQLError:
                time.sleep(0.25)
        if not ready:
            raise LocalMySQLError(f"Private MySQL did not become ready (exit={process.poll()}); inspect private logs. No unrelated process was stopped.")
        finish_bootstrap(config)
        config["last_launch"] = {"supervisor_pid": process.pid, "worker": worker}
        private_json(CONFIG, config)
        return public_status(config, identity, "running")


def finish_bootstrap(config):
    # A successful administrator connection alone does not prove the scoped
    # application account was created. Verify it before deleting bootstrap SQL.
    try:
        with pymysql.connect(**connection_kwargs(DATABASES[0])) as connection:
            verify_identity(config, server_identity(connection))
    except pymysql.MySQLError as error:
        raise LocalMySQLError("Private administrator is ready but the scoped application account is unavailable.") from error
    config["bootstrapped"] = True
    private_json(CONFIG, config)
    (PRIVATE / "bootstrap.sql").unlink(missing_ok=True)


def status():
    if not CONFIG.is_file():
        return {"status": "not_initialized", "port": 3337, "service_registered": False}
    config = load_config()
    if not port_open(config["port"]):
        return public_status(config)
    try:
        with pymysql.connect(**connection_kwargs(admin=True)) as connection:
            return public_status(config, verify_identity(config, server_identity(connection)), "running")
    except pymysql.MySQLError as error:
        raise LocalMySQLError("The private port cannot be authenticated; no action taken.") from error


def stop():
    require(CONFIG.is_file(), "Private MySQL is not initialized; nothing was stopped.")
    with manager_lock():
        config = load_config()
        if not port_open(config["port"]):
            return public_status(config)
        try:
            with pymysql.connect(**connection_kwargs(admin=True)) as connection:
                verify_identity(config, server_identity(connection))
                verify_process(config)
                with connection.cursor() as cursor:
                    try:
                        cursor.execute("SHUTDOWN")
                    except pymysql.OperationalError as error:
                        # Some versions close the session during SHUTDOWN.
                        # Accept that only if this identified server really stops.
                        if not error.args or error.args[0] not in (2006, 2013):
                            raise
        except pymysql.MySQLError as error:
            raise LocalMySQLError("The identified private MySQL could not be shut down safely; no process was killed.") from error
        for _ in range(120):
            if not port_open(config["port"]) and not (PRIVATE / "mysqld.pid").exists():
                return public_status(config)
            time.sleep(0.25)
        raise LocalMySQLError("Private MySQL is still shutting down; no process was killed.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("start", "status", "stop"))
    parser.add_argument("--mysqld", type=Path, default=DEFAULT_MYSQLD)
    parser.add_argument("--port", type=int, default=3337)
    parser.add_argument("--path-alias", type=Path, help="Explicit ASCII directory junction to this private instance; never substitutes a drive")
    args = parser.parse_args(argv)
    try:
        require(os.name == "nt", "This local-instance launcher is for the installed Windows MySQL 8.4 binary.")
        result = start(args.mysqld, args.port, args.path_alias) if args.action == "start" else status() if args.action == "status" else stop()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except LocalMySQLError as error:
        print(str(error), file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, subprocess.SubprocessError, pymysql.MySQLError):
        # Never format driver exceptions: they may contain account names,
        # connection parameters or bootstrap SQL. Private logs stay local.
        print("Private MySQL operation did not complete. Check the private instance directory/logs locally; no unrelated service was changed.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
