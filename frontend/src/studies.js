export const factorCells = [
  {duration:false,behavior:false,label:'观看基线',hint:'原始观看标签'},
  {duration:false,behavior:true,label:'加入多行为',hint:'原始观看 + 已知正向互动'},
  {duration:true,behavior:false,label:'时长校准',hint:'仅训练段拟合观看分位'},
  {duration:true,behavior:true,label:'时长校准 + 多行为',hint:'两个训练因素同时开启'},
]

export function trainingVariantLabel(experiment) {
  return {raw:'观看基线',duration:'时长校准',multi:'加入多行为',combined:'时长校准 + 多行为',matched_duration:'等量观看正例对照',matched_combined:'等量多行为正例对照'}[experiment?.config?.ablation_variant] || ''
}

export function trainingCoverage(summary) {
  const history = summary?.retained_history?.test
  const keys = ['evaluated_users','users_with_zero_training_positive_pairs','users_with_one_training_positive_pair']
  if (!history || keys.some(key => history[key] == null || !Number.isInteger(Number(history[key])) || Number(history[key]) < 0)) return null
  return {users:Number(history.evaluated_users),zero:Number(history.users_with_zero_training_positive_pairs),one:Number(history.users_with_one_training_positive_pair)}
}

export function studyIssues(study) {
  if (!study) return []
  const problems = []
  if (study.status !== 'completed') problems.push('研究尚未完成')
  for (const [key,label] of [['dataset_version','数据版本'],['snapshot_sha256','输入快照'],['protocol_fingerprint','评价协议']]) {
    if (typeof study[key] !== 'string' || !study[key].trim()) problems.push(`${label}凭证缺失`)
  }
  const seeds = study.seeds
  if (!Array.isArray(seeds) || !seeds.length || new Set(seeds.map(String)).size !== seeds.length) problems.push('训练种子清单缺失或重复')
  const variants = Array.isArray(study.variants) ? study.variants : []
  if (variants.length !== 4 || factorCells.some(cell => variants.filter(row => row.duration_calibrated === cell.duration && row.multi_behavior === cell.behavior).length !== 1)) {
    problems.push('四组训练因素不完整或重复')
  }
  if (Array.isArray(seeds) && variants.some(row => !Array.isArray(row.runs)
      || row.runs.length !== seeds.length || new Set(row.runs.map(run=>String(run.seed))).size !== seeds.length
      || row.runs.some(run=>!seeds.some(seed=>String(seed)===String(run.seed))))) problems.push('四组使用的训练种子不一致')
  if (Array.isArray(seeds) && variants.some(row => !Array.isArray(row.paired)
      || row.paired.length !== seeds.length || new Set(row.paired.map(pair=>String(pair.training_seed))).size !== seeds.length
      || row.paired.some(pair=>!seeds.some(seed=>String(seed)===String(pair.training_seed)) || String(pair.seed)!==String(pair.training_seed)))) problems.push('配对比较的训练种子不一致')
  if (variants.some(row => row.paired?.some(pair=>pair.bootstrap_seed==null || !Number.isInteger(pair.bootstrap_seed) || pair.bootstrap_seed<0))) problems.push('配对重采样种子凭证缺失')
  if (variants.some(row => row.runs?.some(run => run.protocol_fingerprint && run.protocol_fingerprint !== study.protocol_fingerprint))) problems.push('存在不同评价目标或候选协议')
  return problems
}

export function seedSummary(aggregate) {
  if (aggregate?.mean == null || aggregate?.std == null || !Number.isFinite(Number(aggregate.mean)) || !Number.isFinite(Number(aggregate.std))) return '未保存'
  return `${(Number(aggregate.mean)*100).toFixed(3)}% ± ${(Number(aggregate.std)*100).toFixed(3)} 个百分点`
}

export function intervalMeaning(metric) {
  if (metric?.ci_lower == null || metric?.ci_upper == null || !Number.isFinite(Number(metric.ci_lower)) || !Number.isFinite(Number(metric.ci_upper))) return '区间未保存'
  if (Number(metric.ci_lower) > Number(metric.ci_upper)) return '区间凭证异常'
  if (Number(metric.ci_lower) > 0) return '该种子区间为正'
  if (Number(metric.ci_upper) < 0) return '该种子区间为负'
  return '该种子区间跨 0'
}
