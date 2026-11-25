"""Run a separate MySQL-backed workspace without changing SQLite's profile."""
import argparse
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

from sqlalchemy import create_engine, text

import mysql_local
from verify_acceptance import LocalClient

ROOT = Path(__file__).resolve().parents[1]
RECORD = ROOT / ".runtime/server-mysql.json"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def health(port):
    try:
        return LocalClient(f"http://127.0.0.1:{port}").json("/api/health")
    except (OSError, ValueError):
        return None


def status():
    if not RECORD.exists():
        return {"status": "stopped", "profile": "mysql"}
    record = json.loads(RECORD.read_text(encoding="utf-8-sig"))
    require(Path(record["root"]).resolve() == ROOT.resolve(), "MySQL app record belongs to another checkout.")
    value = health(record["port"])
    if value is None:
        return {"status": "not_ready", "profile": "mysql", "port": record["port"]}
    require(value.get("service") == "pulselens" and value.get("instance_id") == record["instance_id"]
            and value.get("database") == "mysql", "The recorded port belongs to another app instance.")
    return {"status": "running", "profile": "mysql", "port": record["port"], "health": value}


def run_launcher(action, env=None, port=8011):
    command = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
               str(ROOT / ("start.ps1" if action == "start" else "stop.ps1")), "-RuntimeName", "mysql"]
    if action == "start":
        command += ["-Port", str(port), "-NoBrowser"]
    completed = subprocess.run(command, cwd=ROOT, env=env,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    require(completed.returncode == 0, "MySQL app launcher failed; inspect .runtime/server-mysql-error.log.")


def start(database="pulselens_verify", port=8011, no_browser=False):
    require(1024 <= port <= 65535 and port not in {8000, 3306, 3337}, "Use a separate app port, normally 8011.")
    mysql_local.start()
    url = mysql_local.config_url(database)
    engine = create_engine(url, hide_parameters=True)
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql("SET TRANSACTION READ ONLY")
            dataset = connection.execute(text("SELECT status, `rows` FROM dataset_info WHERE id='shortvideo'")).first()
            require(dataset and dataset[0] == "ready" and dataset[1] > 0,
                    "The demo database is not populated; complete the guarded migration first.")
    finally:
        engine.dispose()
    existing = health(port)
    if existing and existing.get("database") == "mysql":
        require(existing.get("database_name") == database, "Stop the MySQL app profile before switching its database.")
    env = os.environ.copy()
    env["DATABASE_URL"] = url
    run_launcher("start", env, port)
    value = status()
    require(value["status"] == "running" and value["health"]["database_name"] == database, "MySQL app is not ready on the requested database.")
    if not no_browser:
        webbrowser.open(f"http://127.0.0.1:{port}")
    return value


def stop():
    run_launcher("stop")
    return {"status": "stopped", "profile": "mysql", "sqlite_profile_untouched": True}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("start", "stop", "status"), nargs="?", default="start")
    parser.add_argument("--database", choices=mysql_local.DATABASES[:2], default="pulselens_verify")
    parser.add_argument("--port", type=int, default=8011)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args(argv)
    try:
        value = start(args.database, args.port, args.no_browser) if args.action == "start" else stop() if args.action == "stop" else status()
        print(json.dumps(value, ensure_ascii=False, indent=2))
        return 0
    except Exception as error:
        # Database errors can include bound values; do not print their repr/URL.
        if isinstance(error, (RuntimeError, mysql_local.LocalMySQLError)):
            print(str(error), file=sys.stderr)
        else:
            print("MySQL demo action failed (" + type(error).__name__ + "); credentials were not printed.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
