"""MySQL schema/precision guards without a live database or credentials."""
import struct
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from sqlalchemy import Column, Float, JSON, Text, select
from sqlalchemy.dialects import mysql, sqlite
from sqlalchemy.schema import CreateColumn, CreateTable

from app import storage


def fake_inspector(*, types=None, options=None, missing_table=None, missing_column=None):
    types, options = types or {}, options or {}

    class Inspector:
        def get_table_names(self):
            return [name for name in storage.metadata.tables if name != missing_table]

        def get_columns(self, table_name):
            return [{"name": column.name,
                     "type": types.get((table_name, column.name), column.type.dialect_impl(mysql.dialect()))}
                    for column in storage.metadata.tables[table_name].columns
                    if (table_name, column.name) != missing_column]

        def get_table_options(self, table_name):
            return {"mysql_engine": "InnoDB", "mysql_default charset": "utf8mb4",
                    "mysql_collate": "utf8mb4_0900_bin", **options}

    return Inspector()


def test_mysql_ddl_uses_double_for_every_original_float_without_changing_sqlite_ddl():
    count = 0
    for table in storage.metadata.tables.values():
        for column in table.columns:
            if not isinstance(column.type, Float):
                continue
            count += 1
            expected_sqlite = str(CreateColumn(Column(column.name, Float, nullable=column.nullable)).compile(dialect=sqlite.dialect()))
            actual_sqlite = str(CreateColumn(column).compile(dialect=sqlite.dialect()))
            actual_mysql = str(CreateColumn(column).compile(dialect=mysql.dialect()))
            assert actual_sqlite == expected_sqlite
            assert " DOUBLE" in actual_mysql and " FLOAT" not in actual_mysql
    assert count == 9
    assert "event_time DOUBLE" in str(CreateTable(storage.behaviors).compile(dialect=mysql.dialect()))


def test_sqlite_keeps_binary64_epoch_ratios_json_and_existing_values(tmp_path):
    engine = storage.make_engine(f"sqlite:///{tmp_path / 'precision.sqlite'}")
    try:
        values = {"dataset_id": "shortvideo", "user_id": "u", "video_id": "v",
                  "event_time": 1663300001.125, "watch_time": 3.0000000000000004,
                  "duration": 57.213500000000004, "watch_ratio": 0.8999999999999999,
                  "category_paths": [["科学", "测试😀"]], "known_fields": {"liked": True}}
        with engine.begin() as connection:
            connection.execute(storage.behaviors.insert(), values)
        with engine.connect() as connection:
            actual = dict(connection.execute(select(storage.behaviors)).mappings().one())
        for name, value in values.items():
            assert actual[name] == value
        # The previous MySQL FLOAT schema cannot represent the exact timestamp.
        assert struct.unpack("f", struct.pack("f", values["event_time"]))[0] != values["event_time"]
        with engine.connect() as connection:
            assert dict(connection.execute(select(storage.behaviors)).mappings().one()) == actual
    finally:
        engine.dispose()


def test_mysql_validator_checks_real_reflected_types_and_returns_evidence(monkeypatch):
    bind = SimpleNamespace(dialect=mysql.dialect())
    monkeypatch.setattr(storage, "inspect", lambda actual: fake_inspector())
    result = storage.validate_mysql_schema(bind)
    assert result["status"] == "passed" and len(result["tables"]) == 7
    assert result["tables"]["behavior_log"]["double_columns"] == [
        "watch_time", "duration", "watch_ratio", "event_time", "author_fans_count", "age", "raw_p_hour", "mod_price"]
    assert "known_fields" in result["tables"]["behavior_log"]["json_columns"]
    assert result["extra_tables"] == []


@pytest.mark.parametrize("column", ["event_time", "watch_ratio", "duration"])
def test_mysql_validator_rejects_existing_float_without_widening_or_reseeding(monkeypatch, column):
    bind = SimpleNamespace(dialect=mysql.dialect())
    inspector = fake_inspector(types={("behavior_log", column): mysql.FLOAT()})
    monkeypatch.setattr(storage, "inspect", lambda actual: inspector)
    with pytest.raises(ValueError, match=f"behavior_log.{column}.*DOUBLE") as error:
        storage.validate_mysql_schema(bind)
    assert "仅修改列类型不能恢复" in str(error.value)


@pytest.mark.parametrize("mutant, message", [
    ({"types": {("behavior_log", "known_fields"): Text()}}, "原生 JSON"),
    ({"options": {"mysql_engine": "MyISAM"}}, "InnoDB"),
    ({"options": {"mysql_default charset": "utf8"}}, "utf8mb4"),
    ({"missing_table": "research_study"}, "缺少表 research_study"),
    ({"missing_column": ("behavior_log", "source_row_ids")}, "缺少列 behavior_log.source_row_ids"),
])
def test_mysql_validator_rejects_nontransactional_or_incomplete_schema(monkeypatch, mutant, message):
    monkeypatch.setattr(storage, "inspect", lambda actual: fake_inspector(**mutant))
    with pytest.raises(ValueError, match=message):
        storage.validate_mysql_schema(SimpleNamespace(dialect=mysql.dialect()))


def test_mysql_validator_accepts_engine_or_connection_and_collation_charset_fallback(monkeypatch):
    inspector = fake_inspector(options={"mysql_default charset": ""})
    seen = []
    monkeypatch.setattr(storage, "inspect", lambda actual: seen.append(actual) or inspector)
    engine, connection = SimpleNamespace(dialect=mysql.dialect()), SimpleNamespace(dialect=mysql.dialect())
    assert storage.validate_mysql_schema(engine)["status"] == "passed"
    assert storage.validate_mysql_schema(connection)["status"] == "passed"
    assert seen == [engine, connection]


def test_sqlite_validator_is_side_effect_free(monkeypatch):
    def unexpected(bind):
        raise AssertionError("SQLite does not need MySQL reflection")
    monkeypatch.setattr(storage, "inspect", unexpected)
    assert storage.validate_mysql_schema(SimpleNamespace(dialect=sqlite.dialect())) == {
        "status": "not_applicable", "dialect": "sqlite"}


def test_make_engine_rejects_bad_mysql_schema_before_seed_and_disposes(monkeypatch):
    engine = SimpleNamespace(dialect=mysql.dialect(), begin=Mock(), dispose=Mock())
    monkeypatch.setattr(storage, "create_engine", lambda *args, **kwargs: engine)
    monkeypatch.setattr(storage.mysql_json, "configure", lambda actual: actual)
    monkeypatch.setattr(storage.metadata, "create_all", Mock())
    monkeypatch.setattr(storage, "migrate_behavior_columns", Mock())
    monkeypatch.setattr(storage, "validate_mysql_schema", Mock(side_effect=ValueError("bad schema")))
    with pytest.raises(ValueError, match="bad schema"):
        storage.make_engine("mysql+pymysql://fixture.invalid/pulselens_test")
    engine.begin.assert_not_called()
    engine.dispose.assert_called_once()
