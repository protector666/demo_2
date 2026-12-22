export const modelNames = {popularity:'热门推荐',raw:'BPR 观看基线',multi:'BPR 多行为'}

export function decision(summary) {
  const ci = summary.interval
  if (!ci) return '人数不足或差值恒定，无法估计区间'
  if (ci[0]<=0 && ci[1]>=0) return '区间包含零，收益方向仍不确定'
  if (ci[1]<0) return '配对区间低于零，观察到退化'
  if (!summary.all_positive) return '平均差值为正，种子间方向不一致'
  return '三个种子均提高，配对区间高于零'
}

// All rows share a symmetric domain in percentage points.
export function comparisonLines(pair, key) {
  const rows = pair.seeds.map(s=>({seed:s.seed,...s.metrics[key]}))
  rows.push({seed:null,...pair.metrics[key]})
  const limit = Math.max(.001, Math.ceil(1000*Math.max(...rows.flatMap(
    row=>[row.delta,...(row.interval||[])].map(Math.abs))))/1000)
  const at = n=>50 + 50*n/limit
  return {limit, rows:rows.map(r=>({
    ...r, x:at(r.delta), left:r.interval && at(r.interval[0]),
    width:r.interval && at(r.interval[1])-at(r.interval[0])
  }))}
}

export function measurementRows(timing, key) {
  const rows=Object.entries(timing.summary).map(([name,values])=>({
    name,...values[key], amortized:values.amortized_ms,
    samples:timing.rounds.map(batch=>batch.find(r=>r.model===name)[key+'_ns']/1e6)
  }))
  const max=Math.max(...rows.map(r=>r.max_ms))
  return rows.map(row=>({...row, positions:row.samples.map(ms=>100*ms/max), center:100*row.median_ms/max}))
}

export function pairedIds(settings, seed, groups) {
  const ids=['raw','multi'].map(key=>settings.find(s=>s.seed===seed&&s.variant===key)?.id)
  return groups.some(group=>ids.every(id=>id&&group.rows.some(r=>r.id===id))) ? ids : []
}
