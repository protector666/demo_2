"""Portable report assembled from the frozen KuaiRand ranking and grouped diagnostics."""
import hashlib
import html
import io
import zipfile

from . import kuairand_benchmark as benchmark, kuairand_comparison, kuairand_history, kuairand_shuffle, pipeline, robustness_report

TITLE = "快手 KuaiRand-Pure 随机曝光排序研究报告"
METRICS = {"recall": "Recall@10", "ndcg": "NDCG@10", "coverage": "候选覆盖率"}
INTERVAL_KEYS = ("difference", "ci_lower", "ci_upper")
COUNT_LABELS = {"train_rows": "训练观测", "evaluated_users": "评估用户", "candidates": "用户–视频候选", "targets": "有效观看目标"}


def load(version):
    manifest, rankings = kuairand_comparison.read_rankings(version)
    folder = benchmark.root() / version
    history, users = kuairand_history.from_rankings(manifest, rankings)
    ndcg = kuairand_comparison.ndcg_at_cutoffs(manifest, rankings)
    source = {**history["source"], "benchmark_manifest_sha256": pipeline.sha256_file(folder / "manifest.json")}
    control = kuairand_shuffle.load(manifest, source["benchmark_manifest_sha256"])
    return manifest, history, users, source, ndcg, control


def text(value):
    return html.escape(str(value))


def percent(value):
    return "—" if value is None else f"{value:.3%}"


def delta(value):
    return "—" if value is None else f"{value * 100:+.3f}"


def interval(row):
    if row is None:
        return "—"
    return f'{delta(row["difference"])}<br><small>{delta(row["ci_lower"])} 至 {delta(row["ci_upper"])}</small>'


def cells(tag, items):
    scope = ' scope="col"' if tag == "th" else ""
    return "".join(f"<{tag}{scope}>{item}</{tag}>" for item in items)


def table(headings, rows):
    return f'<div class="table-wrap"><table><thead><tr>{cells("th", headings)}</tr></thead><tbody>' + "".join(
        f'<tr><th scope="row">{first}</th>{cells("td", rest)}</tr>' for first, *rest in rows
    ) + "</tbody></table></div>"


def ndcg_section(ndcg):
    def scores(row, digits):
        if row is None:
            return ["—"] * 4
        def points(field):
            return f'{row[field] * 100:+.{digits}f}'
        return [percent(row["item_rate"]), percent(row["category_affinity"]),
                points("difference"), f'{points("ci_lower")} 至 {points("ci_upper")}']

    headings = ("视频基线", "分类偏好加权", "差值（百分点）", "95% 配对区间（百分点）")
    cutoffs = [[f'NDCG@{row["k"]}', *scores(row, 3)] for row in ndcg["rows"]]
    bands = [[f'第 {row["first_rank"]}–{row["last_rank"]} 名', *scores(row, 4)] for row in ndcg["segments"]]
    bands.append(["NDCG@10 合计", *scores(ndcg["rows"][-1], 4)])
    pools = [[text(group["label"]), f'{group["users"]:,}', *scores(group["ndcg"], 3)]
             for group in ndcg["candidate_groups"]]
    contrasts = ndcg["candidate_contrasts"]
    comparisons = [[f'{text(row["larger_group"])} 减 {text(row["smaller_group"])}',
                    f'{row["larger_users"]} / {row["smaller_users"]}', delta(row["difference"]),
                    f'{delta(row["ci_lower"])} 至 {delta(row["ci_upper"])}' if row["ci_lower"] is not None else "—"]
                   for row in contrasts["rows"]]
    method = (f'保持各组人数，分层重采样 {contrasts["bootstrap_samples"]:,} 次（种子 {contrasts["seed"]}）。'
              '按每轮三项比较的最大绝对估计误差确定共同区间半宽。'
              if contrasts["bootstrap_samples"] else '至少一组少于两人，无法估计整组比较的同时区间。')
    finding = ("三项同时区间均包含零，当前样本不足以确认哪一组的模型收益更高。"
               if contrasts["bootstrap_samples"] and all(r["ci_lower"] <= 0 <= r["ci_upper"] for r in contrasts["rows"]) else "")
    return f"""<section id="ndcg-cutoffs"><h2>不同列表长度的 NDCG</h2>
<p>同一批 {ndcg["users"]:,} 位用户分别取前 3、5、10 名，每位用户按对应的 IDCG@K 归一化，再等权平均。
差值为分类偏好加权减去视频基线。列表长度、名次贡献和组内差值按用户配对重采样 {ndcg["bootstrap_samples"]:,} 次，随机种子为 {ndcg["seed"]}。</p>
{table(("列表长度", *headings), cutoffs)}</section>
<section id="ndcg-rank-bands"><h2>NDCG@10 名次贡献</h2>
<p>保留命中视频的原名次，三个区段共用每位用户的 IDCG@10。三段未舍入的贡献可相加。
合计区间按每位用户的前十总差值重采样。</p>
{table(("名次区段", *headings), bands)}</section>
<section id="candidate-groups"><h2>按候选规模比较 NDCG@10</h2>
<p>按每位用户在测试期实际随机曝光的去重、训练未见视频数分组。每人只入一组，组内用户等权。此表区间描述组内模型差值，未作多重比较校正。</p>
{table(("每人候选数", "用户数", *headings), pools)}</section>
<section id="candidate-contrasts"><h2>候选规模组间收益差</h2>
<p>每人的收益为分类偏好加权相对视频基线的 NDCG@10 差值。每行用候选数较多组的平均收益减去较少组的平均收益。{method}</p>
{table(("比较（每人候选数）", "人数（较多组 / 较少组）", "收益差（百分点）", "95% 同时区间（百分点）"), comparisons)}
<p>{finding}</p></section>"""


def shuffle_section(control):
    if control is None:
        return ""
    s, protocol = control["summary"], control["protocol"]
    rows = [[name, percent(s[key])] for name, key in
            (("视频基线", "item_rate"), ("本人分类偏好", "own"), ("组内他人偏好（精确期望）", "shuffled"))]
    ci = (f'{delta(s["ci_lower"])} 至 {delta(s["ci_upper"])} 个百分点' if s["ci_lower"] is not None else "—")
    return f"""<section id="profile-shuffle"><h2>用户偏好打乱对照</h2>
<p>{s["users"]} 位用户按训练期不同视频数就近分为 {s["blocks"]} 组。每轮在组内一对一交换整份偏好，每人都使用他人的偏好。各人的测试候选、标签和视频分保持固定。</p>
{table(("偏好分配方式", "NDCG@10"), rows)}
<p>本人减他人的平均收益为 {delta(s["difference"])} 个百分点。按匹配组重采样的 95% 区间为 {ci}。</p>
<p>逐一计算全部可选供体得到打乱对照的精确期望。另做 {protocol["shuffles"]:,} 轮随机交换，打乱得分的第 2.5 至 97.5 百分位为 {percent(s["shuffle_lower"])} 至 {percent(s["shuffle_upper"])}。</p></section>"""


def ranking_change_section(history):
    rows = [[text(r["label"]), r["users"], f'{r["improved"]} / {r["declined"]} / {r["tied"]}',
             *(delta(r[key]) for key in ("mean_difference", "positive_contribution", "negative_contribution", "net_contribution"))]
            for r in history["ranking_changes"]]
    headings = ("榜单变化", "用户数", "提高 / 下降 / 持平", "组内均差", "正贡献", "负贡献", "净贡献")
    return f"""<section id="ranking-changes"><h2>Top 10 榜单变化与收益</h2>
<p>逐用户比较视频基线与本人分类偏好模型的前十视频及顺序。有新视频进入的一组也可能伴随名次变化。</p>
{table(headings, rows)}
<p>差值和贡献均以百分点表示。组内均差按该组人数计算。正、负贡献分别为组内正、负差值之和除以全体 {history["users"]:,} 人。三组净贡献相加还原总体差值。</p></section>"""


def entry_component_section(components):
    rows = [[text(row["label"]), delta(row["group_mean"]), delta(row["cohort_contribution"])]
            for row in components["rows"]]
    contrast = components["paired_contrast"]
    bounds = (f'{delta(contrast["ci_lower"])} 至 {delta(contrast["ci_upper"])} 个百分点'
              if contrast["ci_lower"] is not None else "—")
    interpretation = (" 区间包含零，当前样本不足以确认哪种贡献更大。"
                      if contrast["ci_lower"] is not None and contrast["ci_lower"] <= 0 <= contrast["ci_upper"] else "")
    return f"""<section id="entry-components"><h2>新视频入榜后的得分变化</h2>
<p>共 {components["group_users"]:,} 位用户的前十名有新视频进入。按每人的理想前十得分归一化，新入榜命中按新名次计入，移出命中按原名次扣除，保留命中计入新旧名次得分之差。</p>
{table(("贡献来源", "组内人均（百分点）", "对全体的贡献（百分点）"), rows)}
<p>组内人均按该组人数计算，对全体的贡献按全部 {components["cohort_users"]:,} 人计算。合计对应上一表「有新视频进入」一行。</p>
<div id="entry-contrast"><h3>保留视频的名次贡献与换入换出净贡献相比</h3>
<p>保留名次贡献减去换入换出净贡献，组内人均差为 {delta(contrast["difference"])} 个百分点，95% 配对区间为 {bounds}。{interpretation}</p>
<p>以用户为单位有放回抽样，每次同时保留其三项得分。重采样 {contrast["bootstrap_samples"]:,} 次，种子 {contrast["seed"]}。少于两人时区间留空。</p></div></section>"""


def html_report(manifest, history, source, ndcg, control=None):
    recipe, counts = manifest["recipe"], manifest["counts"]
    overall = [[text(model["name"]), *(percent(model[key]) for key in METRICS)] for model in manifest["models"]]
    paired = manifest["paired"]["metrics"]
    overall_intervals = [[METRICS[key], interval(paired[key])] for key in kuairand_history.METRICS]
    all_intervals = [*paired.values(), *(row for group in history["groups"] for row in group["metrics"].values())]
    conclusion = ("总体与有样本的训练历史分组配对区间均包含零。当前样本不足以确认分类偏好带来稳定提升。"
                  if all(not row["interval_excludes_zero"] for row in all_intervals)
                  else "配对区间反映当前样本中的差值。分组区间独立计算，适合作为探索性结果。")
    groups = {}
    for metric in kuairand_history.METRICS:
        groups[metric] = []
        for group in history["groups"]:
            result = group["metrics"].get(metric, {})
            groups[metric].append([text(group["label"]), f'{group["users"]:,}', f'{group["candidates"]:,}', f'{group["targets"]:,}',
                percent(result.get("item_rate")), percent(result.get("category_affinity")), interval(result or None)])
    group_headings = ("训练期不同视频", "用户", "候选", "目标", "视频基线", "分类偏好", "差值与区间")
    tiles = "".join(f'<div><dt>{label}</dt><dd>{counts[key]:,}</dd></div>' for key, label in COUNT_LABELS.items())
    group_tables = "".join(f'<h3>{METRICS[key]}</h3>{table(group_headings, group_rows)}' for key, group_rows in groups.items())
    identities = "".join(f"<dt>{label}</dt><dd><code>{text(source[key])}</code></dd>" for key, label in (
        ("dataset_version", "数据版本"), ("benchmark_version", "实验版本"), ("snapshot_sha256", "快照 SHA256"),
        ("benchmark_manifest_sha256", "实验清单 SHA256"), ("protocol_fingerprint", "协议指纹")))
    limitations = "".join(f"<li>{text(line)}</li>" for line in manifest["limitations"])
    return f"""<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{TITLE}</title>
<style>
:root{{color:#203242;background:#fff;font:15px/1.65 system-ui,"Microsoft YaHei",sans-serif}}
body{{margin:32px auto;max-width:960px;padding:0 22px}}
h1,h2,h3{{line-height:1.25}} h1{{font-size:clamp(22px,4vw,30px)}} h2{{margin-top:32px;font-size:20px}} h3{{font-size:16px}}
.numbers{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:22px 0}}
.numbers>div{{padding:10px 12px;background:#edf4f5;border-radius:6px}}
.numbers dd{{font-size:21px;font-weight:650;margin:3px 0 0}}
.table-wrap{{overflow-x:auto}} table{{width:100%;border-collapse:collapse;font-size:14px;font-variant-numeric:tabular-nums}}
th,td{{padding:7px 8px;border-bottom:1px solid #d6e1e6;text-align:right;white-space:nowrap}}
th:first-child{{text-align:left}} thead{{background:#edf4f5}} small{{color:#526776}}
.identity{{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:7px 14px}}
.identity dd{{margin:0;overflow-wrap:anywhere}} code{{font-size:.88em}}
@media(max-width:620px){{.numbers{{grid-template-columns:repeat(2,minmax(0,1fr))}}.identity{{display:block}}.identity dd{{margin-bottom:9px}}}}
@media print{{body{{margin:0;padding:0}}.table-wrap{{overflow:visible}}tr{{break-inside:avoid}}h2,h3{{break-after:avoid}}}}
</style></head>
<body><main>
<header><h1>{TITLE}</h1><p>PulseLens · 固定实验 {text(source["benchmark_version"])}</p></header>
<dl class="numbers">{tiles}</dl>
<section><h2>评估口径</h2>
<p>切点为 {text(recipe["cutoff_day"])} 00:00（{text(recipe["timezone"])}）。{text(recipe["train"])}。{text(recipe["test"])}。</p>
<p>{text(recipe["candidates"])}。纳入条件为{text(recipe["eligible"])}。有效观看定义为{text(recipe["relevance"])}。</p>
<p>随机测试原始范围为 {counts["random_test_rows"]:,} 条观测、{counts["random_test_users"]:,} 位用户。按顺序排除历史不足 {counts["excluded_history_users"]:,} 人、候选太少 {counts["excluded_small_pool_users"]:,} 人和标签单一 {counts["excluded_single_label_users"]:,} 人。</p>
<p>{text(recipe["metrics"])}区间基于 {recipe["bootstrap_samples"]:,} 次配对用户重采样，差值为分类偏好减视频基线，单位为百分点。</p></section>
<section><h2>总体排序结果</h2>{table(("基线", *METRICS.values()), overall)}
<h3>总体配对差值</h3>{table(("指标", "差值与 95% 配对区间"), overall_intervals)}</section>
{shuffle_section(control)}
{ranking_change_section(history)}
{entry_component_section(history["entry_components"])}
{ndcg_section(ndcg)}
<section><h2>训练历史分组诊断</h2>
<p>按切点前常规推荐中曝光过的不同视频数分组。各组表格中的差值与区间均以百分点显示。</p>
{group_tables}<p>{conclusion}</p></section>
<section><h2>来源与适用范围</h2><dl class="identity">{identities}</dl><ul>{limitations}</ul></section>
</main></body></html>""".encode("utf-8")


def csv_tables(manifest, history, source, ndcg):
    video, category = manifest["models"]
    paired = manifest["paired"]["metrics"]
    overall = [{**source, "metric": name, "item_rate": video[key], "category_affinity": category[key],
        **{field: paired.get(key, {}).get(field) for field in INTERVAL_KEYS}} for key, name in METRICS.items()]
    groups = []
    for group in history["groups"]:
        for key in kuairand_history.METRICS:
            values = group["metrics"].get(key, {})
            groups.append({**source, "history_group": group["id"], "users": group["users"],
                "candidates": group["candidates"], "targets": group["targets"], "metric": METRICS[key],
                **{field: values.get(field) for field in ("item_rate", "category_affinity", *INTERVAL_KEYS)}})
    metrics = ["metric", "item_rate", "category_affinity", *INTERVAL_KEYS]
    method = {**source, **{key: ndcg[key] for key in ("users", "bootstrap_samples", "seed", "confidence_level")}}
    scores = ["item_rate", "category_affinity", *INTERVAL_KEYS]
    pool_fields = ["min_candidates", "max_candidates", "candidates", "targets"]
    pool_rows = ({**method, **group, **(group["ndcg"] or {})} for group in ndcg["candidate_groups"])
    contrasts = ndcg["candidate_contrasts"]
    contrast_method = {**source, **{k: v for k, v in contrasts.items() if k != "rows"}}
    contrast_fields = ["larger_group", "smaller_group", "larger_users", "smaller_users", *INTERVAL_KEYS]
    contrast_rows = ({**contrast_method, **row} for row in contrasts["rows"])
    cutoff_rows = ({**method, **row} for row in ndcg["rows"])
    bands = [{**method, "row_type": "band", **row} for row in ndcg["segments"]]
    total = ndcg["rows"][-1]
    bands.append({**method, "row_type": "total", "first_rank": 1, "last_rank": total["k"], **total})
    components = history["entry_components"]
    component_source = {**source, "group_users": components["group_users"], "cohort_users": components["cohort_users"]}
    contrast_row = {**source, **components["paired_contrast"]}
    return {"overall.csv": robustness_report.csv_bytes(overall, [*source, *metrics]),
        "entry-contrast.csv": robustness_report.csv_bytes([contrast_row], list(contrast_row)),
        "entry-components.csv": robustness_report.csv_bytes(
            ({**component_source, **row} for row in components["rows"]),
            [*component_source, "component", "label", "group_mean", "cohort_contribution"]),
        "ranking-changes.csv": robustness_report.csv_bytes(
            ({**source, "cohort_users": history["users"], **row} for row in history["ranking_changes"]),
            [*source, "cohort_users", "change_type", "label", "users", "improved", "declined", "tied",
             "mean_difference", "positive_contribution", "negative_contribution", "net_contribution"]),
        "ndcg-candidate-groups.csv": robustness_report.csv_bytes(pool_rows, [*method, *pool_fields, *scores]),
        "ndcg-candidate-contrasts.csv": robustness_report.csv_bytes(contrast_rows, [*contrast_method, *contrast_fields]),
        "history-groups.csv": robustness_report.csv_bytes(groups, [*source, "history_group", "users", "candidates", "targets", *metrics]),
        "ndcg-cutoffs.csv": robustness_report.csv_bytes(cutoff_rows, [*method, "k", *scores]),
        "ndcg-rank-bands.csv": robustness_report.csv_bytes(bands, [*method, "row_type", "first_rank", "last_rank", *scores])}


def bundle(version, manifest, history, users, source, ndcg, control=None):
    evidence = benchmark.bundle(version)
    with zipfile.ZipFile(io.BytesIO(evidence)) as archive:
        if hashlib.sha256(archive.read("manifest.json")).hexdigest() != source["benchmark_manifest_sha256"]:
            raise ValueError("生成报告包时实验清单已变化。")
    files = {"report.html": html_report(manifest, history, source, ndcg, control), **csv_tables(manifest, history, source, ndcg),
             "history-users.csv": kuairand_history.export(history, users), "benchmark-evidence.zip": evidence}
    if control is not None:
        files["profile-shuffle.json"] = benchmark.json_bytes(control)
        control_source = {**source, "control_sha256": control["control_sha256"]}
        rows = []
        for block_id, block in enumerate(control["blocks"], start=1):
            for i, (user, scores) in enumerate(zip(block["users"], block["ndcg"], strict=True)):
                other = sum(v for j, v in enumerate(scores) if i != j) / (len(scores) - 1)
                rows.append({**control_source, "block": block_id, "user_id": user, "training_videos": block["training_videos"][i],
                             "item_rate": block["item_rate"][i], "own": scores[i], "shuffled": other, "difference": scores[i] - other})
        files["profile-shuffle-users.csv"] = robustness_report.csv_bytes(rows, list(rows[0]))
    checksums = {name: {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)} for name, data in files.items()}
    files["checksums.json"] = benchmark.json_bytes({"source": source, "files": checksums})
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)
    return stream.getvalue()
