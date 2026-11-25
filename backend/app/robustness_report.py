"""Portable thesis tables and a readable report from frozen subgroup results."""
import csv
import html
import io
import json
import re


def safe_cell(value):
    # Keep numeric negatives numeric; only untrusted text can activate formulas.
    if isinstance(value, str):
        value = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]','',value)
        if value.lstrip().startswith(('=', '+', '-', '@')):
            return "'"+value
    return value


def csv_bytes(rows, headers):
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, fieldnames=headers, lineterminator='\n')
    writer.writeheader()
    for row in rows:
        writer.writerow({key: safe_cell(row.get(key)) for key in headers})
    return stream.getvalue().encode('utf-8-sig')


def tables(study):
    common = {'study_id': study['id'], 'source_study_id': study['source_study']['id'],
        'source_manifest_sha256': study['source_study']['manifest_sha256'],
        'protocol_fingerprint': study['protocol_fingerprint'], 'recipe_fingerprint': study['recipe_fingerprint'],
        'value_unit': 'ratio; differences are absolute ratios, multiply by100 for percentage points'}
    definitions, summary, seeds = [], [], []
    for dimension in study['dimensions']:
        for group in dimension['groups']:
            identity = {'dimension_id': dimension['id'], 'dimension_label': dimension['label'],
                'unit': dimension['unit'], 'user_overlap': dimension['user_overlap'],
                'fit_partition': dimension['fit_partition'], 'group_id': group['id'], 'group_label': group['label'],
                'definition_json': json.dumps(group['definition'],ensure_ascii=False,sort_keys=True,separators=(',',':')),
                'n_users': group['n_users'], 'n_targets': group['n_targets'], 'low_support': group['low_support'],
                'target_user_sha256': group['target_user_sha256'], **common}
            definitions.append(identity)
            for metric in ('recall','ndcg'):
                summary.append({**identity, 'metric': metric,
                    **{f'{role}_{field}': group['aggregate'][role][metric][field]
                       for role in ('baseline','reranked','difference') for field in ('mean','std')}})
                for run in group['runs']:
                    pair = run['paired']['metrics'][metric]
                    seeds.append({**identity, 'metric': metric, 'seed': run['seed'],
                        'baseline': run['baseline'][metric], 'reranked': run['reranked'][metric],
                        'difference': pair['difference'], 'ci_lower': pair['ci_lower'], 'ci_upper': pair['ci_upper'],
                        'interval_excludes_zero': pair['interval_excludes_zero'],
                        'baseline_hit_count': run['hit_counts']['baseline'], 'reranked_hit_count': run['hit_counts']['reranked'],
                        'no_observed_hits': run['diagnostics']['no_observed_hits'],
                        'degenerate_interval': None if pair['ci_lower'] is None else pair['ci_lower']==pair['ci_upper'],
                        'paired_users': run['paired']['paired_users'], 'bootstrap_seed': run['paired']['bootstrap_seed'],
                        'bootstrap_samples': run['paired']['bootstrap_samples'], 'direction': run['paired']['direction']})
    return definitions, summary, seeds


def percent(value):
    return '—' if value is None else f'{value*100:.4f}%'


def points(value):
    return '—' if value is None else f'{value*100:+.4f}'


def mean_sd(value):
    return '—' if value['mean'] is None else f"{percent(value['mean'])} ± {value['std']*100:.4f}个百分点"


def report_sections(study):
    _, _, rows = tables(study)
    defined = [row for row in rows if row['difference'] is not None]
    excludes = sum(row['interval_excludes_zero'] is True for row in defined)
    overall_pairs = [value for run in study['overall']['runs'] for value in run['paired']['metrics'].values() if value['difference'] is not None]
    overall_excludes = sum(pair['interval_excludes_zero'] is True for pair in overall_pairs)
    parent = study['source_study']
    source_quality = study.get('source_quality', {})
    source_status = source_quality.get('status', '未提供')
    verified = source_quality.get('upstream_verified') is True
    sections = [
        ('研究范围', [
            f"固定数据版本 {study['dataset_version']}；测试用户{study['counts']['test_users']}位，用户—目标对{study['counts']['target_events']}个，训练候选视频{study['counts']['candidate_items']}个。",
            f"复用多样性研究 {parent['id']} 的三个既有模型种子42、7、2026及已选定的测试列表，没有重新训练、重排、搜索测试参数或改变目标资格。",
            '本报告是既有测试结果的探索性分组诊断；目标数量分组直接描述事后难度，不能作为部署时可用的用户特征。']),
        ('分组与分母', [
            '用户活跃度以训练曝光事件数计数，在全部训练用户上拟合线性四分位；同边界值统一归入上边界包含的较低桶，重复边界可产生空桶。',
            f"活跃度拟合用户{study['grouping']['activity']['fit_users']}位；最小值/25%/50%/75%/最大值为{json.dumps(study['grouping']['activity']['quantiles'],ensure_ascii=False)}次曝光事件。",
            '视频时长先取每个训练目录视频在训练日志中的有效正时长中位数，再对这些视频中位数无权重拟合四分位；缺失或非正时长另列未知组。绝不读取测试事件中的时长来分桶。',
            f"时长拟合已知视频{study['grouping']['duration']['known_items']}个，未知视频{study['grouping']['duration']['unknown_items']}个；最小值/25%/50%/75%/最大值为{json.dumps(study['grouping']['duration']['quantiles'],ensure_ascii=False)}秒。",
            '活跃度和目标数量按用户互斥分组；时长按用户—目标对分组，一个用户可能出现在多个时长组。时长组的用户数量之和不能当作不同用户总数。',
            '时长分组仍使用原来的完整Top10列表与K=10，只将相关目标替换为该时长组的目标子集；Recall分母为子集目标数，NDCG理想排序长度为min(10,子集目标数)。其他时长目标不计作该组命中，不把原全目标指标直接切片充数。',
            '未知组及空桶保留；空组指标和区间为null，表中显示“—”，不伪造零成绩。n<30仅表示样本较少，不自动删除结果，也不保证n≥30的结论稳定。']),
        ('总体背景', [
            f"父研究原排序Recall@10 {mean_sd(study['overall']['aggregate']['baseline']['recall'])}，所选重排 {mean_sd(study['overall']['aggregate']['reranked']['recall'])}。",
            f"父研究原排序NDCG@10 {mean_sd(study['overall']['aggregate']['baseline']['ndcg'])}，所选重排 {mean_sd(study['overall']['aggregate']['reranked']['ndcg'])}。",
            f'总体准确性{len(overall_pairs)}个逐种子用户配对区间中，{overall_excludes}个不包含零。总体类别/作者多样性的描述性变化见父研究，不能将完整列表的多样性误称为某一目标时长的推荐多样性。']),
        ('统计解释', [
            f"本报告共有{len(defined)}个非空的逐组、逐种子、逐指标95%用户配对区间，其中{excludes}个不包含零。该计数描述本次结果，不构成经过多重比较校正的显著性发现。",
            '每个种子在组内对相同用户的“重排−原排序”差值进行2000次百分位bootstrap，重采样种子1729；不能把三种子中重复的用户当作三倍独立样本。',
            '汇总均值与样本标准差只跨三个模型种子，标准差不是置信区间。目标子集与用户宏平均使不同时长组不可简单加权回总体；不得用某个最有利分组替代总体结论。',
            '即使用户数达到30，稀疏命中或每位用户差值相同也可能产生零宽区间；没有观察到命中或差值波动，不等于证明总体效果相同。逐种子CSV单独标记无观察命中及退化区间。',
            '全部分组均为探索性诊断，未作多重比较校正。区间不覆盖来源缺陷、全部训练随机性或曝光策略不确定性；没有因果去偏、线上CTR、用户满意度或稳定分组收益结论。']),
        ('来源与复现', [
            f"研究标识 {study['id']}；源研究SHA256 {parent['manifest_sha256']}；源研究配方 {parent['recipe_fingerprint']}。",
            f"评价协议 {study['protocol_fingerprint']}；分组配方 {study['recipe_fingerprint']}；快照 {study['snapshot_sha256']}。",
            '完整包包含报告、原始比例单位CSV、分组定义、逐用户分析凭证、训练拟合数组、源研究清单及源逐用户结果。CSV空字段表示null，负差值保持数值，文本单元格防止公式执行。',
            f"固定版本来源状态：{source_status}；上游核验标记：{'是' if verified else '未核验'}。本报告仅分析数据源{study['dataset_id']}，不合并跨平台ID；离线分组结果不构成线上CTR证据。复核组别不需要模型推理；若需独立重算原候选排序，可另取父研究的完整模型包。"])]
    return sections


def build_reports(study):
    definitions, summary, seeds = tables(study)
    sections = report_sections(study)
    md = ['# 短视频推荐效果：分组稳健性实验报告', '']
    parts = ['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>分组稳健性实验报告</title>',
        '<style>body{font:14px/1.8 "Microsoft YaHei",Arial,sans-serif;color:#1e293b;background:#f5f7fb;margin:0}main{max-width:1120px;margin:32px auto;padding:32px;background:white}h1{font-size:26px;color:#151b35}h2{margin-top:30px;font-size:19px;border-bottom:2px solid #6860ef;padding-bottom:6px}table{border-collapse:collapse;width:100%;font-size:12px;margin:16px 0}th,td{border:1px solid #dce1eb;padding:9px;text-align:left;vertical-align:top}th{background:#f1f3fa}p{overflow-wrap:anywhere}.small{color:#64748b} @media(max-width:700px){main{margin:0;padding:16px}.scroll{overflow:auto}table{min-width:750px}} @media print{@page{size:A4 landscape;margin:14mm}body{background:white}main{margin:0;padding:0;max-width:none}h2{break-after:avoid}tr{break-inside:avoid}thead{display:table-header-group}}</style><main><h1>短视频推荐效果：分组稳健性实验报告</h1>']
    for title, paragraphs in sections:
        md += [f'## {title}', '', *[paragraph+'\n' for paragraph in paragraphs]]
        parts.append(f'<h2>{html.escape(title)}</h2>')
        parts.extend(f'<p>{html.escape(paragraph)}</p>' for paragraph in paragraphs)
    for dimension in study['dimensions']:
        title = dimension['label']+'：三种子汇总'
        headers = ['分组','用户数','目标对数','支持提示','指标','原排序均值±标准差','重排均值±标准差','平均差值（百分点）']
        rows = []
        for group in dimension['groups']:
            for metric in ('recall','ndcg'):
                rows.append([group['label'],group['n_users'],group['n_targets'],
                    '空组' if not group['n_users'] else '样本较少' if group['low_support'] else '仍需谨慎解释',
                    'Recall@10' if metric=='recall' else 'NDCG@10',
                    mean_sd(group['aggregate']['baseline'][metric]),mean_sd(group['aggregate']['reranked'][metric]),
                    points(group['aggregate']['difference'][metric]['mean'])])
        md += [f'## {title}', '', '| '+' | '.join(headers)+' |', '| '+' | '.join('---' for _ in headers)+' |']
        for row in rows:
            md.append('| '+' | '.join(str(value).replace('|','\\|').replace('\n',' ') for value in row)+' |')
        md.append('')
        parts += [f'<h2>{html.escape(title)}</h2>', '<div class="scroll"><table><thead><tr>',
            *[f'<th>{html.escape(str(value))}</th>' for value in headers], '</tr></thead><tbody>']
        for row in rows:
            parts += ['<tr>', *[f'<td>{html.escape(str(value))}</td>' for value in row], '</tr>']
        parts.append('</tbody></table></div>')
        title = dimension['label']+'：逐种子配对区间'
        headers = ['分组','模型种子','指标','差值（百分点）','95%下界（百分点）','95%上界（百分点）','解释提示']
        detailed = []
        for group in dimension['groups']:
            for run in group['runs']:
                for metric in ('recall','ndcg'):
                    pair = run['paired']['metrics'][metric]
                    warning = ('空组' if not group['n_users'] else '未观察到命中' if run['diagnostics']['no_observed_hits']
                        else '区间退化' if pair['ci_lower']==pair['ci_upper'] else '样本较少' if group['low_support'] else '探索性区间')
                    detailed.append([group['label'],run['seed'],'Recall@10' if metric=='recall' else 'NDCG@10',
                        points(pair['difference']),points(pair['ci_lower']),points(pair['ci_upper']),warning])
        md += [f'## {title}', '', '| '+' | '.join(headers)+' |', '| '+' | '.join('---' for _ in headers)+' |']
        for row in detailed:
            md.append('| '+' | '.join(str(value).replace('|','\\|').replace('\n',' ') for value in row)+' |')
        md.append('')
        parts += [f'<h2>{html.escape(title)}</h2>', '<div class="scroll"><table><thead><tr>',
            *[f'<th>{html.escape(str(value))}</th>' for value in headers], '</tr></thead><tbody>']
        for row in detailed:
            parts += ['<tr>',*[f'<td>{html.escape(str(value))}</td>' for value in row],'</tr>']
        parts.append('</tbody></table></div>')
    parts.append('<p class="small">完整逐种子区间见group-runs.csv；完整逐用户依据见groups-evidence.json。报告所有差值方向均为重排减原排序。</p></main></html>')
    return {'report.md':'\n'.join(md).encode('utf8'), 'report.html':''.join(parts).encode('utf8'),
        'groups.csv':csv_bytes(definitions,list(definitions[0])),
        'group-summary.csv':csv_bytes(summary,list(summary[0])),
        'group-runs.csv':csv_bytes(seeds,list(seeds[0]))}
