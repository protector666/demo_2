import { number } from './api.js'
import { warning, value } from './components/changes/format.js'

export const insightMetrics = {
  completion_rate:'近似完播率', effective_rate:'有效观看率', avg_watch_time:'平均观看时长',
}

// Use the audited window aggregates. Rounded daily rates are not additive.
export function assessChange(report, snapshot, metric) {
  if (!report || report.source?.dataset_id !== snapshot.id ||
      report.source.version !== snapshot.version || report.rows !== snapshot.rows ||
      report.metric !== metric || report.group_by !== 'duration' || report.comparison !== 'auto') {
    return {reason:'洞察与当前概览的版本或范围不一致，请刷新工作台。'}
  }
  const reason = warning(report)
  if (reason) return {reason}
  if (report.windows.length !== 2 || !Number.isFinite(report.delta) ||
      report.windows.some(w=>!w.denominator || !Number.isFinite(w.value) || w.denominator < report.rules.min_sample)) {
    return {reason:'两期有效样本不足，暂不比较。'}
  }
  const [first, last] = report.windows
  if (Math.abs(last.value-first.value-report.delta)>1e-8) return {reason:'区间差值无法核对，请重新读取。'}
  const total = report.groups.reduce((sum,g)=>sum+g.contribution,0)
  if (!report.groups.length || !Number.isFinite(total) || Math.abs(total-report.delta)>1e-8) {
    return {reason:'分组贡献与总变化无法核对，请重新读取。'}
  }
  const peak = Math.max(...report.groups.map(g=>Math.abs(g.contribution)))
  const groups = report.groups.map(g=>({
    ...g,
    width:peak ? 50*Math.abs(g.contribution)/peak : 0,
    split:report.diagnostics?.decomposition?.rows.find(r=>r.label===g.label),
  }))
  return {groups, odd:report.mode==='halves' && report.length%2===1}
}

export function contributionNote(row, metric) {
  if (!row.before.denominator || !row.after.denominator) return '仅一期有有效观测，不能推断该组自身变化。'
  if (row.before.small || row.after.small) return '该组有效样本偏少，仅列出贡献供核对。'
  if (!row.split) return '贡献按各组分子占当期总分母的差计算。'
  const signed = n => value(n,metric,true)
  return '组内变化 '+signed(row.split.within)+'，样本占比变化 '+signed(row.split.mix)+'。'
}

export function evidenceNote(report) {
  const { paired, exposure_days: days } = report.diagnostics || {}
  if (days?.some(d=>d.standard!==d.shared || d.random!==d.shared)) {
    return '两种曝光的观测日期不完全重合。建议分别筛选常规推荐和随机曝光再比较。'
  }
  if (!paired?.shared) return '两期没有共同有效用户，无法进行同用户复核。'
  const count = number(paired.shared)+' 位共同用户'
  if (!paired.interval) return count+'，样本不足，未估计配对区间。'
  const [lo,hi] = paired.interval
  const signed = n => value(n,report.metric,true)
  const direction = lo<=0 && hi>=0 ? '区间含零，方向未确定。' : '仅描述共同用户。'
  return count+'，人均变化 '+signed(paired.delta)+'。95% 配对区间 '+signed(lo)+' 至 '+signed(hi)+'，'+direction
}

export function periodSpan(win) {
  const week = win.start.startsWith('week_')
  if (week) return '第 '+win.start.slice(-2)+(win.start===win.end?'':'–'+win.end.slice(-2))+' 周'
  if (win.start===win.end) return win.start
  const sameYear = win.start.slice(0,4)===win.end.slice(0,4)
  return win.start+' 至 '+(sameYear?win.end.slice(5):win.end)
}
