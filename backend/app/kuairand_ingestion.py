"""Import the official Pure release as a bounded, versioned user cohort."""

import csv
import hashlib
import io
import math
import tarfile
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from . import event_schema, pipeline, storage

DATASET_ID = storage.KUAIRAND_DATASET_ID
ARCHIVE = "KuaiRand-Pure.tar.gz"
CATEGORIES = "kuairand_video_categories.csv"
CAPTIONS = "kuairand_video_captions.csv"
RELEASE_MD5 = {
    ARCHIVE: "0820331067a3784d9691136f772b35a7",
    CATEGORIES: "8a4c772d3d8f8cf65fa1e1eb896f4177",
    CAPTIONS: "9fd4e7587ffd0c8dc289d013858fb229",
}
DATA_PREFIX = "KuaiRand-Pure/data/"
LOGS = {
    "log_standard_4_08_to_4_21_pure.csv": "standard",
    "log_standard_4_22_to_5_08_pure.csv": "standard",
    "log_random_4_22_to_5_08_pure.csv": "random",
}
BASIC = "video_features_basic_pure.csv"
ACTION_MAP = {"liked": "is_like", "commented": "is_comment", "shared": "is_forward",
    "followed": "is_follow", "disliked": "is_hate"}
LOG_FIELDS = {"user_id", "video_id", "date", "hourmin", "time_ms", "play_time_ms",
    "duration_ms", "is_click", "is_rand", "tab", *ACTION_MAP.values()}
CHINA_TIME = timezone(timedelta(hours=8))
CAPABILITIES = {"watch_time": True, "precise_time": True, "like": True, "comment": True,
    "share": True, "forward": True, "follow": True, "collect": False, "dislike": True,
    "author": True, "category": True, "caption": True, "click": False, "recommendation": False,
    "row_observations": True}


def verify_files(root):
    files = []
    for filename, expected in RELEASE_MD5.items():
        path = root / filename
        md5 = hashlib.md5(usedforsecurity=False)
        sha256 = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
                md5.update(block)
                sha256.update(block)
        if md5.hexdigest() != expected:
            raise ValueError(f"{filename} 与发布方公布的 MD5 不符。")
        files.append({"path": filename, "md5": expected, "sha256": sha256.hexdigest(),
            "bytes": path.stat().st_size})
    return files


def archive_rows(archive, filename, required):
    try:
        member = archive.getmember(DATA_PREFIX + filename)
    except KeyError as exc:
        raise ValueError(f"归档中缺少 {filename}。") from exc
    if not member.isfile():
        raise ValueError(f"{filename} 不是归档中的普通文件。")
    with io.TextIOWrapper(archive.extractfile(member), encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if not required.issubset(reader.fieldnames or ()):
            raise ValueError(f"{filename} 缺少预期字段。")
        yield from reader


def metadata_rows(path, video_ids, columns):
    """Retain only candidate IDs from the release-wide metadata tables."""
    matched = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        header = next(reader, [])
        if not {"final_video_id", *columns}.issubset(header):
            raise ValueError(f"{path.name} 缺少预期字段。")
        id_position = header.index("final_video_id")
        positions = [header.index(column) for column in columns]
        for row in reader:
            if len(row) <= id_position or row[id_position] not in video_ids:
                continue
            video = row[id_position]
            if len(row) != len(header) or video in matched:
                raise ValueError(f"{path.name} 视频 {video} 的元数据不唯一或列数有误。")
            matched[video] = [row[position] for position in positions]
            if len(matched) == len(video_ids):
                break
    return matched


def category_path(values):
    path = []
    for level, offset in enumerate(range(0, len(values), 3), start=1):
        raw_id, name, raw_probability = values[offset:offset + 3]
        if not name.strip() or name.strip().upper() == "UNKNOWN":
            break
        identifier = int(float(raw_id))
        probability = float(raw_probability)
        if identifier < 0 or not math.isfinite(probability) or not 0 <= probability <= 1:
            raise ValueError("无效的 KuaiRand 分类 ID 或置信度。")
        category_id = str(identifier)
        path.append({"category_id": category_id, "category_name": name.strip(), "category_level": level,
            "parent_id": path[-1]["category_id"] if path else None,
            "root_id": path[0]["category_id"] if path else category_id,
            "prediction_probability": probability})
    return path


def canonical_row(raw, filename, index, policy, captions, paths, authors):
    user, video = raw["user_id"], raw["video_id"]
    timestamp, watch, duration = (int(raw[key]) for key in ("time_ms", "play_time_ms", "duration_ms"))
    if not user.isascii() or not user.isdecimal() or not video.isascii() or not video.isdecimal():
        raise ValueError("用户或视频 ID 无效。")
    if timestamp <= 0 or watch < 0 or duration < 0:
        raise ValueError("精确时间、播放时长或视频时长无效。")
    if raw["is_rand"] != str(int(policy == "random")):
        raise ValueError("随机曝光标记与日志文件不一致。")
    if any(raw[column] not in {"0", "1"} for column in (*ACTION_MAP.values(), "is_click")):
        raise ValueError("互动标记不是 0 或 1。")
    title, cover = captions.get(video, ("", ""))
    path = paths.get(video, [])
    day = datetime.fromtimestamp(timestamp / 1000, CHINA_TIME).strftime("%Y-%m-%d")
    flags = ["unknown_collected"]
    if duration == 0:
        flags.append("unknown_video_duration")
    if not path:
        flags.append("unknown_category")
    if not title and not cover:
        flags.append("missing_caption")
    if not authors.get(video):
        flags.append("missing_author_metadata")
    if raw["date"] != day.replace("-", ""):
        flags.append("date_epoch_mismatch")
    return {"dataset_id": DATASET_ID, "user_id": user, "video_id": video, "period": day,
        "event_time": timestamp / 1000, "watch_time": watch / 1000, "duration": duration / 1000 if duration else None,
        "watch_ratio": watch / duration if duration else None, "category": path[0]["category_name"] if path else "未分类",
        "title": title or cover, "tags": "", "author_id": authors.get(video, ""),
        "category_ids": [entry["category_id"] for entry in path], "category_paths": path,
        "root_ids": [path[0]["category_id"]] if path else [],
        "raw_p_date": raw["date"], "raw_click": raw["is_click"],
        **{key: raw[column] == "1" for key, column in ACTION_MAP.items()},
        "known_fields": {**dict.fromkeys(ACTION_MAP, True), "collected": False, "raw_click": True},
        "quality_flags": flags, "source_row_ids": [{"dataset": DATASET_ID,
            "file": DATA_PREFIX + filename, "row": index, "context": {"exposure_policy": policy,
                "tab": int(raw["tab"]), "time_ms": timestamp, "hourmin": int(raw["hourmin"]), "duration_ms": duration,
                "caption_source": "caption" if title else "cover_text" if cover else None}}]}


def file_signature(root):
    return tuple((stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino)
                 for stat in ((root / filename).stat() for filename in RELEASE_MD5))


def prepare_cohort(root, *, cohort_users=1000, seed=42, max_events=200000):
    if not 1 <= cohort_users <= 10000 or not 0 <= seed <= 2147483647 or not 1 <= max_events <= 200000:
        raise ValueError("KuaiRand 用户数、固定种子或事件预算超出范围。")
    root = Path(root).resolve()
    before = file_signature(root)
    files = verify_files(root)
    source_counts = {}
    population = set()
    with tarfile.open(root / ARCHIVE, "r:gz") as archive:
        for filename in LOGS:
            count = 0
            for raw in archive_rows(archive, filename, LOG_FIELDS):
                population.add(raw["user_id"])
                count += 1
            source_counts[filename] = count
        ranked = sorted(population, key=lambda user: (hashlib.sha256(f"{seed}:{user}".encode()).digest(), user))
        selected = set(ranked[:cohort_users])
        if not selected:
            raise ValueError("KuaiRand 日志没有可选择的用户。")
        logs = []
        policy_counts = Counter()
        cohort_counts = Counter()
        for filename, policy in LOGS.items():
            for index, raw in enumerate(archive_rows(archive, filename, LOG_FIELDS)):
                if raw["user_id"] in selected:
                    if len(logs) >= max_events:
                        raise ValueError(f"KuaiRand cohort 超过 {max_events:,} 条，请减少用户数。")
                    logs.append((raw, filename, index, policy))
                    policy_counts[policy] += 1
                    cohort_counts[filename] += 1
        video_ids = {raw["video_id"] for raw, *_ in logs}
        authors = {raw["video_id"]: raw["author_id"] for raw in archive_rows(archive, BASIC, {"video_id", "author_id"})
                   if raw["video_id"] in video_ids}
    captions = {video: tuple(value.strip() for value in values) for video, values in
        metadata_rows(root / CAPTIONS, video_ids, ("caption", "show_cover_text")).items()}
    columns = [f"{level}_level_category_{field}" for level in ("first", "second", "third", "fourth")
               for field in ("id", "name", "prob")]
    paths = {video: category_path(values) for video, values in metadata_rows(root / CATEGORIES, video_ids, columns).items()}
    rows = []
    for raw, filename, index, policy in logs:
        try:
            rows.append(canonical_row(raw, filename, index, policy, captions, paths, authors))
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"{filename} 零基行 {index} 无法导入：{exc}") from exc
    if file_signature(root) != before:
        raise ValueError("KuaiRand 源文件在导入期间发生变化，未发布。")
    frame = event_schema.defaults(pd.DataFrame(rows))
    frame[["duration", "watch_ratio"]] = frame[["duration", "watch_ratio"]].astype(float)
    flags = Counter(flag for row in rows for flag in row["quality_flags"])
    metadata_join = {"items": len(video_ids), "category_items": sum(bool(path) for path in paths.values()),
        "caption_items": sum(bool(title or cover) for title, cover in captions.values()),
        "category_rows": len(frame) - flags["unknown_category"], "caption_rows": len(frame) - flags["missing_caption"]}
    sampling = {"method": "kuairand_user_sha256_cohort", "seed": seed, "requested_users": cohort_users,
        "selected_users": len(selected), "total_source_users": len(population), "window_complete": True,
        "max_events": max_events, "policy_counts": {key: policy_counts[key] for key in ("standard", "random")},
        "cohort_file_rows": dict(cohort_counts), "source_file_rows": source_counts}
    quality = {"raw_rows": len(logs), "clean_rows": len(frame), "invalid_rows": 0, "duplicates": 0,
        "quarantine_rows": 0, "quarantine_events": 0, "missing_fields": ["collected"],
        "row_level_flags": dict(flags), "unknown_duration_rows": flags["unknown_video_duration"],
        "replayed_rows": int(frame.watch_ratio.gt(1).sum()),
        "normalization_version": "kuairand-pure-v1", "sampling_config": sampling, "metadata_join": metadata_join,
        "sampling": "固定种子用户哈希 cohort，保留入选用户在 Pure 候选视频池三份日志中的全部观测。",
        "deduplication": "按官方日志文件及零基行号保留每条观测，不合并重复观看。",
        "provenance": {"revision": "Zenodo 10439422 / 18159199", "files": files},
        "source_quality": {"status": "official_files_verified", "upstream_verified": False,
            "detail": "三份本地文件均匹配发布方 MD5。中文分类为发布方模型预测，保留置信度。",
            "source_sha256": files[0]["sha256"],
            "warnings": ["范围限于 Pure 候选视频池中的观测，包含常规推荐和随机曝光。",
                "原始视频时长为 0 时，观看与反馈仍保留；该行不参与近似完播与时长分组。",
                "is_click 在双列界面表示点击，在单列界面表示有效播放，不能混算为 CTR。"]}}
    return frame, quality


def import_kuairand(engine, root, *, snapshot_only=False, **options):
    frame, quality = prepare_cohort(root, **options)
    return pipeline.publish_frame(engine, frame, DATASET_ID, "快手 KuaiRand-Pure · Zenodo 10439422 / 18159199",
        quality, CAPABILITIES, snapshot_only=snapshot_only)
