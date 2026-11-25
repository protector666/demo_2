export const diversityGrid = [0,.1,.2,.3,.5]
export const diversityMetrics = [
  {key:'recall',label:'Recall@10'},
  {key:'ndcg',label:'NDCG@10'},
  {key:'category_ild',label:'类别分散度'},
  {key:'author_unique_ratio',label:'不同已知作者占比'},
  {key:'coverage',label:'目录覆盖率'},
]
const allAggregateMetrics=[...diversityMetrics.map(row=>row.key),'objective','category_known_slot_ratio','author_known_slot_ratio']
const hasText=value=>typeof value==='string'&&value.trim().length>0
const finite=value=>typeof value==='number'&&Number.isFinite(value)
const ratio=value=>finite(value)&&value>=0&&value<=1
const near=(left,right)=>finite(left)&&finite(right)&&Math.abs(left-right)<1e-12
const sameGrid=grid=>Array.isArray(grid)&&grid.length===diversityGrid.length&&grid.every((value,index)=>value===diversityGrid[index])
const validInterval=value=>value&&['difference','ci_lower','ci_upper'].every(key=>finite(value[key]))&&value.ci_lower<=value.ci_upper
const validDiversity=value=>value&&['category_ild','category_pair_coverage','category_known_slot_ratio','author_unique_ratio','author_known_slot_ratio','objective'].every(key=>ratio(value[key]))&&near(value.objective,.5*value.category_ild+.5*value.author_unique_ratio)
const validRanking=value=>Array.isArray(value)&&value.length<=10&&value.every(item=>hasText(item.video_id)&&Array.isArray(item.root_ids)&&['known','missing','conflicting'].includes(item.author_status))&&new Set(value.map(item=>item.video_id)).size===value.length

export function diversityStudyIssues(study){
  if(!study)return []
  const issues=[]
  if(study.schema!=='diversity-reranking-v1'||study.status!=='completed')issues.push('重排研究尚未完成或凭证版本不支持')
  for(const [key,label] of [['dataset_version','数据版本'],['snapshot_sha256','输入快照'],['protocol_fingerprint','评价协议'],['recipe_fingerprint','重排配方']])if(!hasText(study[key]))issues.push(`${label}凭证缺失`)
  if(study.direction!=='reranked minus baseline')issues.push('重排差值方向凭证不一致')
  if(study.top_k!==10||study.recipe?.candidate_pool_size!==100||!sameGrid(study.recipe?.lambda_grid)||study.recipe?.validation_ndcg_retention!==.95)issues.push('固定候选池、Top-K或验证选择配方不一致')
  if(study.metadata?.summary?.fit_partition!=='train'||!hasText(study.metadata?.summary?.metadata_sha256))issues.push('训练段元数据凭证缺失')
  const seeds=study.seeds,runs=Array.isArray(study.runs)?study.runs:[]
  if(!Array.isArray(seeds)||seeds.length!==3||seeds.some(seed=>!Number.isInteger(seed))||new Set(seeds).size!==seeds.length)issues.push('训练种子清单缺失或重复')
  if(!Array.isArray(seeds)||runs.length!==seeds.length||new Set(runs.map(run=>run.seed)).size!==runs.length||runs.some(run=>!seeds.includes(run.seed)))issues.push('重排运行的种子不一致')
  if(runs.some(run=>!hasText(run.base_experiment_id)||!hasText(run.base_artifact_sha256)))issues.push('原始模型的关联凭证缺失')
  if(runs.some(run=>run.protocol_fingerprint!==study.protocol_fingerprint||run.paired?.protocol_fingerprint!==study.protocol_fingerprint||run.recipe_fingerprint!==study.recipe_fingerprint))issues.push('存在不同评价协议或重排配方')
  if(runs.some(run=>run.paired?.direction!=='right minus left'||run.paired?.seed!==run.seed||run.paired?.training_seed!==run.seed||!Number.isInteger(run.paired?.bootstrap_seed)||run.paired.bootstrap_seed<0))issues.push('配对差值方向、训练种子或重采样种子不一致')
  if(runs.some(run=>['recall','ndcg'].some(metric=>!validInterval(run.paired?.metrics?.[metric]))))issues.push('配对差值区间缺失或无效')
  if(runs.some(run=>['baseline_test','reranked_test'].some(role=>!run[role]||['recall','ndcg','coverage'].some(metric=>!ratio(run[role].metrics?.[metric]))||!validDiversity(run[role].diversity))))issues.push('固定测试指标或多样性分母凭证缺失')
  if(runs.some(run=>{
    const selection=run.selection
    return selection?.partition!=='valid'||selection?.test_used_for_selection!==false||selection?.retention_ratio!==.95||!sameGrid(selection?.grid)||!finite(selection?.baseline_ndcg)||!near(selection?.minimum_ndcg,selection.baseline_ndcg*.95)||selection.selected_lambda!==run.selected_lambda
  }))issues.push('重排强度未确认仅由验证段选择')
  if(runs.some(run=>{
    const curve=run.validation_curve
    if(!Array.isArray(curve)||curve.length!==diversityGrid.length||diversityGrid.some(lambda=>curve.filter(point=>point.lambda===lambda).length!==1))return true
    if(curve.some(point=>!ratio(point.metrics?.ndcg)||!ratio(point.metrics?.recall)||!validDiversity(point.diversity)||typeof point.feasible!=='boolean'||point.feasible!==(point.metrics.ndcg+1e-15>=run.selection?.minimum_ndcg)))return true
    const selected=curve.filter(point=>point.selected===true)
    const best=curve.filter(point=>point.feasible).sort((left,right)=>(right.diversity.objective-left.diversity.objective)||(left.lambda-right.lambda))[0]
    return selected.length!==1||selected[0].lambda!==run.selected_lambda||selected[0].feasible!==true||best?.lambda!==selected[0].lambda||!near(curve.find(point=>point.lambda===0).metrics.ndcg,run.selection?.baseline_ndcg)
  }))issues.push('验证曲线、可行条件或选中点凭证不一致')
  if(['baseline','reranked'].some(role=>allAggregateMetrics.some(metric=>!ratio(study.aggregate?.[role]?.[metric]?.mean)||!finite(study.aggregate?.[role]?.[metric]?.std)||study.aggregate[role][metric].std<0)))issues.push('三种子汇总指标或样本标准差缺失')
  if(runs.some(run=>!Array.isArray(run.examples)||run.examples.some(example=>!hasText(example.user_id)||!validRanking(example.baseline)||!validRanking(example.reranked))))issues.push('固定用户列表样例凭证不完整')
  return issues
}

export function validationPoints(run){
  return (Array.isArray(run?.validation_curve)?run.validation_curve:[]).map(point=>({
    lambda:point.lambda,objective:point.diversity?.objective,ndcg:point.metrics?.ndcg,
    feasible:point.feasible===true,selected:point.selected===true,
  }))
}

export function selectedValidation(run){
  return (Array.isArray(run?.validation_curve)?run.validation_curve:[]).find(point=>point.selected===true)||null
}

export function validationDomains(run){
  const points=validationPoints(run)
  function extent(values,minimumSpan){
    const valid=values.filter(finite)
    if(!valid.length)return [0,100]
    const low=Math.min(...valid),high=Math.max(...valid),padding=Math.max(minimumSpan/2,(high-low)*.15)
    return [Math.max(0,low-padding),Math.min(100,high+padding)]
  }
  return {x:extent(points.map(point=>point.objective*100),1),
    y:extent([...points.map(point=>point.ndcg*100),run?.selection?.minimum_ndcg*100],.01)}
}

export function meanDifference(study,key){
  const left=study?.aggregate?.baseline?.[key]?.mean,right=study?.aggregate?.reranked?.[key]?.mean
  return finite(left)&&finite(right)?right-left:null
}
