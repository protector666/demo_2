"""Command-line database transfer. Connection URLs come only from environment."""
import argparse
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app import database_transfer as transfer


def environment_url(name):
    if not re.fullmatch(r"[A-Z][A-Z0-9_]*", name) or not os.environ.get(name):
        raise transfer.TransferError("Set the requested database URL environment variable first.")
    return os.environ[name]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("backup", "digest", "migrate"):
        command = commands.add_parser(name)
        command.add_argument("--source-env", default="PULSELENS_SOURCE_URL")
        if name != "digest":
            command.add_argument("--output", type=Path, required=True)
        if name == "migrate":
            command.add_argument("--target-env", default="PULSELENS_TARGET_URL")
            command.add_argument("--database", required=True)
    restore = commands.add_parser("restore")
    restore.add_argument("--input", type=Path, required=True)
    restore.add_argument("--expected-sha256", required=True)
    restore.add_argument("--target-env", default="PULSELENS_TARGET_URL")
    restore.add_argument("--database", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "digest":
            result = transfer.snapshot_digest(environment_url(args.source_env))
        elif args.command == "backup":
            result = transfer.backup(environment_url(args.source_env), args.output)
        elif args.command == "restore":
            result = transfer.restore(args.input, args.expected_sha256, environment_url(args.target_env), args.database)
        else:
            target = environment_url(args.target_env)
            receipt = transfer.backup(environment_url(args.source_env), args.output)
            result = {"backup": receipt, "restore": transfer.restore(args.output, receipt["sha256"], target, args.database)}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except transfer.TransferError as error:
        print(str(error), file=sys.stderr)
        return 1
    except Exception as error:
        # Driver errors may contain URLs, credentials or bound row contents.
        print("Database transfer failed (" + type(error).__name__ + ").", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
