import { algorithmLabel } from './api.js'
import { trainingVariantLabel } from './studies.js'

export function experimentPreview(row) {
  const config = row.config || {}
  const variant = trainingVariantLabel(row) || config.matched_variant || config.ablation_variant
  const title = [algorithmLabel(row.algorithm), variant].filter(Boolean).join(' · ')
  const score = rankingPercent(row.metrics?.ndcg)
  return [title, config.seed ?? '—', config.dataset_version || '未记录',
    config.top_k && score !== '—' ? score+' @'+config.top_k : score]
}

export function protocolFingerprint(experiment) {
  const config = experiment?.config?.protocol_fingerprint
  const protocol = experiment?.config?.evaluation_protocol?.fingerprint
    || (typeof experiment?.protocol === 'object' ? experiment.protocol?.fingerprint : null)
  if (config && protocol && config !== protocol) return ''
  return typeof (config || protocol) === 'string' ? (config || protocol).trim() : ''
}

export function comparisonMismatches(experiments) {
  if (!experiments.length) return []
  const reasons = []
  const checks = [
    ['数据源', experiment => experiment.dataset_id],
    ['数据版本', experiment => experiment.config?.dataset_version],
    ['Top-K', experiment => experiment.config?.top_k],
    ['协议指纹', protocolFingerprint],
  ]
  for (const [label, read] of checks) {
    const values = experiments.map(read)
    if (values.some(value => value == null || value === '')) reasons.push(`${label}凭证缺失`)
    else if (new Set(values.map(value => String(value))).size > 1) reasons.push(`${label}不同`)
  }
  if (experiments.some(experiment => experiment.status !== 'completed')) reasons.push('存在未完成实验')
  return reasons
}

export function rankingPercent(value) {
  return value == null || !Number.isFinite(Number(value)) ? '—' : `${(Number(value) * 100).toFixed(3)}%`
}

export function intervalText(interval) {
  if (!Array.isArray(interval) || interval.length !== 2 || interval.some(value => value == null || !Number.isFinite(Number(value)))) return '未保存'
  return `${rankingPercent(interval[0])} – ${rankingPercent(interval[1])}`
}

export function percentagePoints(value) {
  if (value == null || !Number.isFinite(Number(value))) return '—'
  const numeric = Number(value) * 100
  return `${numeric > 0 ? '+' : ''}${numeric.toFixed(3)} 个百分点`
}

export const rankingAlgorithms = [
  ['popularity','热门推荐','按训练正反馈次数排序，作为非个性化对照'],
  ['itemknn','ItemKNN','依据看过的内容寻找相似视频'],
  ['bpr','BPR-MF','用隐式反馈学习用户与视频偏好'],
  ['hybrid','混合推荐','组合相似度、热度和个人类别偏好'],
  ['lightgbm_rank','LightGBM 排序','在训练段内构造排序样本，需可选依赖'],
  ['diverse','多样性重排','在混合推荐前 100 条中减少类别和作者重复'],
]

export function reusable(row) {
  const c = row?.config
  return rankingAlgorithms.some(([id]) => id === row?.algorithm)
    && (!c?.ablation_variant || c.ablation_variant === 'raw')
    && Number.isInteger(c?.top_k) && c.top_k >= 1 && c.top_k <= 100
    && Number.isInteger(c.seed) && c.seed >= 0 && c.seed <= 2147483647
}

export function filterRecords(rows, {algorithm, seed, query, order}) {
  const text = query.trim().toLowerCase().replace(/^#/, '')
  const filtered = rows.filter(row => (!algorithm || row.algorithm === algorithm)
    && (seed === '' || row.config?.seed === Number(seed))
    && [row.id, row.name, algorithmLabel(row.algorithm), trainingVariantLabel(row)]
      .some(value => String(value ?? '').toLowerCase().includes(text)))
  if (['recall','ndcg','coverage'].includes(order)) {
    filtered.sort((a,b) => (b.metrics?.[order] ?? -1) - (a.metrics?.[order] ?? -1))
  }
  return filtered
}
