"""Compare local analytical engines on identical, already normalized events."""
import argparse
import csv
import hashlib
import json
import multiprocessing
import os
from pathlib import Path
import sqlite3
import tempfile

from benchmark_scale import measure

FIELDS = "event_id,user_id,video_id,day,category,watch_time,duration,liked".split(",")
SQL = """SELECT category, count(*), sum(watch_time), sum(cast(watch_time * 10 >= duration * 9 as int)),
         count(liked), coalesce(sum(liked),0) FROM events
         WHERE day BETWEEN 3 AND 12 GROUP BY category ORDER BY category"""
BLOCK = 10000


def generate(path, rows):
    with path.open("w", encoding="ascii", newline="") as out:
        out.write(",".join(FIELDS) + "\n")
        for i in range(rows):
            like = "" if i % 7 == 0 else i % 2
            out.write(f"{i},{i % 10007},{i % 50021},{i % 14},{i % 23},{i % 37},30,{like}\n")


def fingerprint(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def sqlite(folder, source, output, stats):
    db = folder / "events.db"
    conn = sqlite3.connect(db)
    try:
        with measure(stats, "load", worker=os.getpid()), conn, source.open(encoding="ascii") as f:
            conn.execute("CREATE TABLE events (" + ",".join(key + " INTEGER" for key in FIELDS) + ")")
            reader = csv.reader(f)
            next(reader)
            conn.executemany("INSERT INTO events VALUES (?,?,?,?,?,?,?,nullif(?,''))", reader)
        with measure(stats, "query", worker=os.getpid()):
            result = conn.execute(SQL).fetchall()
        with measure(stats, "export", worker=os.getpid()), output.open("w", encoding="ascii", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(FIELDS)
            writer.writerows(conn.execute("SELECT * FROM events ORDER BY rowid"))
        stats["storage"] = db.stat().st_size
        return result
    finally:
        conn.close()


def arrow_query(path):
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    totals = {}
    for batch in pq.ParquetFile(path).iter_batches(batch_size=BLOCK, use_threads=False, columns=FIELDS[3:]):
        day = batch.column("day")
        data = batch.filter(pc.and_(pc.greater_equal(day, 3), pc.less_equal(day, 12)))
        seconds = data.column("watch_time")
        complete = pc.greater_equal(pc.multiply(seconds, 10), pc.multiply(data.column("duration"), 9))
        table = pa.Table.from_batches([data]).append_column("complete", complete.cast(pa.int64()))
        grouped = table.group_by("category", use_threads=False).aggregate([
            ("day", "count"), ("watch_time", "sum"), ("complete", "sum"), ("liked", "count"), ("liked", "sum")])
        for key, *values in zip(*(col.to_pylist() for col in grouped.columns)):
            bucket = totals.setdefault(key, [0] * len(values))
            for i, value in enumerate(values):
                bucket[i] += value or 0
    return [(key, *values) for key, values in sorted(totals.items())]


def parquet(folder, source, output, stats):
    import pyarrow as pa
    import pyarrow.csv as arrow_csv
    import pyarrow.parquet as pq

    path = folder / "events.parquet"
    schema = pa.schema([(name, pa.int64()) for name in FIELDS])
    with measure(stats, "load", worker=os.getpid()), pq.ParquetWriter(path, schema, compression="zstd") as writer:
        reader = arrow_csv.open_csv(source, read_options=arrow_csv.ReadOptions(block_size=256 * 1024),
                                    convert_options=arrow_csv.ConvertOptions(column_types=schema))
        for batch in reader:
            writer.write_batch(batch, row_group_size=BLOCK)
    stats["storage"] = path.stat().st_size
    # Resolve the optional pandas bridge before timing aggregation.
    pa.array([1])
    with measure(stats, "query", worker=os.getpid()):
        result = arrow_query(path)
    with measure(stats, "export", worker=os.getpid()), output.open("wb") as f:
        f.write((",".join(FIELDS) + "\n").encode())
        with arrow_csv.CSVWriter(f, schema, write_options=arrow_csv.WriteOptions(include_header=False)) as writer:
            for batch in pq.ParquetFile(path).iter_batches(batch_size=BLOCK, use_threads=False):
                writer.write_batch(batch)
    return result


def duck(folder, source, output, stats):
    import duckdb

    path = folder / "events.parquet"
    stats["storage"] = path.stat().st_size
    with duckdb.connect(config={"threads": 1, "memory_limit": "256MB"}) as conn:
        conn.read_parquet(str(path)).create_view("events")
        with measure(stats, "query", worker=os.getpid()):
            result = conn.execute(SQL).fetchall()
        with measure(stats, "export", worker=os.getpid()):
            conn.table("events").write_csv(str(output), header=True)
    return result


def worker(folder, name):
    source = folder / "source.csv"
    output = folder / (name + ".csv")
    stats = {}
    stats["groups"] = {"sqlite": sqlite, "arrow": parquet, "duckdb": duck}[name](folder, source, output, stats)
    stats["sha256"] = fingerprint(output)
    (folder / (name + ".json")).write_text(json.dumps(stats), encoding="utf-8")


def run(rows):
    if not 1000 <= rows <= 5000000:
        raise ValueError("Expected 1000..5000000 rows")
    results = {}
    with tempfile.TemporaryDirectory(prefix="pulse-engines-") as tmp:
        folder = Path(tmp)
        source = folder / "source.csv"
        generate(source, rows)
        expected = fingerprint(source)
        for name in ("sqlite", "arrow", "duckdb"):
            print(rows, name, flush=True)
            process = multiprocessing.get_context("spawn").Process(target=worker, args=(folder, name))
            process.start()
            process.join()
            if process.exitcode:
                raise RuntimeError(f"{name} failed")
            stats = json.loads((folder / (name + ".json")).read_bytes())
            results[name] = stats
            if stats["groups"] != results["sqlite"]["groups"] or stats["sha256"] != expected:
                raise ValueError(f"{name} aggregate or CSV differs from reference")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, nargs="+", default=[500000, 1000000, 5000000])
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a new output file")
    result = {rows: run(rows) for rows in args.rows}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(result, out, indent=2)
