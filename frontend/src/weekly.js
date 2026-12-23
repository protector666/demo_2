// Absolute NDCG uses a shared scale across the three periods in the selected population.
export function timeline(report, cohort) {
  const current=cohort==='panel'?report.panel:cohort==='eligible'?null:report.bands[Number(cohort)]
  const rows=current?.windows||report.eligible
  const max=Math.max(.0001,...rows.flatMap(w=>[w.base||0,w.trial||0]))
  return {
    change:current?.change,
    users:current?.users,
    rows:rows.map((row,i)=>({
      ...row, ...report.windows[i],
      baseWidth:100*(row.base||0)/max, trialWidth:100*(row.trial||0)/max,
      label:report.plan.windows[i].join('–')
    }))
  }
}

export function explain(scope) {
  if (!scope.change) return '各窗人群不同，不计算同用户变化。'
  if (!scope.change.interval) return '用户不足或差值恒定，无法估计变化区间。'
  const first=scope.rows[0], last=scope.rows.at(-1)
  if (last.base<first.base && last.trial<first.trial) {
    return scope.change.delta>0?'两种模型的末窗得分都下降，热门下降更多。':'两种模型的末窗得分都下降。'
  }
  return '变化量衡量两种模型的相对差距，需同时查看各自得分。'
}

export const bandName=band=>band.maximum==null?band.minimum+' 个及以上':band.minimum+'–'+band.maximum+' 个'
