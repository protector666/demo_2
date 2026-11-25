import math

import pytest
from sqlalchemy import Float, JSON, bindparam, create_engine, select
from sqlalchemy.dialects import mysql

from app import mysql_json, storage


def sql(statement):
    return str(statement.compile(dialect=mysql.dialect()))


def test_nested_json_expression_preserves_types_and_never_inlines_untrusted_text():
    value = {"float": 0.004832451582435116, "enabled": True, "missing": None,
             "nested": [False, {"ratio": 0.0031484925946969698}], "title": "'); DROP TABLE x; -- 😀"}
    expression = mysql_json.expression(value)
    compiled = expression.compile(dialect=mysql.dialect())
    assert "JSON_OBJECT" in str(compiled) and "JSON_ARRAY" in str(compiled)
    assert "AS JSON" in str(compiled)
    assert any(isinstance(bind.type, Float) and bind.value == value["float"] for bind in compiled.binds.values())
    assert value["title"] not in str(compiled)
    assert value["title"] in compiled.params.values()
    assert "true" in compiled.params.values() and "false" in compiled.params.values() and "null" in compiled.params.values()
    assert value["float"] in compiled.params.values()


def test_parameter_batch_and_inline_update_use_native_json_without_losing_other_bindings():
    rows = [{"id": "a", "metrics": {"score": 0.004832451582435116}},
            {"id": "b", "metrics": {"score": 0.0031484925946969698}}]
    statement, multiple, params = mysql_json.before_execute(None, storage.experiments.insert(), rows, {}, {})
    assert not multiple and not params and "JSON_OBJECT" in sql(statement)
    compiled = statement.compile(dialect=mysql.dialect())
    assert "a" in compiled.params.values() and "b" in compiled.params.values()
    update = storage.experiments.update().where(storage.experiments.c.id == "a").values(metrics={"score": 0.004832451582435116})
    statement, _, _ = mysql_json.before_execute(None, update, (), {}, {})
    compiled = statement.compile(dialect=mysql.dialect())
    assert "WHERE" in str(compiled) and "JSON_OBJECT" in str(compiled) and "a" in compiled.params.values()


def test_runtime_json_binding_is_replaced_but_scalar_columns_remain_bound():
    original = storage.experiments.insert()
    payload = {"id": "safe-id", "name": "same", "metrics": {"v": 0.004832451582435116}}
    statement, _, params = mysql_json.before_execute(None, original, (), payload, {})
    assert params == {"id": "safe-id", "name": "same"}
    assert "JSON_OBJECT" in sql(statement.values(**params))


def test_non_float_json_sql_null_and_read_statements_are_left_alone():
    original = storage.experiments.insert()
    payload = {"id": "a", "metrics": {"known": True, "list": [1, "测试"]}}
    statement, multiple, params = mysql_json.before_execute(None, original, (), payload, {})
    assert statement is original and params is payload
    query = select(storage.experiments)
    assert mysql_json.before_execute(None, query, (), {}, {})[0] is query


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
def test_nonfinite_json_numbers_fail_before_sql(value):
    with pytest.raises(ValueError):
        mysql_json.expression({"bad": value})


def test_sqlite_registration_is_noop_and_keeps_original_json_semantics(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'json.sqlite'}")
    assert mysql_json.configure(engine) is engine
    storage.metadata.create_all(engine)
    value = {"v": 0.004832451582435116, "enabled": True, "missing": None, "text": "中文😀"}
    try:
        with engine.begin() as connection:
            connection.execute(storage.experiments.insert().values(id="x", metrics=value))
        with engine.connect() as connection:
            assert connection.execute(select(storage.experiments.c.metrics)).scalar_one() == value
    finally:
        engine.dispose()


def test_unsupported_named_json_bind_and_inline_multi_values_fail_closed():
    value = {"score": 0.004832451582435116}
    named = storage.experiments.insert().values(id="x", metrics=bindparam("payload", type_=JSON))
    with pytest.raises(ValueError, match="binding shape"):
        mysql_json.before_execute(None, named, (), {"payload": value}, {})
    inline_batch = storage.experiments.insert().values([{"id": "x", "metrics": value}, {"id": "y", "metrics": value}])
    with pytest.raises(ValueError, match="binding shape"):
        mysql_json.before_execute(None, inline_batch, (), {}, {})
