import { algorithmLabel } from './api.js'
import { trainingVariantLabel } from './studies.js'

export const axes = {
  activity: ['活跃天数', '训练期有观看记录的自然日数，按 UTC+8 统计。'],
  history: ['历史长度', '训练期所有曝光中不同视频的数量，包括未达到相关标准的观看。'],
  interest: ['兴趣集中度', '训练期最常见主分类占已知分类相关事件的比例。没有已知分类时单列。'],
}

export function experimentTitle(row) {
  const variant = trainingVariantLabel(row) || (row.algorithm === 'bpr' ? '观看基线' : '')
  return [algorithmLabel(row.algorithm), variant].filter(Boolean).join(' · ')
}

export function initialPair(records) {
  if (!records.length) return []
  const baseline = records.find(e => e.algorithm === 'popularity' && e.config.seed === 42)
    || records.find(e => e.algorithm === 'popularity')
    || records.find(e => e.algorithm === 'bpr' && !e.config.ablation_variant) || records[0]
  const remaining = records.filter(e => e.id !== baseline.id)
  const challenger = remaining.find(e => e.algorithm === 'bpr' && !e.config.ablation_variant && e.config.seed === baseline.config.seed)
    || remaining.find(e => e.algorithm !== baseline.algorithm && e.config.seed === baseline.config.seed)
    || remaining.find(e => e.config.ablation_variant === 'multi' && e.config.seed === baseline.config.seed)
    || remaining.find(e => e.config.seed === baseline.config.seed)
    || remaining.find(e => e.algorithm !== baseline.algorithm) || remaining[0]
  return challenger ? [baseline.id, challenger.id] : [baseline.id]
}

export function flowParts(c) {
  return [
    {label:'合格目标', count:c.target_events, key:'eligible'},
    {label:'训练目录外', count:c.cold_item_events, key:'cold'},
    {label:'其他排除', count:c.cold_user_events + c.seen_target_events + c.duplicate_target_events, key:'other'},
  ].map(row => ({...row, share:c.positive_events ? row.count / c.positive_events : null}))
}

// The same band thickness is used at both ends. Only the spacing changes.
export function flowPath(parts, i) {
  const size = 132
  const y = parts.slice(0, i).reduce((sum, p) => sum + (p.share || 0) * size, 0)
  const h = size * (parts[i].share || 0)
  const from = y + 34, to = y + i * 34
  return 'M0 ' + from + ' C90 ' + from + ' 90 ' + to + ' 180 ' + to +
    ' v' + h + ' C90 ' + (to+h) + ' 90 ' + (from+h) + ' 0 ' + (from+h) + ' Z'
}

export function points(value) {
  if (value == null) return '—'
  return (value > 0 ? '+' : '') + (value * 100).toFixed(3)
}

export function caseReason(reason) {
  switch (reason.method) {
    case 'item_similarity':
      return '相似来源 #' + reason.source + ' · 贡献 ' + reason.contribution.toFixed(3)
    case 'popularity_fallback': return '相似候选不足，按热度补位'
    case 'popularity': return '按训练热度优先推荐，已过滤看过的视频'
    case 'bpr_score':
      return '匹配分 ' + reason.affinity.toFixed(4) + ' · 视频偏置 ' + reason.bias.toFixed(4) +
        ' · 总分 ' + reason.score.toFixed(4)
    case 'hybrid': return '结合相似度、热度和分类偏好'
    case 'diverse': return '混合排序后按分类与作者重排'
    case 'lightgbm_rank': return 'LightGBM 特征评分排序'
    default: return '未核验逐项贡献'
  }
}
