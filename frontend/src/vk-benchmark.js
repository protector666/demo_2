export function benchmarkIssues(study){
  if(!study)return []
  const errors=[]
  if(study.schema!=='vk-official-benchmark-v1'||study.dataset_id!=='vk_lsvd'||study.top_k!==10)errors.push('研究类型、数据源或Top-K不符')
  if(!/^[a-f0-9]{64}$/.test(study.protocol_fingerprint||'')||!/^[a-f0-9]{64}$/.test(study.snapshot_sha256||''))errors.push('快照或协议指纹缺失')
  const selection=study.selection, grid=selection?.grid||[]
  if(selection?.partition!=='valid'||selection?.test_used_for_selection!==false||JSON.stringify(grid.map(x=>x.neighbors))!=='[20,50,100]')errors.push('验证选参凭证不完整')
  const valid=grid.every(x=>typeof x.metrics?.ndcg==='number'&&Number.isFinite(x.metrics.ndcg))
  if(!valid||!grid.length||[...grid].sort((a,b)=>b.metrics.ndcg-a.metrics.ndcg||a.neighbors-b.neighbors)[0]?.neighbors!==selection?.neighbors)errors.push('选择不符合验证NDCG与同分规则')
  for(const split of ['valid','test']){
    const c=study.counts?.[split]
    if(!c||!(c.evaluated_users>0)||['cold_user_events','cold_item_events','seen_target_events','duplicate_target_events','target_events'].reduce((sum,key)=>sum+(Number.isInteger(c[key])&&c[key]>=0?c[key]:NaN),0)!==c.positive_events)errors.push(`${split}的目标排除与分母不一致`)
  }
  for(const model of ['popularity','itemknn'])for(const key of ['recall','ndcg','coverage']){
    const value=study.results?.[model]?.[key]
    if(typeof value!=='number'||!Number.isFinite(value)||value<0||value>1)errors.push(`${model}指标缺失或超界`)
  }
  if(study.paired?.protocol_fingerprint!==study.protocol_fingerprint||study.paired?.paired_users!==study.counts?.test?.evaluated_users||study.paired?.direction!=='right minus left')errors.push('配对用户或方向凭证不符')
  for(const key of ['recall','ndcg']){
    const v=study.paired?.metrics?.[key]
    if(!v||![v.difference,v.ci_lower,v.ci_upper].every(x=>typeof x==='number'&&Number.isFinite(x))||v.ci_lower>v.ci_upper||Math.abs(v.difference-(study.results?.itemknn?.[key]-study.results?.popularity?.[key]))>1e-12)errors.push(`${key}配对区间缺失或与差值不符`)
  }
  return [...new Set(errors)]
}

export function confidenceMeaning(value){
  if(!value||![value.ci_lower,value.ci_upper].every(x=>typeof x==='number'&&Number.isFinite(x)))return '区间未保存'
  return value.ci_lower<=0&&value.ci_upper>=0?'区间包含零；当前样本不足以确认稳定差异':'此样本的用户配对区间不含零；不代表跨样本或线上提升'
}
