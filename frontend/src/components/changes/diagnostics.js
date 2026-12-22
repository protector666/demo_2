import { number, percent } from '../../api.js'
import { value } from './format.js'

export function waterfall(split, total) {
  const parts = [['组内变化',split.within], ['结构变化',split.mix]]
  if (!split.complete) parts.push(['单侧贡献',split.unmatched])
  let end = 0
  const steps = parts.map(([label,amount])=>{
    const start = end
    end += amount
    return {label, amount, start, end}
  })
  steps.push({label:'总变化', amount:total, start:0, end:total})
  const min = Math.min(0,...steps.map(s=>s.end))
  const max = Math.max(0,...steps.map(s=>s.end))
  const x = n => min === max ? 50 : 3 + (n-min)/(max-min)*94
  return steps.map(s=>({...s, left:x(Math.min(s.start,s.end)), width:Math.abs(x(s.end)-x(s.start)),
    connector:x(s.end), origin:x(0)}))
}

export function splitNote(split, metric) {
  if (!split.fixed) return '部分分组只有一期有有效样本。其贡献单列，不推算缺失组的指标或整体标准化值。'
  const [a,b] = split.fixed
  return '固定两期平均样本占比后，' + value(a,metric) + ' → ' + value(b,metric) +
    '。' + (split.reversal ? '各组变化方向均与总体相反。' : split.sufficient ? '' : '部分分组样本不足，不判断反转。')
}

export function pairedValue(n, metric, signed=false) {
  if (n == null) return '—'
  if (metric !== 'views') return value(n,metric,signed)
  return (signed && n>0 ? '+' : '') + n.toFixed(2) + ' 条/人'
}

export function coverageText(pair) {
  return '两期共有 ' + number(pair.shared) + ' 位有效用户，分别覆盖基准期 ' + number(pair.users[0]) +
    ' 人中的 ' + percent(pair.coverage[0]) + ' 和对比期 ' + number(pair.users[1]) + ' 人中的 ' + percent(pair.coverage[1]) + '。'
}

export function intervalText(pair, metric) {
  if (!pair.shared) return '两期没有共同有效用户，无法比较。'
  if (!pair.interval) return '共同有效用户少于 ' + pair.min_users + ' 人，仅展示观测值。'
  const [lo,hi] = pair.interval
  const band = pairedValue(lo,metric,true) + ' 至 ' + pairedValue(hi,metric,true)
  return '95% 置信区间为 ' + band + '。' + (lo<=0 && hi>=0 ? '区间包含零，变化方向尚不确定。' : '')
}

export function supportText(days) {
  if (!days.length) return ''
  return '有效观测天数（常规 / 随机 / 共同）' +
    days.map((d,i)=>(i?'对比期 ':'基准期 ') + [d.standard,d.random,d.shared].join(' / ')).join('，') +
    '。' + (days.some(d=>d.standard!==d.shared || d.random!==d.shared) ? '包含单侧观测日，结论受日期覆盖影响。' : '')
}
