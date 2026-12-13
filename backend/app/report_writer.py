"""Bounded memory CSV and XLSX generation shared by the report endpoints."""
import json
import re

import pandas as pd
from openpyxl import Workbook

from . import behavior_query, event_schema, storage
from .report_tables import as_table

BATCH_SIZE = 2048
MEDIA = {"csv": "text/csv; charset=utf-8",
         "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
CSV_META = ("dataset_version", "source", "start", "end", "week", "time", "category", "completion_threshold",
            "effective_view", "completion_rate", "click_rate", "sampling", "deduplication", "filter_scope",
            "precise_time", "source_quality_status", "upstream_verified", "exposure_policy", "query", "sort", "direction")


def safe_cell(value):
    """Prevent spreadsheet formula execution, including leading whitespace."""
    if isinstance(value, str):
        value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", value)
        if value.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + value
    return value


def behavior_batches(result, dataset):
    # Keep the same headers for empty results and across batch boundaries.
    schema = as_table([], "behaviors", dataset)
    found = False
    for chunk in result.partitions(BATCH_SIZE):
        found = True
        frame = pd.DataFrame.from_records(chunk, columns=list(result.keys()))
        rows = behavior_query.records(storage.normalize_behaviors(frame), dataset)
        table = pd.DataFrame(rows, columns=schema.columns)
        if "source_context" in table:
            table["source_context"] = table.source_context.map(lambda v: v if isinstance(v, dict) else None)
        yield table
    if not found:
        yield schema


def write_csv(stream, batches, notes):
    stream.write(b"\xef\xbb\xbf")
    count = 0
    for i, frame in enumerate(batches):
        table = frame.map(safe_cell)
        for column in [*event_schema.JSON_FIELDS, "source_context"]:
            if column in table:
                table[column] = table[column].map(lambda value: json.dumps(value, ensure_ascii=False, sort_keys=True))
        for key in CSV_META:
            if key in notes:
                table[f"meta_{key}"] = safe_cell(notes[key])
        table.to_csv(stream, index=False, header=i == 0, encoding="utf-8")
        count += len(table)
    return count


def excel_cell(value):
    if isinstance(value, (dict, list, tuple)):
        return str(value)
    return None if pd.isna(value) else safe_cell(value)


def append_table(sheet, frame, header=True):
    if header and len(frame.columns):
        sheet.append(list(frame.columns))
    for row in frame.itertuples(index=False, name=None):
        sheet.append([excel_cell(value) for value in row])


def write(stream, fmt, batches, notes, overview=None):
    if fmt == "csv":
        return write_csv(stream, batches, notes)
    book = Workbook(write_only=True)
    try:
        sheet = book.create_sheet("数据")
        count = 0
        for i, frame in enumerate(batches):
            append_table(sheet, frame, header=i == 0)
            count += len(frame)
        if overview is not None:
            append_table(book.create_sheet("分类表现"), pd.DataFrame(overview["categories"]))
            append_table(book.create_sheet("时间趋势"), pd.DataFrame(overview["trend"]))
            if "exposure_comparison" in overview:
                append_table(book.create_sheet("曝光方式"), pd.DataFrame(overview["exposure_comparison"]))
                columns = ["period", "exposure_policy", "views", "users", "effective_rate", "avg_watch_time",
                           "completion_rate", "completion_denominator", "like_rate", "like_denominator"]
                append_table(book.create_sheet("逐日曝光"), pd.DataFrame(overview["exposure_daily"], columns=columns))
        else:
            notes["rows"] = count
        metadata = book.create_sheet("口径与来源")
        metadata.append(["key", "value"])
        for key, value in notes.items():
            metadata.append([key, excel_cell(value)])
        book.save(stream)
        return count
    finally:
        book.close()
