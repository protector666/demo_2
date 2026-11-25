"""One bounded content fit with immutable, source-frozen evidence; no SQL writes."""
import hashlib
import html
import io
import json
import os
import platform
import re
import sqlite3
import zipfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import scipy
from scipy import sparse

from . import artifact_paths, content_model, content_protocol, evaluation, pipeline, storage

SCHEMA = "content-benchmark-v1"
SOURCE_BYTES = Path(__file__).read_bytes()
EXECUTED = {"content_benchmark.py": SOURCE_BYTES, "content_model.py": content_model.SOURCE_BYTES,
    "content_protocol.py": content_protocol.SOURCE_BYTES, "evaluation.py": Path(evaluation.__file__).read_bytes(),
    "pipeline.py": Path(pipeline.__file__).read_bytes()}


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False).encode("utf-8")


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def root():
    return Path(os.getenv("PULSELENS_CONTENT_ROOT", str(storage.DATA / "content-benchmarks")))


def report(manifest):
    def pct(value):
        return "未定义" if value is None else f"{value * 100:.4f}%"
    tables = ""
    for name, label in (("warm", "原暖用户协议"), ("low_history", "独立低历史协议")):
        scope = manifest["results"][name]
        rows = "".join(f'<tr><th>{key}</th><td>{pct(scope[key]["recall"])}</td><td>{pct(scope[key]["ndcg"])}</td><td>{pct(scope[key]["coverage"])}</td></tr>' for key in ("popularity", "content"))
        intervals = "".join(f'<li>{key}: 内容−热门 {value["difference"] * 100:.4f}个百分点；95%配对区间 [{value["ci_lower"] * 100:.4f}, {value["ci_upper"] * 100:.4f}]。</li>' for key, value in scope["paired"]["metrics"].items())
        tables += f'<h2>{label}</h2><p>协议 {scope["protocol_fingerprint"]}；测试{scope["users"]}用户、{scope["targets"]}目标。</p><table><tr><th>模型</th><th>Recall@10</th><th>NDCG@10</th><th>目录覆盖</th></tr>{rows}</table><ul>{intervals}</ul>'
    warnings = "".join(f'<li>{html.escape(value)}</li>' for value in manifest["limitations"])
    groups = html.escape(json.dumps(manifest["groups"], ensure_ascii=False, indent=2))
    return f'<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>内容基线研究</title><style>body{{max-width:1000px;margin:35px auto;padding:0 22px;font:16px/1.8 system-ui;color:#24304b}}table{{width:100%;border-collapse:collapse}}td,th{{border-bottom:1px solid #dce2ef;padding:10px;text-align:left}}pre,p{{overflow-wrap:anywhere;white-space:pre-wrap}}</style><h1>训练期内容TF-IDF基线</h1><p>固定配方、单次拟合；验证仅诊断，未使用留出标题或测试选参。模型不是深度模型。</p>{tables}<h2>低历史分组</h2><pre>{groups}</pre><h2>限制</h2><ul>{warnings}</ul></html>'.encode("utf-8")


def execute(frame, dataset, snapshot_path, *, samples=1000, progress=lambda value: None):
    if dataset["id"] != "shortvideo" or len(frame) > content_model.RULES["budgets"]["events"] or samples != 1000:
        raise ValueError("内容基线仅支持有界ShortVideo快照与冻结1000次bootstrap。")
    if digest(snapshot_path) != dataset["snapshot_sha256"]:
        raise ValueError("内容基线快照SHA256不符。")
    warm = evaluation.prepare_protocol(frame, dataset, top_k=10)
    low = content_protocol.expanded(warm)
    freeze = {"schema": SCHEMA, "dataset_version": dataset["version"], "snapshot_sha256": dataset["snapshot_sha256"],
        "rules": content_model.RULES, "protocols": {"warm": warm.protocol, "low_history": low.protocol},
        "source_sha256": {name: hashlib.sha256(data).hexdigest() for name, data in EXECUTED.items()},
        "environment": {"python": platform.python_version(), "numpy": np.__version__, "scipy": scipy.__version__, "pandas": pd.__version__},
        "bootstrap_samples": samples, "hyperparameter_searches": 0}
    fingerprint = evaluation.digest(freeze)
    version = "ct1-" + fingerprint[:24]
    parent = root(); parent.mkdir(parents=True, exist_ok=True)
    target = parent / version
    if target.exists():
        raise ValueError("该内容配方已完成，禁止覆盖或重复拟合。")
    stage = artifact_paths.staging_directory(parent, ".content-")
    (stage / "freeze.json").write_bytes(encoded(freeze))
    for name, data in EXECUTED.items():
        (stage / ("source-" + name)).write_bytes(data)
    try:
        progress({"phase": "fit", "version": version, "train_rows": len(warm.train), "catalog": len(warm.catalog)})
        model = content_model.ContentModel(warm)
        sparse.save_npz(stage / "items.npz", model.matrix)
        sparse.save_npz(stage / "profiles.npz", model.profiles)
        np.savez_compressed(stage / "numbers.npz", df=model.df, idf=model.idf, popularity=model.popularity)
        (stage / "model.json").write_bytes(encoded({"catalog": list(model.catalog), "users": model.users, "vocabulary": model.vocabulary,
            "positives": {user: sorted(items) for user, items in sorted(model.positives.items())}, "metadata": model.meta}))
        evidence, results = {}, {}
        for scope, plan in (("warm", warm), ("low_history", low)):
            evidence[scope] = {}
            for split in ("valid", "test"):
                for name, ranker in (("popularity", content_model.Popularity(model)), ("content", model)):
                    progress({"phase": "evaluate", "protocol": scope, "split": split, "model": name, "users": len(plan.users[split])})
                    evidence[scope][name + "-" + split] = evaluation.evaluate_rankings(plan, ranker, split, bootstrap_samples=samples)
            content, popularity = evidence[scope]["content-test"], evidence[scope]["popularity-test"]
            results[scope] = {"protocol_fingerprint": plan.fingerprint, "users": len(content["per_user"]),
                "targets": sum(row["target_count"] for row in content["per_user"]),
                "content": content["metrics"], "popularity": popularity["metrics"],
                "paired": evaluation.paired_comparison(popularity, content, samples)}
        groups = content_protocol.group_results(evidence["low_history"]["content-test"], evidence["low_history"]["popularity-test"], model, samples)
        manifest = {"schema": SCHEMA, "version": version, "status": "completed", "created_at": datetime.now(timezone.utc).isoformat(),
            "dataset_id": "shortvideo", "dataset_version": dataset["version"], "snapshot_sha256": dataset["snapshot_sha256"],
            "recipe_fingerprint": fingerprint, "results": results, "groups": groups,
            "model": {"catalog": len(model.catalog), "features": len(model.vocabulary), "item_nnz": model.matrix.nnz,
                "profile_nnz": model.profiles.nnz, "empty_documents": sum(not row["document"] for row in model.meta),
                "zero_item_vectors": int(np.sum(np.diff(model.matrix.indptr) == 0)),
                "zero_train_profiles": sum(not value for value in model.profile_nonzero.values()), "fits": 1},
            "counts": {"warm": warm.protocol["counts"], "low_history": low.protocol["counts"]},
            "limitations": ["标准内容基线，仅在当前1000用户cohort观察，不是新算法或深度模型。",
                "词表、IDF、标题标签和画像只来自训练段；内容发布时间可用性仍未认证。",
                "低历史协议分母不同；冷视频仍排除，不能声称已解决真实冷视频/线上冷启动。",
                "未知或零画像回退热门；未知文本目标保留，不能通过删除目标提高分数。",
                "区间仅反映固定配方的用户抽样；分组探索未作多重比较校正，退化区间不能证明总体无差异。",
                "公开来源仍待上游核验，CTR禁用；当前结果不证明平台收益或因果效果。"]}
        (stage / "evaluation.json").write_bytes(encoded(evidence))
        (stage / "report.html").write_bytes(report(manifest))
        if digest(snapshot_path) != dataset["snapshot_sha256"] or any(Path(__file__).with_name(name).read_bytes() != data for name, data in EXECUTED.items()):
            raise ValueError("快照或冻结执行源码在计算期间变化，禁止发布。")
        manifest["files"] = [{"name": path.name, "bytes": path.stat().st_size, "sha256": digest(path)} for path in sorted(stage.iterdir()) if path.is_file()]
        (stage / "manifest.json").write_bytes(encoded(manifest))
        stage.rename(target)
        return manifest
    except BaseException as error:
        (stage / "FAILED.json").write_bytes(encoded({"status": "failed", "error_type": type(error).__name__}))
        raise


def current_snapshot():
    with closing(sqlite3.connect((storage.DATA / "pulselens.db").resolve().as_uri() + "?mode=ro", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        row = dict(connection.execute("SELECT * FROM dataset_info WHERE id='shortvideo'").fetchone())
        stored = connection.execute("SELECT manifest FROM dataset_version WHERE dataset_id=? AND version=?", ("shortvideo", row["version"])).fetchone()[0]
    for field in ("quality", "capabilities"):
        row[field] = json.loads(row[field])
    row["snapshot_sha256"] = json.loads(stored)["snapshot_sha256"]
    path = pipeline.snapshot_directory("shortvideo", row["version"]) / "data.csv"
    if digest(path) != row["snapshot_sha256"]:
        raise ValueError("当前注册快照文件SHA256不符。")
    return pipeline.deserialize(pd.read_csv(path, dtype=str, keep_default_na=False)), row, path


def load(version=None, *, verify=True):
    if version is None:
        folders = [path for path in root().glob("ct1-*/manifest.json") if re.fullmatch(r"ct1-[a-f0-9]{24}", path.parent.name)]
        if not folders:
            raise ValueError("尚无已完成内容研究，请先运行独立CLI。")
        version = max(folders, key=lambda path: json.loads(path.read_text(encoding="utf-8"))["created_at"]).parent.name
    if not re.fullmatch(r"ct1-[a-f0-9]{24}", version):
        raise ValueError("非法内容研究版本。")
    folder = root() / version
    if folder.resolve().parent != root().resolve():
        raise ValueError("内容研究目录越界。")
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    if manifest["schema"] != SCHEMA or manifest["status"] != "completed" or manifest["version"] != version:
        raise ValueError("内容研究清单未完成或类型不符。")
    for item in manifest["files"]:
        if not isinstance(item["name"], str) or re.fullmatch(r"[A-Za-z0-9_.-]+", item["name"]) is None:
            raise ValueError("非法内容研究成员名。")
        path = folder / item["name"]
        if path.resolve().parent != folder.resolve() or path.stat().st_size != item["bytes"] or (verify and digest(path) != item["sha256"]):
            raise ValueError("内容研究文件SHA256或大小不符。")
    return folder, manifest


def bundle(version):
    folder, manifest = load(version)
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in ("manifest.json", *(item["name"] for item in manifest["files"])):
            archive.write(folder / name, name)
    return stream.getvalue()
