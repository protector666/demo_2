"""Bounded memory CSV and XLSX generation shared by the report endpoints."""
from contextlib import suppress
import json
import re

import pandas as pd
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import behavior_query, event_schema, storage
from .report_tables import as_table

BATCH_SIZE = 2048
MEDIA = {"csv": "text/csv; charset=utf-8",
         "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
CSV_META = ("dataset_version", "source", "start", "end", "week", "time", "category", "completion_threshold",
            "effective_view", "completion_rate", "click_rate", "sampling", "deduplication", "filter_scope",
            "precise_time", "source_quality_status", "upstream_verified", "exposure_policy", "query", "sort", "direction", "cohort")


def safe_cell(value):
    """Prevent spreadsheet formula execution, including leading whitespace."""
    if isinstance(value, str):
        value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", value)
        if value.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + value
    return value


# Direct SQL columns only. Event timestamps, source context and nested fields
# must go through the full normalization and capability checks below.
DIRECT_FIELDS = {"id", "dataset_id", "user_id", "video_id", "category", "period", "watch_time",
                 "duration", "watch_ratio", "title", "tags"}


def behavior_batches(result, dataset, direct=False):
    # Keep the same headers for empty results and across batch boundaries.
    schema = as_table([], "behaviors", dataset)
    found = False
    for chunk in result.partitions(BATCH_SIZE):
        found = True
        frame = pd.DataFrame.from_records(chunk, columns=list(result.keys()))
        if direct:
            yield frame
            continue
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
        for column in [*event_schema.JSON_FIELDS, "source_context", "ci95"]:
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
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return None if pd.isna(value) else safe_cell(value)


def append_table(sheet, frame, header=True, offset=0, units=None):
    if header and len(frame.columns):
        sheet.freeze_panes = "A2"
        sheet.sheet_view.showGridLines = False
        sheet.row_dimensions[1].height = 24
        cells = []
        for index, key in enumerate(frame.columns, 1):
            wide = key in {"description", "title", "value", "dataset_version", "protocol", "source", "key"}
            sheet.column_dimensions[get_column_letter(index)].width = max(len(key) + 4, 38 if wide else 17)
            cell = WriteOnlyCell(sheet, value=safe_cell(key))
            cell.font = Font(name="Microsoft YaHei", bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="2449A5")
            cell.alignment = Alignment(vertical="center")
            cells.append(cell)
        sheet.append(cells)
    value_col = frame.columns.get_loc("value") if "value" in frame else None
    for idx, row in enumerate(frame.itertuples(index=False, name=None)):
        cells = [excel_cell(value) for value in row]
        if value_col is not None and units is not None and units[idx] == "%" and cells[value_col] is not None:
            cell = WriteOnlyCell(sheet, value=cells[value_col])
            cell.number_format = "0.00%"
            cells[value_col] = cell
        sheet.append(cells)
    if len(frame.columns):
        sheet.auto_filter.ref = f"A1:{get_column_letter(len(frame.columns))}{offset + len(frame) + 1}"


def write(stream, fmt, batches, notes, overview=None):
    if fmt == "csv":
        return write_csv(stream, batches, notes)
    book = Workbook(write_only=True)
    try:
        sheet = book.create_sheet("数据")
        count = 0
        for i, frame in enumerate(batches):
            units = [item["unit"] for item in overview["kpis"]] if overview else None
            append_table(sheet, frame, header=i == 0, offset=count, units=units)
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
        append_table(metadata, pd.DataFrame(list(notes.items()), columns=["key", "value"]))
        book.save(stream)
        return count
    except BaseException:
        # Write-only sheets create temporary XML on the first append.
        # Workbook.close() alone does not discard it after a cancelled batch.
        for worksheet in book.worksheets:
            writer = getattr(worksheet, "_writer", None)
            if writer is None:
                continue
            with suppress(Exception):
                if not worksheet.closed:
                    worksheet.close()
            with suppress(OSError, ValueError, AttributeError):
                writer.cleanup()
        raise
    finally:
        book.close()
