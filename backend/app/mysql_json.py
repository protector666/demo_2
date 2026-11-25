"""Preserve binary64 JSON numbers in application-owned MySQL DML.

MySQL's JSON text number parser can move a Python round-trip decimal by one
ULP. JSON_OBJECT/JSON_ARRAY with SQL DOUBLE arguments bypass that parser.
The read representation remains ordinary native JSON, including numeric types.
"""
import json
import math

from sqlalchemy import JSON, Float, String, bindparam, cast, event, func, literal
from sqlalchemy.dialects.mysql import DOUBLE
from sqlalchemy.sql.dml import Insert, Update


def contains_float(value):
    if isinstance(value, float):
        return True
    if isinstance(value, dict):
        return any(contains_float(item) for item in value.values())
    if isinstance(value, (list, tuple)):
        return any(contains_float(item) for item in value)
    return False


def _expression(value):
    if isinstance(value, dict):
        arguments = []
        for key, item in value.items():
            arguments.extend((literal(key, String()), _expression(item)))
        return func.JSON_OBJECT(*arguments)
    if isinstance(value, list):
        return func.JSON_ARRAY(*(_expression(item) for item in value))
    if value is None or type(value) is bool:
        # SQL boolean arguments would become JSON integer 0/1. Parsing these
        # exact, non-numeric JSON constants preserves native boolean/null types.
        return cast(literal(json.dumps(value), String()), JSON())
    if type(value) is float:
        if not math.isfinite(value):
            raise ValueError("JSON contains a non-finite number.")
        return literal(value, DOUBLE(asdecimal=False))
    return literal(value)


def expression(value):
    # Match the standard JSON serializer's key/tuple conversion and validation.
    value = json.loads(json.dumps(value, ensure_ascii=False, allow_nan=False))
    return _expression(value)


def checked(statement, multiparams, params):
    """Reject unsupported JSON binding shapes instead of silently rounding."""
    runtime_columns = {key: bindparam(key, type_=statement.table.c[key].type)
                       for key in params if key in statement.table.c}
    probe = statement.values(runtime_columns) if runtime_columns else statement
    bindings = probe.compile().binds
    mappings = list(multiparams) if multiparams else [params]
    for name, bind in bindings.items():
        if not isinstance(bind.type, JSON):
            continue
        for mapping in mappings:
            value = mapping.get(name, mapping.get(bind.key, bind.value)) if isinstance(mapping, dict) else bind.value
            if contains_float(value):
                raise ValueError("Float-bearing JSON binding shape is unsupported; use direct column mappings.")
    return statement, multiparams, params


def before_execute(connection, statement, multiparams, params, execution_options):
    if not isinstance(statement, (Insert, Update)):
        return statement, multiparams, params
    json_columns = {column.name for column in statement.table.columns if isinstance(column.type, JSON)}
    if not json_columns:
        return statement, multiparams, params
    embedded = statement.compile().params
    if multiparams:
        # The application and transfer module execute mappings, not positional
        # tuples or from-select DML. Expand only batches with float-bearing JSON.
        if not all(isinstance(row, dict) for row in multiparams):
            return checked(statement, multiparams, params)
        rows = [{**embedded, **row} for row in multiparams]
        if not any(contains_float(row.get(name)) for row in rows for name in json_columns):
            return checked(statement, multiparams, params)
        if isinstance(statement, Update):
            raise ValueError("Float-bearing JSON updates must use individual mappings.")
        for row in rows:
            for name in json_columns:
                if contains_float(row.get(name)):
                    row[name] = expression(row[name])
        return checked(statement.values(rows), (), {})
    values = {**embedded, **params}
    replacements = {name: expression(values[name]) for name in json_columns
                    if name in values and contains_float(values[name])}
    if not replacements:
        return checked(statement, multiparams, params)
    # Runtime bindings would otherwise override the expression added to .values.
    remaining = {key: value for key, value in params.items() if key not in replacements}
    return checked(statement.values(replacements), (), remaining)


def configure(engine):
    if engine.dialect.name == "mysql" and not event.contains(engine, "before_execute", before_execute):
        event.listen(engine, "before_execute", before_execute, retval=True)
    return engine
