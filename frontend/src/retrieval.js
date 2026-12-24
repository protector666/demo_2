export const names = {
  local:'样本热度', restricted:'仅换热度', wide:'扩目录热度',
  author:'热度＋作者', pairs:'热度＋共现', mixed:'三路联合'
}

export function newTargets(report, index, policy) {
  const windows=index<0 ? report.windows : [report.windows[index]]
  return windows.reduce((total,w)=>{
    const arm=w.counts[policy]
    return {
      reachable:total.reachable+w.counts.wide.reachable-w.counts.local.reachable,
      retrieved:total.retrieved+arm.new_retrieved,
      hits:total.hits+arm.new_hits
    }
  },{reachable:0,retrieved:0,hits:0})
}

export const missedShare = row => {
  const outside=row.expanded+row.unseen
  return outside ? row.expanded/outside : null
}

export function conclusion(d) {
  if(d.supported) return '三路联合通过全期收益和分布检验'
  if(!d.retrieval_gain) return '未确认三路联合能提高前 200 召回率'
  return d.both_eligible ? '召回率提高，前十收益未达门槛' : '召回率提高，主比较双方未同时达标'
}

export function status(gate) {
  if(gate.eligible) return '通过'
  if(!gate.checks.budget) return '超预算'
  if(!gate.checks.coverage) return '覆盖不足'
  return '分布未过'
}
