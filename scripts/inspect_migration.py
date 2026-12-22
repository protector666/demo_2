"""Print the SQLite startup schema plan without initialization or data changes."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

from sqlalchemy import create_engine

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app import storage


def inspect_file(path):
    uri = path.resolve(strict=True).as_uri() + "?mode=ro"
    engine = create_engine("sqlite://", creator=lambda: sqlite3.connect(uri, uri=True))
    try:
        return storage.sqlite_schema_plan(engine)
    finally:
        engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    try:
        print(json.dumps(inspect_file(parser.parse_args().database), indent=2))
    except (OSError, ValueError) as error:
        parser.error(str(error))
