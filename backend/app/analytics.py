"""Explicit analytical definitions shared by pages and downloadable reports."""
import math

import numpy as np
import pandas as pd

from .storage import KUAIRAND_DATASET_ID

EXPOSURE_POLICIES = ("standard", "random")

DURATION_BANDS = (
    ("短视频 ≤15s", 0, 15),
    ("中短视频 15–30s", 15, 30),
    ("中视频 30–60s", 30, 60),
    ("长视频 >60s", 60, float("inf")),
)


def finite(value):
    return float(value) if pd.notna(value) and math.isfinite(float(value)) else None


def known_mask(frame, field):
    present = frame[field].notna()
    if "known_fields" not in frame:
        return present
    marked = frame.known_fields.map(lambda value: isinstance(value, dict) and bool(value.get(field)))
    return present & marked.astype(bool)


def completion_rate(frame, threshold):
    ratios = frame.watch_ratio.dropna()
    return float(ratios.ge(threshold).mean()) if len(ratios) else None


def metrics(frame, threshold=0.9):
    n = len(frame)
    known_likes = frame.loc[known_mask(frame, "liked"), "liked"]
    return {"views": n, "users": int(frame.user_id.nunique()),
        "effective_rate": int(frame.watch_time.gt(3).sum()) / n if n else None,
        "completion_rate": completion_rate(frame, threshold),
        "like_rate": float(known_likes.mean()) if len(known_likes) else None,
        "avg_watch_time": finite(frame.watch_time.mean())}


def aggregate(frame, column, threshold=0.9):
    rows = []
    for name, group in frame.groupby(column, sort=True):
        values = metrics(group, threshold)
        rows.append({"period" if column == "period" else "name": str(name), **values})
    return rows


def exposure_metrics(group, threshold):
    return {**metrics(group, threshold),
        "completion_denominator": int(group.watch_ratio.notna().sum()),
        "like_denominator": int(known_mask(group, "liked").sum())}


def exposure_comparison(frame, threshold):
    rows = []
    for policy in EXPOSURE_POLICIES:
        group = frame.loc[frame.exposure_policy.eq(policy)]
        rows.append({"exposure_policy": policy, **exposure_metrics(group, threshold),
            "start": group.period.min() if len(group) else None,
            "end": group.period.max() if len(group) else None})
    return rows


def shared_exposures(frame, threshold):
    # Bounds alone include one-sided observations in the middle of a window.
    observed = [set(frame.loc[frame.exposure_policy.eq(p), "period"]) for p in EXPOSURE_POLICIES]
    periods = sorted(set.intersection(*observed))
    if not periods:
        return None
    aligned = frame.loc[frame.period.isin(periods)]
    return dict(periods=periods, excluded=sorted(set.union(*observed) - set(periods)),
                rows=exposure_comparison(aligned, threshold))


def daily_exposure_comparison(frame, threshold):
    if frame.empty:
        return [], None
    groups = {(day, policy): exposure_metrics(group, threshold)
              for (day, policy), group in frame.groupby(["period", "exposure_policy"], sort=False)}
    days = pd.date_range(frame.period.min(), frame.period.max()).strftime("%Y-%m-%d")
    empty = exposure_metrics(frame.iloc[:0], threshold)
    daily = [{"period": day, "exposure_policy": policy, **groups.get((day, policy), empty)}
             for day in days for policy in EXPOSURE_POLICIES]
    shared = [day for day in days if all((day, policy) in groups for policy in EXPOSURE_POLICIES)]
    window = {"start": shared[0], "end": shared[-1], "shared_days": len(shared)} if shared else None
    return daily, window


def overview(frame, dataset, threshold=0.9, start=None, end=None, categories=None):
    m = metrics(frame, threshold)
    weekly = dataset.get("time_granularity") == "week" and dataset.get("capabilities", {}).get("official_splits", False)
    definitions = [
        ("views", "独立曝光事件", "次", "标签展开记录按用户、视频与曝光时间去重。", m["views"], None),
        ("users", "活跃用户", "人", "当前筛选中的匿名用户去重数。", m["users"], None),
        ("effective_rate", "有效观看率", "%", "观看时长严格超过 3 秒的事件占比。", int(frame.watch_time.gt(3).sum()), len(frame)),
        ("completion_rate", "近似完播率", "%", f"观看比例达到 {threshold:.0%} 的事件占比；仅计可计算比例的记录，允许重播。", int(frame.watch_ratio.ge(threshold).sum()), int(frame.watch_ratio.notna().sum())),
        ("avg_watch_time", "平均观看时长", "秒", "保留超过视频时长的重播，不截断原始观看时间。", float(frame.watch_time.sum()), int(frame.watch_time.notna().sum())),
        ("like_rate", "点赞率", "%", "点赞事件数 / 点赞标记已知事件数；未知标记不作否定。", int(frame.loc[known_mask(frame, "liked"), "liked"].sum()), int(known_mask(frame, "liked").sum())),
    ]
    kpis = [{"key": key, "label": label, "value": m[key], "unit": unit,
        "description": desc, "numerator": numerator, "denominator": denom}
        for key, label, unit, desc, numerator, denom in definitions]
    if weekly:
        next(row for row in kpis if row["key"] == "avg_watch_time")["description"] = "保留官方秒数与超过视频时长的观测值；uint8 的 255 边界另有质量标记。"
    kuairand = dataset.get("id") == KUAIRAND_DATASET_ID
    if kuairand:
        kpis[0].update(label="已导入观测行数", description="逐行保留候选池中的常规推荐与随机曝光记录。")
    categories_agg = sorted(aggregate(frame, "category", threshold), key=lambda x: -x["views"]) if dataset.get("capabilities", {}).get("category", True) else []
    insights = [{"title": "当前为版本化研究样本", "body": f"当前筛选 {len(frame):,} 条事件，来源为 {dataset['source']}。{dataset['quality'].get('sampling', '样本不代表平台总体。')}", "severity": "info"}]
    if len(frame):
        replayed = int(frame.watch_ratio.gt(1).sum())
        insights.append({"title": "超过视频时长的观测值被保留" if weekly else "重播行为被保留", "body": f"{replayed:,} 条记录的观看时长超过视频长度。它们参与近似完播统计，观看比例不截断。" + ("可能含重播；255 秒边界不能直接解释为精确未截断时长。" if weekly else ""), "severity": "info"})
        if categories_agg:
            top = categories_agg[0]
            insights.append({"title": f"「{top['name']}」曝光最多", "body": f"共 {top['views']:,} 次曝光，有效观看率 {top['effective_rate']:.1%}。可进一步比较不同内容的视频时长分布。", "severity": "success"})
    if weekly:
        insights.append({"title": "按官方周次分析", "body": "train 为 week_00–24，validation 为 week_25，test 为 week_26。保留每个原始观测行及来源行号，不构造精确时间；官方周次基线可在推荐实验室独立评估；通用精确时间实验不适用。", "severity": "info"})
    insights.append({"title": "点击率暂不可计算", "body": "作者主页点击不等于视频点击。缺少经过验证的视频点击和完整曝光分母，不能计算真实视频 CTR。" if weekly else "现有 click 字段语义和完整曝光分母尚未确认，不能把它当成真实视频 CTR。", "severity": "warning"})
    if kuairand:
        insights[-1]["body"] = "is_click 在双列界面表示点击，在单列界面表示有效播放。混合样本不计算真实视频 CTR。"
    return {"dataset": {key: dataset[key] for key in ["id", "name", "version", "source", "rows", "time_granularity"]},
        "kpis": kpis, "trend": aggregate(frame, "period", threshold), "categories": categories_agg,
        "funnel": [{"name": "已导入观测" if kuairand else "独立曝光", "value": len(frame)}, {"name": "有效观看 >3s", "value": int(frame.watch_time.gt(3).sum())},
                   {"name": f"近似完播 ≥{threshold:.0%}", "value": int(frame.watch_ratio.ge(threshold).sum())},
                   {"name": "点赞", "value": int(frame.loc[known_mask(frame, "liked"), "liked"].sum())}],
        "insights": insights, "filters": {"start": start, "end": end, "categories": categories or []}, "total_rows": len(frame)}


def behavior_records(frame):
    keys = ["id", "dataset_id", "user_id", "video_id", "category", "watch_time", "duration", "watch_ratio", "liked", "commented", "shared", "period", "event_time", "title", "tags"]
    records = frame[[c for c in keys if c in frame.columns]].replace({np.nan: None}).to_dict("records")
    if "source_row_ids" in frame:
        for row, locators in zip(records, frame.source_row_ids):
            locator = next((value for value in locators if isinstance(value, dict)
                            and value.get("dataset") == row.get("dataset_id")
                            and value["dataset"] in {"vk_lsvd", KUAIRAND_DATASET_ID}), None)
            if locator and locator["dataset"] == "vk_lsvd":
                context = locator.get("context", {})
                row.update(official_split=locator["split"], official_week=locator["week"],
                    source_file=locator["file"], source_row=locator["row"], source_context=context,
                    opened_comments=context.get("open_comments"), clicked_author=context.get("click_on_author"))
            elif locator:
                row.update(source_file=locator["file"], source_row=locator["row"],
                    source_context=locator["context"], exposure_policy=locator["context"]["exposure_policy"])
    return records


def user_rows(frame, threshold=0.9):
    if frame.empty:
        return []
    measures = pd.DataFrame({
        "user_id": frame.user_id,
        "watch": frame.watch_time,
        "complete": frame.watch_ratio.ge(threshold).astype(float).where(frame.watch_ratio.notna()),
        "like": frame.liked.astype(float).where(known_mask(frame, "liked")),
    })
    grouped = measures.groupby("user_id", sort=False).agg(
        views=("watch", "size"), avg_watch_time=("watch", "mean"),
        completion_rate=("complete", "mean"), like_rate=("like", "mean"))
    # In a tie, keep the first category encountered, as in Series.value_counts().
    counts = frame.groupby(["user_id", "category"], sort=False).size().reset_index(name="count")
    winners = counts.groupby("user_id", sort=False)["count"].idxmax()
    categories = counts.loc[winners].set_index("user_id").category.to_dict()
    rows = []
    for uid, views, avg, completion, likes in grouped.itertuples(name=None):
        segment = "深度观看" if completion >= 0.6 else "高频探索" if views >= 50 else "轻度浏览"
        rows.append({"user_id": str(uid), "views": views, "avg_watch_time": finite(avg),
                     "completion_rate": finite(completion), "like_rate": finite(likes),
                     "top_category": str(categories.get(uid, "未分类")), "segment": segment})
    return sorted(rows, key=lambda row: (-row["views"], row["user_id"]))


def viewing_duration_distribution(frame):
    """Count the watched items' video durations over all filtered observation rows."""
    durations = frame.duration.where(np.isfinite(frame.duration))
    rows = [
        {"name": name, "value": int((durations.gt(lower) & durations.le(upper)).sum())}
        for name, lower, upper in DURATION_BANDS
    ]
    unknown = len(frame) - sum(row["value"] for row in rows)
    if unknown:
        rows.append({"name": "未知时长", "value": unknown})
    return rows


def bias(frame, threshold=0.9):
    groups = []
    for name, lower, upper in DURATION_BANDS:
        group = frame.loc[frame.duration.gt(lower) & frame.duration.le(upper)]
        m = metrics(group, threshold)
        groups.append({"name": name, "count": len(group), "avg_duration": finite(group.duration.mean()),
            "avg_watch_time": finite(group.watch_time.mean()), "completion_rate": m["completion_rate"],
            "like_rate": m["like_rate"], "normalized_watch": finite(group.watch_ratio.mean()),
            "completion_denominator": int(group.watch_ratio.notna().sum()),
            "like_denominator": int(known_mask(group, "liked").sum())})
    grouped = sum(g["count"] for g in groups)
    scatter = frame[["duration", "watch_time", "watch_ratio"]].dropna()
    if len(scatter) > 700:
        scatter = scatter.sample(700, random_state=42)
    corr = frame.duration.corr(frame.watch_time) if len(frame) > 1 and frame.duration.std() > 0 and frame.watch_time.std() > 0 else None
    return {"total_rows": len(frame), "grouped_rows": grouped, "missing_duration": len(frame) - grouped,
        "groups": groups, "scatter": scatter.to_dict("records"), "correlation": finite(corr),
        "thresholds": [{"threshold": t, "completion_rate": completion_rate(frame, t)} for t in [0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 1.0]],
        "notes": ["按视频时长分组观察观看秒数、观看比例与近似完播率。相关不等于因果。", "normalized_watch 指观看比例的组内均值；并非反事实去偏或模型提升。", "散点图最多展示固定种子抽样的 700 条事件，其余指标基于全部筛选记录。", "观看超过视频时长可能来自重播，保留原始值。"]}


def metric_definitions(capabilities, threshold=0.9):
    deduplicated = capabilities.get("precise_time") and not capabilities.get("row_observations")
    return [
        {"key": "views", "name": "独立曝光事件" if deduplicated else "已导入事件行数",
         "formula": "COUNT(DISTINCT user_id, video_id, exposed_time)" if deduplicated else "COUNT(*)，逐行保留",
         "description": "同次曝光的多个标签合并。缺失完整曝光日志时仅描述已观测事件。" if deduplicated else "保留每个原始观测行，文件与行号用于来源定位。",
         "required_fields": ["user_id", "video_id"], "supported": capabilities.get("watch_time", False), "reason": ""},
        {"key": "effective_rate", "name": "有效观看率", "formula": "COUNT(watch_time > 3) / 有效事件数", "description": "采用 PulseLens 的观看超过 3 秒口径。", "required_fields": ["watch_time"], "supported": capabilities.get("watch_time", False), "reason": ""},
        {"key": "completion_rate", "name": "近似完播率", "formula": f"COUNT(watch_time / duration ≥ {threshold}) / COUNT(可计算观看比例的记录)", "description": "按可调观看比例阈值定义。视频时长未知的记录不进入分母。", "required_fields": ["watch_time", "duration"], "supported": capabilities.get("watch_time", False), "reason": ""},
        {"key": "like_rate", "name": "点赞率", "formula": "SUM(liked AND known_fields.liked) / COUNT(known_fields.liked)", "description": "仅以点赞标记已知的事件为分母；未知不作否定。", "required_fields": ["liked", "known_fields.liked"], "supported": capabilities.get("like", False), "reason": ""},
        {"key": "click_rate", "name": "视频点击率 CTR", "formula": "视频点击次数 / 完整曝光次数", "description": "click 字段不等于可直接验证的视频卡片点击；不会以作者主页点击或有效观看代替。", "required_fields": ["verified_video_click", "complete_impression_log"], "supported": False, "reason": "缺少经过验证的视频点击语义与完整曝光分母。"},
        {"key": "ndcg", "name": "NDCG@K", "formula": "对每用户求 DCG@K / IDCG@K，再取用户均值；IDCG按min(K,不同目标数)计算", "description": "当前统一协议采用多个不同未见相关目标，相关标签为观看>3秒或明确已知点赞；训练曝光全目录、仅过滤训练已见，验证/测试历史冻结。旧协议结果按各自保存的凭证解释。", "required_fields": ["user_id", "video_id", "event_time"], "supported": bool(capabilities.get("precise_time")) and capabilities.get("recommendation") is not False, "reason": "在推荐实验室按适用的数据源协议计算。"},
    ]
