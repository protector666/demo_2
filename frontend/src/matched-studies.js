export const matchedComparisons = [
  {id:'duration',target:'时长校准',control:'等量观看正例',targetVariant:'duration',controlVariant:'matched_duration'},
  {id:'combined',target:'时长校准 + 多行为',control:'等量多行为正例',targetVariant:'combined',controlVariant:'matched_combined'},
]

const hasText=value=>typeof value==='string'&&value.trim().length>0
const validMetric=value=>typeof value==='number'&&Number.isFinite(value)&&value>=0&&value<=1
const validCount=value=>Number.isInteger(value)&&value>=0
const validPaired=value=>['difference','ci_lower','ci_upper'].every(key=>typeof value?.[key]==='number'&&Number.isFinite(value[key])&&value[key]>=-1&&value[key]<=1)&&value.ci_lower<=value.ci_upper
const sameSeeds=(rows,seeds)=>Array.isArray(rows)&&rows.length===seeds.length
  &&new Set(rows.map(run=>String(run.seed))).size===seeds.length
  &&rows.every(run=>seeds.some(seed=>String(seed)===String(run.seed)))

export function matchedStudyIssues(study) {
  if(!study)return []
  const issues=[]
  if(study.status!=='completed')issues.push('匹配对照研究尚未完成')
  if(study.schema!=='matched-support-v1')issues.push('匹配对照研究格式不可识别')
  if(study.direction!=='target minus matched control')issues.push('匹配差值方向凭证不一致')
  for(const [key,label] of [['dataset_version','数据版本'],['snapshot_sha256','输入快照'],['protocol_fingerprint','评价协议']]) {
    if(!hasText(study[key]))issues.push(`${label}凭证缺失`)
  }
  if(!hasText(study.parent_study?.id)||!hasText(study.parent_study?.manifest_sha256))issues.push('原消融研究的关联凭证缺失')
  const seeds=study.seeds
  if(!Array.isArray(seeds)||!seeds.length||seeds.some(seed=>!Number.isInteger(seed))||new Set(seeds).size!==seeds.length)issues.push('训练种子清单缺失或重复')
  const rows=Array.isArray(study.comparisons)?study.comparisons:[]
  if(rows.length!==2||matchedComparisons.some(spec=>rows.filter(row=>row.id===spec.id&&row.target_variant===spec.targetVariant&&row.control_variant===spec.controlVariant).length!==1))issues.push('两项匹配对照不完整或重复')
  if(Array.isArray(seeds)&&rows.some(row=>!sameSeeds(row.runs,seeds)))issues.push('匹配对照的训练种子不一致')
  const runs=rows.flatMap(row=>Array.isArray(row.runs)?row.runs:[])
  if(runs.some(run=>!hasText(run.target_experiment_id)||!hasText(run.control_experiment_id)))issues.push('对照实验的关联凭证缺失')
  if(runs.some(run=>run.protocol_fingerprint!==study.protocol_fingerprint||run.paired?.protocol_fingerprint!==study.protocol_fingerprint))issues.push('存在不同评价目标或候选协议')
  if(runs.some(run=>run.paired?.direction!=='right minus left'))issues.push('配对差值方向凭证不一致')
  if(runs.some(run=>String(run.paired?.seed)!==String(run.seed)||String(run.paired?.training_seed)!==String(run.seed)))issues.push('配对比较的训练种子不一致')
  if(runs.some(run=>!Number.isInteger(run.paired?.bootstrap_seed)||run.paired.bootstrap_seed<0))issues.push('配对重采样种子凭证缺失')
  if(runs.some(run=>!validCount(run.support?.target_pairs)||!validCount(run.support?.control_pairs)||run.support.target_pairs!==run.support.control_pairs||run.support.per_user_counts_match!==true))issues.push('逐用户正例对数未确认一致')
  if(runs.some(run=>run.support?.mandatory_pairs_retained!==true))issues.push('已知正向互动的保留凭证缺失')
  if(runs.some(run=>['recall','ndcg','coverage'].some(key=>!validMetric(run.target_metrics?.[key])||!validMetric(run.control_metrics?.[key]))))issues.push('真实运行指标缺失或无效')
  if(runs.some(run=>['recall','ndcg'].some(key=>!validPaired(run.paired?.metrics?.[key]))))issues.push('配对差值区间缺失或无效')
  return issues
}
