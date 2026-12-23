export const phases = [
  {key:'fit_ms', label:'拟合', unit:'ms'},
  {key:'rank_ms', label:'整批排序', unit:'ms'},
  {key:'amortized_ms', label:'每人摊销', unit:'ms/人'}
]

export function defaults(plan) {
  return {gain:plan.minimum_delta*100, ...Object.fromEntries(phases.map(p=>[p.key,plan.budget[p.key]]))}
}

export function decisionFor(report, limits) {
  const {plan,windows,pooled}=report
  const valid = Number.isFinite(limits.gain) && limits.gain>=0 && limits.gain<=100 &&
    phases.every(p=>Number.isFinite(limits[p.key]) && limits[p.key]>0)
  if(!valid) return null
  const ci=pooled.ndcg.interval
  const adequate=!!ci && windows.length===plan.dates.length && windows.every((w,i)=>
    w.date===plan.dates[i] && w.users>=plan.minimum_users_per_window && w.metrics.ndcg.interval &&
    w.metrics.ndcg.seeds.length===plan.seeds.length && w.metrics.ndcg.seeds.every((s,j)=>s.seed===plan.seeds[j]))
  const positive=windows.flatMap(w=>w.metrics.ndcg.seeds).filter(s=>s.delta>0).length
  const consistent=positive===plan.seeds.length*plan.dates.length
  const meaningful=adequate && ci[0]>=limits.gain/100
  const costs=windows.map(w=>phases.map(p=>{
    const read=key=>p.key==='amortized_ms'?w.timing.summary[key].amortized_ms:
      w.timing.summary[key][p.key.slice(0,-3)].median_ms
    const value=read('multi'), cap=limits[p.key]
    return {...p,base:read('popularity'),value,cap,passed:Number.isFinite(value)&&value<=cap}
  }))
  const within=costs.flat().filter(c=>c.passed).length, checks=costs.flat().length
  const review=adequate && consistent && meaningful && within===checks
  const reason=!adequate?'合格人数不足或区间无法估计':!meaningful?
    (ci[1]<limits.gain/100?'区间上界低于最低收益':'区间下界未达到最低收益'):
    !consistent?'部分窗口或种子的收益未提升':within<checks?'存在超出预算的窗口':'满足复核条件，仍需人工评审'
  return {adequate,positive,consistent,meaningful,costs,within,checks,review,reason}
}

// Endpoints, zero and the active threshold stay on the same percentage-point axis.
export function windowPlot(report,gain) {
  const rows=[...report.windows.map(w=>({date:w.date,...w.metrics.ndcg})),report.pooled.ndcg]
  const values=rows.flatMap(r=>[r.delta,...(r.interval||[])]).map(x=>100*x)
  const min=Math.floor(Math.min(-.01,...values)*10)/10
  const max=Math.ceil(Math.max(.01,gain,...values)*10)/10
  const at=v=>100*(v-min)/(max-min)
  return {min,max,zero:at(0),gate:at(gain),rows:rows.map(r=>({...r,
    x:at(100*r.delta),left:r.interval&&at(100*r.interval[0]),
    width:r.interval&&at(100*r.interval[1])-at(100*r.interval[0])}))}
}
