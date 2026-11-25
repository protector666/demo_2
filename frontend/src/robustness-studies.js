export const robustnessAxes = [
  {id:'activity',label:'训练活跃度',groupIds:['activity_q1','activity_q2','activity_q3','activity_q4'],fit:'train',unit:'user_cohort',overlap:false},
  {id:'target_count',label:'目标数量',groupIds:['target_1','target_2_5','target_6_plus'],fit:'test_targets',unit:'user_cohort',overlap:false},
  {id:'duration',label:'目标视频时长',groupIds:['duration_q1','duration_q2','duration_q3','duration_q4','duration_unknown'],fit:'train',unit:'target_subset',overlap:true},
]
export const robustnessMetrics = [{key:'recall',label:'Recall@10'},{key:'ndcg',label:'NDCG@10'}]
const hasText=value=>typeof value==='string'&&value.trim().length>0
const finite=value=>typeof value==='number'&&Number.isFinite(value)
const count=value=>Number.isInteger(value)&&value>=0
const ratio=value=>finite(value)&&value>=0&&value<=1
const near=(left,right)=>finite(left)&&finite(right)&&Math.abs(left-right)<1e-12
const seedsMatch=value=>Array.isArray(value)&&value.length===3&&value.every((seed,index)=>seed===[42,7,2026][index])
const intervalValid=value=>value&&['difference','ci_lower','ci_upper'].every(key=>finite(value[key])&&value[key]>=-1&&value[key]<=1)&&value.ci_lower<=value.ci_upper&&typeof value.interval_excludes_zero==='boolean'&&value.interval_excludes_zero===(value.ci_lower>0||value.ci_upper<0)
const intervalEmpty=value=>value&&['difference','ci_lower','ci_upper','interval_excludes_zero'].every(key=>value[key]===null)
const summaryValid=(value,empty,signed=false)=>empty?value?.mean===null&&value?.std===null:value&&finite(value.mean)&&(signed?value.mean>=-1&&value.mean<=1:ratio(value.mean))&&finite(value.std)&&value.std>=0

export function robustnessStudyIssues(study){
  if(!study)return []
  const issues=[]
  if(study.schema!=='subgroup-robustness-v1'||study.status!=='completed')issues.push('分组分析尚未完成或凭证版本不支持')
  for(const [key,label] of [['dataset_version','数据版本'],['snapshot_sha256','输入快照'],['protocol_fingerprint','评价协议'],['recipe_fingerprint','分组配方']])if(!hasText(study[key]))issues.push(`${label}凭证缺失`)
  if(!hasText(study.source_study?.id)||!hasText(study.source_study?.manifest_sha256)||!hasText(study.source_study?.recipe_fingerprint))issues.push('原重排研究的来源凭证缺失')
  if(study.top_k!==10||!seedsMatch(study.seeds))issues.push('固定Top-K或三种子清单不一致')
  if(study.recipe?.low_support_users!==30||study.recipe?.bootstrap_samples!==2000||study.recipe?.bootstrap_seed!==1729||study.recipe?.test_used_for_selection!==false||study.recipe?.diagnostic_only!==true)issues.push('探索性分组或重采样配方不一致')
  const dimensions=Array.isArray(study.dimensions)?study.dimensions:[]
  if(dimensions.length!==3||robustnessAxes.some(spec=>dimensions.filter(row=>row?.id===spec.id).length!==1))issues.push('三项分组维度不完整或重复')
  if(!count(study.counts?.test_users)||!count(study.counts?.target_events)||study.counts.test_users<1||study.counts.target_events<1)issues.push('固定测试队列计数缺失')
  for(const spec of robustnessAxes){
    const dimension=dimensions.find(row=>row?.id===spec.id)
    if(!dimension)continue
    if(dimension.fit_partition!==spec.fit||dimension.unit!==spec.unit||dimension.user_overlap!==spec.overlap||dimension.target_pairs_partition!==true||dimension.diagnostic!==true)issues.push(`${spec.label}的分母、拟合范围或探索性标记不一致`)
    const groups=Array.isArray(dimension.groups)?dimension.groups:[]
    if(groups.length!==spec.groupIds.length||spec.groupIds.some(id=>groups.filter(row=>row?.id===id).length!==1)){issues.push(`${spec.label}的固定分组不完整或重复`);continue}
    if(groups.some(group=>!hasText(group.label)||!count(group.n_users)||!count(group.n_targets)||group.n_users>study.counts?.test_users||group.n_targets<group.n_users||(group.n_users===0)!==(group.n_targets===0)||!hasText(group.target_user_sha256)||group.low_support!==(group.n_users<30)))issues.push(`${spec.label}的样本量或小样本标记不一致`)
    if(groups.reduce((sum,group)=>sum+group.n_targets,0)!==study.counts?.target_events)issues.push(`${spec.label}的目标对分组总数不一致`)
    if(!spec.overlap&&groups.reduce((sum,group)=>sum+group.n_users,0)!==study.counts?.test_users)issues.push(`${spec.label}的互斥用户分组总数不一致`)
    for(const group of groups){
      const empty=group.n_users===0,runs=Array.isArray(group.runs)?group.runs:[]
      if(runs.length!==3||new Set(runs.map(row=>row?.seed)).size!==3||runs.some(run=>!study.seeds?.includes(run?.seed))){issues.push(`${spec.label}的分组运行种子不完整`);continue}
      if(runs.some(run=>run.protocol_fingerprint!==study.protocol_fingerprint||run.paired?.protocol_fingerprint!==study.protocol_fingerprint||run.paired?.direction!=='reranked minus baseline'||run.paired?.training_seed!==run.seed||run.paired?.bootstrap_seed!==1729||run.paired?.bootstrap_samples!==2000||run.paired?.paired_users!==group.n_users))issues.push(`${spec.label}的配对队列、方向或种子凭证不一致`)
      if(runs.some(run=>robustnessMetrics.some(({key})=>empty?(run.baseline?.[key]!==null||run.reranked?.[key]!==null||!intervalEmpty(run.paired?.metrics?.[key])):(!ratio(run.baseline?.[key])||!ratio(run.reranked?.[key])||!intervalValid(run.paired?.metrics?.[key])||!near(run.paired.metrics[key].difference,run.reranked[key]-run.baseline[key])))))issues.push(`${spec.label}的准确性指标或配对区间缺失`)
      if(runs.some(run=>['baseline','reranked'].some(role=>!count(run.hit_counts?.[role])||run.hit_counts[role]>Math.min(group.n_targets,group.n_users*10))))issues.push(`${spec.label}的命中支持量缺失`)
      if(['baseline','reranked','difference'].some(role=>robustnessMetrics.some(({key})=>!summaryValid(group.aggregate?.[role]?.[key],empty,role==='difference'))))issues.push(`${spec.label}的三种子均值或标准差缺失`)
      if(!empty&&robustnessMetrics.some(({key})=>['baseline','reranked'].some(role=>!near(group.aggregate?.[role]?.[key]?.mean,runs.reduce((sum,run)=>sum+run[role][key],0)/3))||!near(group.aggregate?.difference?.[key]?.mean,group.aggregate?.reranked?.[key]?.mean-group.aggregate?.baseline?.[key]?.mean)))issues.push(`${spec.label}的汇总与逐种子指标不一致`)
    }
  }
  return [...new Set(issues)]
}

export function groupRun(group,seed){
  return (Array.isArray(group?.runs)?group.runs:[]).find(run=>run.seed===Number(seed))||null
}

export function intervalRows(dimension,seed,metric){
  return (Array.isArray(dimension?.groups)?dimension.groups:[]).map(group=>{
    const run=groupRun(group,seed)
    return {id:group.id,label:group.label,users:group.n_users,targets:group.n_targets,lowSupport:group.low_support,empty:group.n_users===0,
      baseline:run?.baseline?.[metric]??null,reranked:run?.reranked?.[metric]??null,interval:run?.paired?.metrics?.[metric]||null,
      noHits:group.n_users>0&&run?.hit_counts?.baseline===0&&run?.hit_counts?.reranked===0,
      degenerate:group.n_users>0&&finite(run?.paired?.metrics?.[metric]?.ci_lower)&&run.paired.metrics[metric].ci_lower===run.paired.metrics[metric].ci_upper}
  })
}

export function intervalDomain(rows){
  const values=rows.flatMap(row=>row.empty?[]:[row.interval?.ci_lower,row.interval?.ci_upper,row.interval?.difference]).filter(finite)
  const bound=Math.max(.0001,...values.map(Math.abs))*1.12
  return {min:-bound,max:bound}
}

export function intervalPosition(value,domain){
  return finite(value)&&finite(domain?.min)&&finite(domain?.max)&&domain.max>domain.min?5+90*(value-domain.min)/(domain.max-domain.min):null
}

export function groupSupport(group,unit='user_cohort'){
  if(!count(group?.n_users))return {label:'样本量未保存',tone:'quiet'}
  if(group.n_users===0)return {label:'空组',tone:'quiet'}
  return group.n_users<30?{label:'样本较少',tone:'amber'}:{label:unit==='target_subset'?'目标子集':'固定用户组',tone:'quiet'}
}
