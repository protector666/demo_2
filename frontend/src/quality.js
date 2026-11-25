const statuses = {
  needs_source_validation:{label:'源文件待核验',tone:'amber',detail:'当前源文件存在结构异常。统计仅用于诊断，尚不能作为已核验的数据结论。'},
  reconstructed:{label:'重建待源文件核验',tone:'blue',detail:'已按固定规则重建并隔离可疑事件；这不代表上游原始数据已核验。'},
  unverified_upload:{label:'上传来源未核验',tone:'amber',detail:'文件已导入，但来源与完整性尚未核验。'},
  legacy_unverified:{label:'既有样本待核验',tone:'amber',detail:'此前导入的样本缺少完整来源凭证，请重新核验并建立数据版本。'},
  validated:{label:'本地结构校验通过',tone:'teal',detail:'本地结构检查已通过；上游真实性与曝光完整性仍需独立核验。'},
  official_files_verified:{label:'官方发布文件字节已核对',tone:'teal',detail:'本地文件与固定官方版本的发布字节一致；不代表平台曝光完整、业务真值或观测无偏。'},
  unavailable:{label:'尚未导入',tone:'quiet',detail:'此数据源尚无可分析的版本。'},
}

export function sourceQuality(dataset) {
  const evidence=dataset?.quality?.source_quality||dataset?.source_quality||{}
  const status=evidence.status || (!dataset?'unknown':dataset.rows?'legacy_unverified':'unavailable')
  const definition=statuses[status]||{label:'来源状态未知',tone:'amber',detail:'尚未获得可识别的来源核验状态。'}
  return {...definition,...evidence,status,tone:definition.tone,label:definition.label}
}

export const KUAIRAND_DATASET = 'kuairand_pure'
export const EXPOSURE_LABELS = {standard:'常规推荐', random:'随机曝光'}

export function samplingDescription(dataset) {
  const sampling=dataset?.quality?.sampling_config||dataset?.sampling||{}
  if(sampling.method==='kuairand_user_sha256_cohort'){
    return `用户哈希样本 · ${sampling.selected_users} 位用户 · seed=${sampling.seed} · 范围限于 Pure 候选视频池`
  }
  if(['user_hash_cohort','training_user_sha256_cohort'].includes(sampling.method)){
    if(dataset?.id==='vk_lsvd')return `训练用户哈希 cohort · ${sampling.selected_users??'—'} 位用户 · seed=${sampling.seed??'—'} · ${sampling.window_complete?'保留所选用户在已下载官方 split 中的记录':'官方 split 中的观察窗口完整性未确认'}；范围限于已下载子样本`
    return `用户哈希 cohort · ${sampling.selected_users??'—'} 位用户 · seed=${sampling.seed??'—'} · ${sampling.window_complete?'保留这些用户的完整观察窗口':'观察窗口完整性未确认'}`
  }
  return dataset?.rows?`文件前 ${Number(dataset.quality?.raw_rows||0).toLocaleString('zh-CN')} 原始行的顺序样本 · 非全量、非随机样本`:'导入后显示采样规则与数据规模'
}

export function deduplicationDescription(dataset) {
  if(dataset?.id==='vk_lsvd')return dataset?.quality?.deduplication||'按官方文件与零基行号保留观测行；没有精确曝光时间，不推断同次曝光或跨行去重。'
  return dataset?.quality?.deduplication||(dataset?.capabilities?.precise_time?'按用户、视频和曝光时间合并重复展开记录':'缺少精确时间，不能保证已去除同一次曝光的标签展开记录')
}

export function evaluationAvailability(dataset) {
  if(!(dataset?.rows>0))return {supported:false,reason:'当前数据源尚未导入可分析的数据版本。'}
  if(dataset.capabilities?.recommendation===false){
    return {supported:false,reason:'在推荐实验室查看快手随机曝光候选基线。'}
  }
  if(!dataset.capabilities?.precise_time){
    const reason=dataset.time_granularity==='week'
      ?'当前数据只有官方周次。可在推荐实验室使用独立的官方划分基线；通用精确时间实验与逐用户推荐演示仍不适用。'
      :'当前数据缺少精确曝光时间，无法应用现有时间划分协议，暂不能运行推荐实验或生成离线推荐。'
    return {supported:false,reason}
  }
  return {supported:true,reason:''}
}

export function periodAxisLabel(value,granularity) {
  const label=String(value??'')
  return granularity!=='week'&&/^\d{4}-\d{2}-\d{2}$/.test(label)?label.slice(5):label
}

export function recordPeriod(row,dataset) {
  if(dataset?.time_granularity==='week'&&Number.isInteger(row?.official_week)&&row.official_week>=0){
    return `官方周次 ${String(row.official_week).padStart(2,'0')}`
  }
  if(dataset?.id===KUAIRAND_DATASET && Number.isFinite(row?.event_time)){
    return chinaTimestamp.format(new Date(row.event_time*1000)).replaceAll('/','-')
  }
  return typeof row?.period==='string'?row.period:'未记录'
}

const chinaTimestamp=new Intl.DateTimeFormat('zh-CN',{
  timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',
  hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'
})

export function exposureLabel(row) {
  return EXPOSURE_LABELS[row?.exposure_policy]||''
}

export function recordSource(row) {
  const parts=[]
  if(typeof row?.official_split==='string'&&row.official_split)parts.push(`split: ${row.official_split}`)
  if(typeof row?.source_file==='string'&&row.source_file)parts.push(row.source_file)
  if(Number.isInteger(row?.source_row)&&row.source_row>=0)parts.push(`零基行 ${row.source_row}`)
  return parts.join(' · ')
}

export function experimentSource(experiment,dataset){
  const version=experiment.config?.dataset_version
  if(!version)return {label:'版本凭证缺失',tone:'amber',detail:'未记录数据版本，不能核验与当前来源的关系。'}
  const recorded=experiment.config?.source_quality||experiment.source_quality
  const evidence=recorded?sourceQuality({rows:1,source_quality:typeof recorded==='string'?{status:recorded}:recorded}):{label:'来源凭证缺失',tone:'amber',detail:'此实验未保存来源核验状态，不能按当前状态追认。'}
  const matches=version===dataset?.version
  return {label:`${matches?'当前版本匹配':'历史版本'} · ${evidence.label}`,tone:evidence.tone,detail:matches?evidence.detail:`此结果属于历史版本。${evidence.detail}`}
}

export function vkBenchmarkAvailability(dataset){
  return dataset?.id==='vk_lsvd'&&dataset.status==='ready'&&dataset.rows>0&&dataset.capabilities?.official_splits===true&&dataset.capabilities?.precise_time===false&&dataset.quality?.source_quality?.status==='official_files_verified'
}
