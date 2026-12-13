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
