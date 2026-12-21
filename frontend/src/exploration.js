export const policyNames = {
  popular:'热门基线', tail:'长尾 2 位', balanced:'长尾 2 + 新入池 1', recent:'近期优先 2 + 1', wide:'长尾 4 + 新入池 2',
}
export const bands = {head:'头部',tail:'长尾',fresh:'新入池'}
export const cohorts = {new_user:'未见用户',no_positive:'有曝光无正例',one_positive:'单个正例',warm:'至少两个正例'}
export const outcomes = {ndcg:'NDCG@10',recall:'Recall@10',tail:'长尾位置占比',fresh:'新入池位置占比',diversity:'类别多样性'}

export function selectCell(window, budget, seed) {
  return window.cells.find(cell=>cell.budget===budget && cell.seed===seed)
}

export function composition(row, field) {
  const total = row[field]
  return Object.keys(bands).map(key=>({
    key, label:bands[key], count:row.bands[key][field],
    share:total ? row.bands[key][field] / total : null,
  }))
}

export function points(value) {
  if (!Number.isFinite(value)) return '—'
  const shown = (Math.abs(value)*100).toFixed(3)
  return (value>0?'+':value<0?'−':'')+shown
}

export function intervalVerdict(interval) {
  if (!interval) return '样本不足'
  if (interval[0]===0 && interval[1]===0) return '区间两端均为零'
  if (interval[0]>0) return '区间高于零'
  if (interval[1]<0) return '区间低于零'
  return '区间包含零'
}

// A shared zero and symmetric scale keep all five paired intervals comparable.
export function intervalScale(paired) {
  return Math.max(0,...Object.values(paired).flatMap(row=>(row.ci95||[]).map(Math.abs)))
}

export function intervalPosition(value, scale) {
  return (scale?50 + 50 * value / scale:50)+'%'
}
