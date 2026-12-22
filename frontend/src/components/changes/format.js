import { number } from '../../api.js'

export const metrics = {
  completion_rate:'完播率', effective_rate:'有效播放率', like_rate:'点赞率',
  avg_watch_time:'平均观看时长', views:'播放量',
}
export const dimensions = {duration:'视频时长', category:'主分类', exposure_policy:'曝光方式'}
export const modes = {auto:'自动对比', halves:'前后半段', previous:'上一等长区间'}
export const templates = {brief:'洞察简报', audit:'复算详表'}

export function formula(data) {
  return {
    completion_rate:'观看比例 ≥ ' + +(data.filters.completion_threshold * 100).toFixed(8) + '% 的条数 ÷ 观看比例已知条数',
    effective_rate:'观看超过 3 秒的条数 ÷ 全部记录数',
    like_rate:'点赞条数 ÷ 点赞状态已知条数',
    avg_watch_time:'观看总秒数 ÷ 观看时长已知条数，保留重复播放',
    views:'统计实际观测到的记录条数，保留重复播放',
  }[data.metric]
}
export function value(n, metric, change=false) {
  if (n == null) return '—'
  const sign = change && n > 0 ? '+' : ''
  if (metric === 'views') return sign + number(n)
  const seconds = metric === 'avg_watch_time'
  const scaled = seconds ? n : n * 100
  const small = Math.abs(scaled) < .005 && scaled !== 0
  return sign + (small ? scaled.toPrecision(2) : scaled.toFixed(2)) +
    (seconds ? ' 秒' : change ? ' 个百分点' : '%')
}
export function fraction(item, metric) {
  if (!item.rows) return '无记录'
  if (metric === 'views') return number(item.rows) + ' 条'
  const total = metric === 'avg_watch_time' ? Number(item.numerator.toFixed(6)) : number(item.numerator)
  return total + ' / ' + number(item.denominator)
}
export const range = item => item.start === item.end ? item.start : item.start + ' 至 ' + item.end
export function warning(data) {
  if (!data.windows.length) return data.mode === 'halves' ? '前后半段至少需要两个时期。可改用上一等长区间。' : '已到时间起点，没有上一等长区间。'
  if (data.windows.some(w => !w.rows)) return '其中一个区间没有观测记录，无法计算变化。'
  if (data.delta == null) return '其中一个区间没有可用分母，无法计算变化。'
  return [
    data.windows.some(w => w.small) && '样本不足，每期至少需要 ' + data.rules.min_sample + ' 条有效样本。',
    data.windows.some(w => w.observed < w.length) && '区间内有缺失期，未补零。',
  ].filter(Boolean).join('')
}
export function anomalyRule(data) {
  const r = data.rules, m = data.metric
  const floor = m === 'views' ? r.count_floor + ' 条或中位数的 ' + r.count_fraction * 100 + '% 中的较大值'
    : m === 'avg_watch_time' ? r.seconds_floor + ' 秒' : r.rate_floor * 100 + ' 个百分点'
  return '取此前 ' + r.history + (data.source.weekly ? ' 周' : ' 天') + '内至少 ' + r.min_history +
    ' 个合格观测期的中位数。偏离量超过 ' + r.mad_factor.toFixed(4) +
    ' 倍绝对中位差与下限的较大值时标记异常。下限为 ' + floor + '。当期与参照期均需至少 ' +
    r.min_sample + ' 条有效样本。仅提示波动，不推断因果。'
}
export function status(point) {
  if (point.small) return '样本不足'
  if (point.flag == null) return '历史不足'
  return point.flag ? '异常波动' : '未见异常'
}
