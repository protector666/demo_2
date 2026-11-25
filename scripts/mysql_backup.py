"""Back up the local MySQL demo, or restore into an empty recovery database."""
import argparse
import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app import database_transfer
import mysql_local


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    backup = commands.add_parser("backup", help="copy all seven tables into a new verified ZIP")
    backup.add_argument("--output", type=Path)
    restore = commands.add_parser("restore", help="restore verified bytes; a populated destination is always refused")
    restore.add_argument("input", type=Path)
    restore.add_argument("--sha256", required=True, help="trusted SHA256 printed when creating this backup")
    restore.add_argument("--target", choices=("pulselens_restored", "pulselens_rollback"), default="pulselens_rollback")
    args = parser.parse_args(argv)
    try:
        if args.action == "backup":
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
            output = args.output or ROOT / ".runtime/mysql-backups" / (stamp + ".zip")
            output = output.resolve()
            receipt_path = output.with_name(output.name + ".receipt.json")
            if receipt_path.exists():
                raise database_transfer.TransferError("Receipt already exists; choose a new backup name.")
            output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            receipt = database_transfer.backup(mysql_local.config_url("pulselens_verify"), output)
            with receipt_path.open("x", encoding="utf8") as stream:
                json.dump(receipt, stream, ensure_ascii=False, indent=2)
            result = {"status": "passed", "path": receipt["path"], "sha256": receipt["sha256"],
                      "receipt": str(receipt_path), "snapshot_sha256": receipt["source_snapshot"]["sha256"],
                      "scope": "Seven database tables only; retain CSV versions, models and research files separately."}
        else:
            receipt = database_transfer.restore(args.input, args.sha256.lower(),
                                                mysql_local.config_url(args.target), args.target)
            result = {"status": receipt["status"], "target_database": receipt["target_database"],
                      "rows": receipt["row_counts"], "snapshot_sha256": receipt["target_snapshot"]["sha256"]}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (database_transfer.TransferError, mysql_local.LocalMySQLError) as error:
        print(str(error), file=sys.stderr)
        return 1
    except Exception as error:
        print("MySQL backup action failed (" + type(error).__name__ + "); no credentials were printed.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
