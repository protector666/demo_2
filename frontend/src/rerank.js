export const names={
  balanced:'共现 20%',early:'首位 20%',more:'首位 40%',lift:'共现 20%＋前移',joint:'首位 20%＋前移'
}

export function intervals(report, contrast) {
  const rows=[report.pooled,...report.windows].map((w,i)=>({
    name:i?w.weeks.join('–')+' 周':'全期',users:w.users,pair:w.comparisons[contrast],arms:w.arms
  }))
  const bound=Math.max(report.plan.minimum_gain,...rows.flatMap(r=>
    [r.pair.ndcg.delta,...(r.pair.ndcg.interval||[])].map(Math.abs)))*1.1
  return rows.map(r=>{
    const {interval,delta}=r.pair.ndcg
    return {...r,mid:50+50*delta/bound,start:interval?50+50*interval[0]/bound:null,
      width:interval?50*(interval[1]-interval[0])/bound:null}
  })
}

export function changes(report,contrast,period) {
  const windows=period?[report.windows[period-1]]:report.windows
  const pair=report.pooled.comparisons[contrast]
  const sum=(extract,keys)=>Object.fromEntries(keys.map(key=>[key,windows.reduce((n,w)=>n+extract(w)[key],0)]))
  const parts=['new','local'].map(k=>{
    const r=sum(w=>w.losses.pairs[contrast][k],['kept','gained','lost'])
    return {...r,label:k==='new'?'新增目录':'原目录',net:r.gained-r.lost}
  })
  const moves=report.plan.parents[pair.right]===pair.left
    ?sum(w=>w.losses.moves[pair.right],['moved','available','selected','delivered','already']):null
  return {parts,net:parts[0].net+parts[1].net,moves}
}
