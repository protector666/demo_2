export const names = {
  two:'每 2 周', four:'每 4 周', eight:'每 8 周', frozen:'不再重训', recent:'近期热度'
}

export function schedule(report, focus, budget) {
  const scope = focus === -1 ? report.pooled : report.windows[focus]
  const cap = budget === '' || budget == null ? null : Number(budget)
  const valid = cap === null || (Number.isFinite(cap) && cap >= 0)
  const rows = Object.entries(names).map(([id,name])=>{
    const cost=report.costs[id]
    const ends=report.plan.policies[id]
    const cells=report.plan.windows.map(([start],i)=>{
      const end=start-1
      const trained=id==='recent'?null:Math.max(12,...ends.filter(v=>v<=end))
      return {end,trained,due:trained===end,ms:cost.windows_ms[i]}
    })
    const within=valid&&(cap===null||cost.median_ms<=cap*1000)
    return {id,name,cells,cost,within,count:ends.length,...scope.arms[id]}
  })
  return {scope,rows,valid,active:cap!==null,count:rows.filter(row=>row.within).length}
}

export function reading(interval) {
  if(!interval) return '样本不足或差值恒定，无法估计区间。'
  if(interval[0]<=0&&interval[1]>=0) return '区间含零，不能判断优劣或认定等效。'
  return interval[0]>0?'对照策略在这批用户上得分更高。':'对照策略在这批用户上得分更低。'
}

export const seconds=ms=>(ms/1000).toFixed(2)
export const signed=value=>(value>0?'+':'')+value

export function competitionView(record, pair, seed) {
  const result=record.pairs[pair].seeds[seed]
  const total=result.added+result.displaced+result.retained
  return {
    ...result,
    segments:[result.added,result.retained,result.displaced].map(n=>total?100*n/total:0),
    before:result.retained+result.displaced, after:result.retained+result.added
  }
}
