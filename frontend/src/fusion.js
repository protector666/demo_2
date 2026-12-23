export const policies = {
  heat:'近期热度', bpr:'BPR', blend:'直接融合', safe_heat:'约束热度', safe_blend:'约束融合'
}

export function headline(decision) {
  if (decision === 'ineligible') return '主比较未同时通过约束'
  if (!policies[decision]) return '主比较证据不足'
  return policies[decision] + '的全期得分更高'
}

export function breakdown(report, windows, contrast) {
  const rows = [report.pooled,...(windows ? report.windows : report.bands)].map((r,i) => ({
    label: !i ? '全期' : windows ? r.weeks.join('–')+' 周' :
      r.maximum == null ? r.minimum+' 条以上' : r.minimum+'–'+r.maximum+' 条',
    users:r.users, warm:r.warm ?? report.sample.warm, pair:r.comparisons?.[contrast]
  }))
  const extent = Math.max(...rows.flatMap(({pair}) => pair?.interval ?? [pair?.delta ?? 0]).map(Math.abs))
  const bound = Math.max(1, Math.ceil(extent*1000))/1000
  const at = n => (50+n*50/bound)+'%'
  return {bound, rows: rows.map(r => {
    const ci = r.pair?.interval
    return {...r, dot:r.pair && at(r.pair.delta),
      line:ci && {left:at(ci[0]),width:((ci[1]-ci[0])*50/bound)+'%'},
      uncertain:!ci || (ci[0]<=0 && ci[1]>=0)}
  })}
}

export function criteria(limits) {
  return [
    ['top_share','集中度','≤'+limits.max_top_share*100+'%'],
    ['coverage','覆盖率','≥'+limits.min_coverage*100+'%'],
    ['diversity','榜间差异','≥'+limits.min_diversity*100+'%'],
    ['author_ratio','作者多样性','≥'+limits.min_author_ratio*100+'%'],
    ['budget','累计耗时','≤'+limits.budget_ms/1000+' 秒']
  ]
}
