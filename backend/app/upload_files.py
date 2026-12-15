"""The preview and legacy uploader share size limits and identifier handling."""
import tempfile

import pandas as pd
from fastapi import HTTPException

from .import_contracts import read_upload


async def upload_stream(file):
    if not file.filename or not file.filename.lower().endswith((".csv", ".parquet")):
        raise HTTPException(422, "请上传 UTF-8 CSV 或 Parquet 文件。")
    stream = tempfile.SpooledTemporaryFile(max_size=8 * 1024**2)
    try:
        while chunk := await file.read(1024**2):
            if stream.tell() + len(chunk) > 100 * 1024**2:
                raise HTTPException(413, "上传上限为 100 MiB；大文件请使用本地导入或 CLI。")
            stream.write(chunk)
        stream.seek(0)
        return stream
    except BaseException:
        stream.close()
        raise


def read_table(stream, filename, limit, identifiers=()):
    if not filename.lower().endswith(".parquet"):
        return read_upload(stream, limit, identifiers)
    try:
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise ValueError("请先安装 pyarrow 或改用 CSV。") from exc
    parquet = pq.ParquetFile(stream)
    if len(set(parquet.schema_arrow.names)) != len(parquet.schema_arrow.names):
        raise ValueError("表头字段重复，请保留唯一列名。")
    batches = parquet.iter_batches(batch_size=limit)
    first = next(batches, None)
    return first.to_pandas() if first is not None else pd.DataFrame()
