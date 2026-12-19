import { parseRule, describeRule } from './cohorts.js'
import { EXPOSURE_LABELS } from './quality.js'

export const fieldNames = {
  key:'指标编码',label:'指标',value:'数值',unit:'单位',description:'口径',numerator:'分子',denominator:'分母',
  id:'记录 ID',dataset_id:'数据源',user_id:'用户 ID',video_id:'视频 ID',category:'内容分类',period:'时段',
  watch_time:'观看秒数',duration:'视频秒数',watch_ratio:'观看比例',liked:'点赞',commented:'评论',shared:'分享',
  event_time:'曝光时间戳',title:'标题',tags:'标签',exposure_policy:'曝光方式',author_id:'作者 ID',gender:'性别',
  official_split:'官方分区',official_week:'官方周次',source_file:'源文件',source_row:'源行号',source_context:'来源上下文',
  opened_comments:'打开评论区',clicked_author:'点击作者',followed:'关注',collected:'收藏',disliked:'负反馈',
  age:'年龄',known_fields:'可用字段',quality_flags:'质量标记',source_row_ids:'源记录索引',category_ids:'分类 ID',
  category_paths:'分类路径',root_ids:'根分类',raw_click:'原始点击',raw_p_date:'原始日期',raw_p_hour:'原始小时',
  author_fans_count:'作者粉丝数',algorithm:'算法',created_at:'创建时间',training_variant:'训练变体',scope:'版本范围',
  protocol:'实验协议',coverage:'目录覆盖率',recall:'Recall',ndcg:'NDCG',ci95:'置信区间',dataset_version:'数据版本',
  top_k:'榜单长度',seed:'种子',snapshot_sha256:'快照指纹',protocol_fingerprint:'协议指纹',train_rows:'训练行数',
  valid_rows:'验证行数',test_rows:'测试行数',training_positive_pairs:'训练正例对',evaluated_users:'评估人数',
  candidate_items:'候选数',relevance:'相关性',recall_ci95_lower:'Recall 下界',recall_ci95_upper:'Recall 上界',
  ndcg_ci95_lower:'NDCG 下界',ndcg_ci95_upper:'NDCG 上界',
}
export function describeScope(s) {
  if(s.kind==='experiments')return '已保存实验 · 按各自快照和评估协议'
  const period=s.week!=null && s.week!==''?'第 '+s.week+' 周':
    s.start||s.end?(s.start||'起始')+' 至 '+(s.end||'末尾'):'全部时段'
  const order={time:'时间',duration:'视频时长',watch_time:'观看时长',watch_ratio:'观看比例'}
  const rule = parseRule(s.cohort)
  return [s.cohort ? '群体「'+(rule?.name||'无效')+'」 · '+describeRule(rule)+' ｜ 报表范围' : '',
    period,s.category,EXPOSURE_LABELS[s.exposure_policy],
    s.kind==='overview'?'完播阈值 '+Number((s.completion_threshold*100).toFixed(3))+'%':'',
    s.q?'关键词「'+s.q+'」':'',s.sort?order[s.sort]+(s.direction==='asc'?'升序':'降序'):''].filter(Boolean).join(' · ')
}
export function restoreFilters(s) {
  if(s.kind==='experiments')return {}
  return {...(s.cohort ? {cohort:s.cohort} : {}),start:s.start??'',end:s.end??'',week:s.week??'',category:s.category??'',
    exposurePolicy:s.exposure_policy??'',threshold:s.completion_threshold}
}
export function settingsIssue(s,dataset) {
  if(!s || !dataset || s.dataset_id!==dataset.id || s.dataset_version!==dataset.version)return '数据版本不匹配，请先回到原版本。'
  if(s.cohort){
    const rule=parseRule(s.cohort)
    if(!rule||rule.version!==dataset.version||rule.dataset_id!==dataset.id||s.kind==='experiments')return '群体与当前版本或报表类型不匹配。'
  }
  if(!['experiments','overview','behaviors'].includes(s.kind)||!Array.isArray(s.fields)||!s.fields.length||
    !s.fields.every(k=>typeof k==='string')||!['csv','xlsx'].includes(s.format))return '条件不完整，请重新配置。'
  if(s.kind!=='experiments'&&!(s.completion_threshold>=.5&&s.completion_threshold<=1))return '完播阈值缺失或无效。'
  return ''
}
export function readPresets(storage,key) {
  try {
    const items=JSON.parse(storage.getItem(key)||'[]')
    return Array.isArray(items)?items.filter(p=>p && typeof p.name==='string' && p.settings && Array.isArray(p.settings.fields)).slice(0,20):[]
  } catch {return []}
}
