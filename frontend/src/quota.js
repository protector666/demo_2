export const names={
  author:'热度＋作者',legacy:'原索引 20%',light:'共现 10%',balanced:'共现 20%',
  early:'首位共现 20%',more:'首位共现 40%'
}
export const channels={H:'热度',A:'作者',P:'共现'}
export const phases={common:'公共准备',index:'共现索引',retrieve:'检索融合',allocate:'分配'}

export function slots(plan,key) {
  return plan.schedules[key].repeat(10).slice(0,10).split('')
}

export function share(fills,channel) {
  const total=fills.H+fills.A+fills.P
  return total?fills[channel]/total:null
}

export function lossSummary(report,arm,index) {
  const windows=arm==='mixed'?report.prior.windows:report.windows
  const subset=index<0?windows:[windows[index]]
  const bands=['1-10','11-50','51-100','101-200'].map(name=>{
    const entries=subset.map(w=>w.losses[arm].bands[name])
    const count=entries.reduce((s,v)=>s+v.retrieved,0)
    const hits=entries.reduce((s,v)=>s+v.hits,0)
    return {name,count,hits,lost:count-hits}
  })
  const count=bands.reduce((n,b)=>n+b.count,0)
  const hits=bands.reduce((n,b)=>n+b.hits,0)
  const removed={cap:0,author:0,rotation:0}
  for(const w of subset) for(const k in removed) removed[k]+=w.losses[arm].removed[k]
  const localHits=arm==='mixed'?null:subset.reduce((n,w)=>n+w.counts[arm].hits,0)-hits
  return {count,hits,lost:count-hits,bands,rescued:hits-bands[0].hits,removed,localHits}
}

export function saving(report) {
  const {legacy,balanced}=report.costs
  return 1-balanced.median_ms/legacy.median_ms
}
