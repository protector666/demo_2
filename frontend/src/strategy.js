export const accuracyNames = {ndcg:'NDCG', recall:'Recall', precision:'Precision'}
export const objectives = {diversity:'类别多样性', coverage:'目录覆盖率', seconds:'实验耗时'}
export const direction = {ndcg:1, recall:1, precision:1, diversity:1, coverage:1, seconds:-1}

// No weighting or imputation. Equal vectors stay tied, including duplicate runs.
export function pareto(rows, keys, sameEnvironment) {
  const eligible = rows.filter(row => keys.every(k => Number.isFinite(row[k]) &&
    direction[k] && (k !== 'seconds' || (sameEnvironment && row.seconds > 0))))
  const enough = new Set(keys).size >= 2 && eligible.length >= 2
  const results = rows.map(row => {
    if (!eligible.includes(row)) return {id:row.id, status:'missing', by:[]}
    if (!enough) return {id:row.id, status:'insufficient', by:[]}
    const by = eligible.filter(other => keys.every(k => direction[k]*(other[k]-row[k]) >= 0)
      && keys.some(k => direction[k]*(other[k]-row[k]) > 0)).map(other => other.id)
    return {id:row.id, status:by.length?'dominated':'front', by}
  })
  return {keys, enough, eligible:eligible.length, front:results.filter(r=>r.status==='front').length, results}
}

export function intervals(rows, metric) {
  const pairs = rows.map(row => row.paired[metric])
  const extent = Math.max(0, ...pairs.flatMap(pair => pair ? [pair.delta,...(pair.interval||[])].map(Math.abs) : []))
  const position = value => extent ? 50 + value / extent * 50 : 50
  return pairs.map(pair => {
    if (!pair) return null
    const [lo,hi] = pair.interval || [pair.delta,pair.delta]
    return {point:position(pair.delta), left:position(lo), width:position(hi)-position(lo),
      meaning:!pair.interval?'未估计区间':lo>0?'区间高于零':hi<0?'区间低于零':'区间含零'}
  })
}

export function scopeForSeed(records, seed, baseline) {
  const rows = records.filter(row=>row.config.seed===seed)
  return rows.sort((a,b)=>Number(b.id===baseline)-Number(a.id===baseline))
}
