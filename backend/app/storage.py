"""Small transactional store, compatible with SQLite and MySQL."""
import os
from pathlib import Path

import pandas as pd
from sqlalchemy import (Boolean, Column, Float, Index, Integer, JSON, MetaData,
                        String, Table, Text, create_engine, event, inspect, select, text, update)
from sqlalchemy.dialects.mysql import DOUBLE
from . import mysql_json

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
DATA.mkdir(exist_ok=True)
KUAIRAND_DATASET_ID = "kuairand_pure"
DATASET_IDS = ("shortvideo", "vk_lsvd", KUAIRAND_DATASET_ID)
metadata = MetaData()
# SQLite's existing FLOAT/REAL storage is binary64. MySQL FLOAT is binary32,
# which would round epoch timestamps by up to 64 seconds in this dataset.
PRECISE_FLOAT = Float().with_variant(DOUBLE(asdecimal=False), "mysql")
datasets = Table("dataset_info", metadata,
    Column("id", String(40), primary_key=True), Column("name", String(150)),
    Column("status", String(30)), Column("source", Text), Column("rows", Integer),
    Column("users", Integer), Column("items", Integer), Column("version", String(80)),
    Column("time_granularity", String(20)), Column("capabilities", JSON),
    Column("quality", JSON), Column("description", Text))
behaviors = Table("behavior_log", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("dataset_id", String(40), nullable=False),
    Column("user_id", String(150)), Column("video_id", String(150)),
    Column("category", String(150)), Column("watch_time", PRECISE_FLOAT),
    Column("duration", PRECISE_FLOAT), Column("watch_ratio", PRECISE_FLOAT),
    Column("liked", Boolean), Column("commented", Boolean), Column("shared", Boolean),
    Column("period", String(20)), Column("event_time", PRECISE_FLOAT),
    Column("title", Text), Column("tags", Text),
    Column("author_id", String(150)), Column("author_fans_count", PRECISE_FLOAT),
    Column("followed", Boolean), Column("collected", Boolean), Column("disliked", Boolean),
    Column("category_ids", JSON), Column("category_paths", JSON), Column("root_ids", JSON),
    Column("known_fields", JSON), Column("quality_flags", JSON),
    Column("source_row_ids", JSON), Column("gender", String(40)), Column("age", PRECISE_FLOAT),
    Column("raw_p_date", String(40)), Column("raw_p_hour", PRECISE_FLOAT),
    Column("raw_click", String(40)),
    Column("mod_price", PRECISE_FLOAT), Column("fre_city", String(150)),
    Column("fre_community_type", String(150)), Column("fre_city_level", String(150)))
Index("ix_behavior_source_time", behaviors.c.dataset_id, behaviors.c.period)
Index("ix_behavior_source_user", behaviors.c.dataset_id, behaviors.c.user_id)
Index("ix_behavior_source_category", behaviors.c.dataset_id, behaviors.c.category)
experiments = Table("model_experiment", metadata,
    Column("id", String(50), primary_key=True), Column("dataset_id", String(40)),
    Column("name", String(150)), Column("algorithm", String(50)),
    Column("status", String(30)), Column("config", JSON), Column("metrics", JSON),
    Column("created_at", String(40)), Column("duration_seconds", PRECISE_FLOAT),
    Column("protocol", Text), Column("logs", JSON))
reports = Table("report_record", metadata,
    Column("id", String(50), primary_key=True), Column("name", String(150)),
    Column("kind", String(40)), Column("dataset_id", String(40)),
    Column("created_at", String(40)), Column("row_count", Integer))
versions = Table("dataset_version", metadata,
    Column("dataset_id", String(40), primary_key=True), Column("version", String(80), primary_key=True),
    Column("created_at", String(40)), Column("rows", Integer), Column("users", Integer),
    Column("items", Integer), Column("source", Text), Column("manifest", JSON))
experiment_jobs = Table("experiment_job", metadata,
    Column("id", String(50), primary_key=True), Column("dataset_id", String(40)),
    Column("dataset_version", String(80)), Column("algorithm", String(50)),
    Column("status", String(30)), Column("config", JSON), Column("created_at", String(40)),
    Column("started_at", String(40)), Column("finished_at", String(40)),
    Column("experiment_id", String(50)), Column("cancel_requested", Boolean),
    Column("error", Text), Column("logs", JSON))
studies = Table("research_study", metadata,
    Column("id", String(50), primary_key=True), Column("dataset_id", String(40)),
    Column("dataset_version", String(80)), Column("protocol_fingerprint", String(80)),
    Column("created_at", String(40)), Column("manifest_sha256", String(64)), Column("summary", JSON))


def sqlite_schema_plan(engine):
    """Describe additive steps and reject incompatible existing tables before any DDL."""
    inspector = inspect(engine)
    existing = set(inspector.get_table_names())
    missing_tables, fields, indexes = [], [], []
    for table in metadata.sorted_tables:
        if table.name not in existing:
            missing_tables.append(table.name)
            continue
        pk = inspector.get_pk_constraint(table.name)["constrained_columns"]
        if pk != list(table.primary_key.columns.keys()):
            raise ValueError(f"{table.name} 主键与项目定义不符，未执行迁移。")
        columns = {column["name"] for column in inspector.get_columns(table.name)}
        missing = [c.name for c in table.columns if c.name not in columns]
        if missing:
            if table is not behaviors or {"dataset_id", "user_id", "video_id", "period", "watch_time"} & set(missing):
                raise ValueError(f"{table.name} 缺少必要字段，未执行迁移。")
            fields.extend(missing)
        present = {index["name"]: index for index in inspector.get_indexes(table.name)}
        for index in sorted(table.indexes, key=lambda idx: idx.name):
            actual = present.get(index.name)
            if not actual:
                indexes.append(index.name)
            elif actual["column_names"] != list(index.columns.keys()) or bool(actual["unique"]) != index.unique:
                raise ValueError(f"{index.name} 索引定义不符，未执行迁移。")
    return dict(create_tables=missing_tables, add_behavior_columns=fields, create_indexes=indexes)


def migrate_behavior_columns(engine):
    """Add nullable fields without rebuilding or deleting an existing table."""
    existing = {column["name"] for column in inspect(engine).get_columns(behaviors.name)}
    preparer = engine.dialect.identifier_preparer
    with engine.begin() as conn:
        for column in behaviors.columns:
            if column.name not in existing:
                definition = column.type.compile(dialect=engine.dialect)
                conn.execute(text(f"ALTER TABLE {preparer.quote(behaviors.name)} ADD COLUMN {preparer.quote(column.name)} {definition} NULL"))


def validate_mysql_schema(bind):
    """Inspect real MySQL tables before seeding or copying application data.

    Accepts an Engine or Connection. It never alters existing numeric types:
    widening an already-rounded FLOAT cannot recover the original values.
    Transfer callers must separately require empty, dedicated target tables.
    """
    if bind.dialect.name != "mysql":
        return {"status": "not_applicable", "dialect": bind.dialect.name}
    inspector = inspect(bind)
    available = set(inspector.get_table_names())
    problems, evidence = [], {}
    for table in metadata.sorted_tables:
        if table.name not in available:
            problems.append(f"缺少表 {table.name}")
            continue
        actual = {column["name"]: column for column in inspector.get_columns(table.name)}
        options = inspector.get_table_options(table.name)
        engine = str(options.get("mysql_engine", "")).lower()
        charset = str(options.get("mysql_default charset", options.get("mysql_charset", ""))).lower()
        collation = str(options.get("mysql_collate", ""))
        if not charset and collation.lower().startswith("utf8mb4_"):
            charset = "utf8mb4"
        if engine != "innodb":
            problems.append(f"{table.name} 必须使用 InnoDB")
        if charset != "utf8mb4":
            problems.append(f"{table.name} 必须使用 utf8mb4")
        numeric, json_columns = [], []
        for column in table.columns:
            reflected = actual.get(column.name)
            if reflected is None:
                problems.append(f"缺少列 {table.name}.{column.name}")
            elif isinstance(column.type, Float):
                if not isinstance(reflected["type"], DOUBLE):
                    problems.append(f"{table.name}.{column.name} 必须为 DOUBLE，不能使用 FLOAT")
                numeric.append(column.name)
            elif isinstance(column.type, JSON):
                if not isinstance(reflected["type"], JSON):
                    problems.append(f"{table.name}.{column.name} 必须为原生 JSON")
                json_columns.append(column.name)
        evidence[table.name] = {"engine": engine, "charset": charset,
            "collation": collation, "double_columns": numeric, "json_columns": json_columns}
    if problems:
        raise ValueError("MySQL存储结构不兼容：" + "；".join(problems) +
            "。若已有FLOAT数据，请从原快照迁移到新DOUBLE表；仅修改列类型不能恢复已丢失的精度。")
    return {"status": "passed", "dialect": "mysql", "tables": evidence,
        "extra_tables": sorted(available - set(metadata.tables))}


def make_engine(url=None):
    url = url or os.getenv("DATABASE_URL", "").strip() or f"sqlite:///{DATA / 'pulselens.db'}"
    args = {"check_same_thread": False, "timeout": 30} if url.startswith("sqlite") else {}
    engine = create_engine(url, connect_args=args, pool_pre_ping=True, hide_parameters=True)
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def enable_mapped_reads(connection, _):
            # Connection-local upper bound. SQLite can ignore it on unsupported builds.
            connection.execute("PRAGMA mmap_size=268435456").close()
    mysql_json.configure(engine)
    try:
        plan = sqlite_schema_plan(engine) if engine.dialect.name == "sqlite" else None
        metadata.create_all(engine)
        migrate_behavior_columns(engine)
        if plan and plan["create_indexes"]:
            # SQLAlchemy create_all skips indexes on a table that already existed.
            for table in metadata.sorted_tables:
                for index in table.indexes:
                    if index.name in plan["create_indexes"]:
                        index.create(engine, checkfirst=True)
        validate_mysql_schema(engine)
    except Exception:
        engine.dispose()
        raise
    with engine.begin() as conn:
        known = set(conn.execute(select(datasets.c.id)).scalars())
        for key, name, description in [
            ("shortvideo", "清华 ShortVideo", "本地用户行为日志，按曝光事件去除标签展开重复。"),
            ("vk_lsvd", "VK-LSVD", "尚未导入。需上传已关联视频时长的行为 CSV；不虚构统计。"),
            (KUAIRAND_DATASET_ID, "快手 KuaiRand-Pure", "快手候选视频池的观看、互动、文案与内容分类。"),
        ]:
            if key not in known:
                conn.execute(datasets.insert().values(id=key, name=name, status="unavailable",
                    source="未导入", rows=0, users=0, items=0, version="—",
                    time_granularity="week" if key == "vk_lsvd" else "day",
                    capabilities={}, quality={}, description=description))
        # Earlier samples remain available, but truncating a title never
        # validated its record boundaries. Do not present those rows as verified.
        for row in conn.execute(select(datasets)).mappings().all():
            quality = dict(row["quality"] or {})
            if row["rows"] and "source_quality" not in quality:
                quality["source_quality"] = {"status": "legacy_unverified", "label": "旧样本待源文件校验",
                    "detail": "此版本形成于源文件结构检查之前，保留用于功能演示。",
                    "upstream_verified": False, "warnings": ["旧版本未隔离异常标题与记录边界污染。"]}
                conn.execute(update(datasets).where(datasets.c.id == row["id"]).values(quality=quality))
    return engine


def get_dataset(engine, dataset_id):
    with engine.connect() as conn:
        row = conn.execute(select(datasets).where(datasets.c.id == dataset_id)).mappings().first()
    return dict(row) if row else None


def saved_experiments(dataset_id):
    """Keep preview and exported rows in the same deterministic order."""
    c = experiments.c
    return select(experiments).where(c.dataset_id == dataset_id).order_by(c.created_at.desc(), c.id.desc())


def read_behaviors(engine, dataset_id, start=None, end=None, category=None, week=None, exposure_policy=None, *, page=None, projection=None, **options):
    from . import behavior_query
    stmt = behavior_query.statement(engine, dataset_id, start, end, category, week, exposure_policy, **options)
    if projection:
        return behavior_query.summary(engine, stmt, projection)
    if page is not None:
        return behavior_query.page(engine, stmt, *page)
    with engine.connect() as conn:
        return normalize_behaviors(pd.read_sql(stmt, conn))


def normalize_behaviors(frame):
    for name in ["category_ids", "category_paths", "root_ids", "quality_flags", "source_row_ids"]:
        frame[name] = frame[name].map(lambda value: value if isinstance(value, list) else [])
    frame["known_fields"] = frame["known_fields"].map(lambda value: value if isinstance(value, dict) else {})
    from .event_schema import defaults
    return defaults(frame)
