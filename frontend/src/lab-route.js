import { studies } from './vkGuide.js'
import { KUAIRAND_DATASET } from './quality.js'
import { accuracyNames, objectives } from './strategy.js'

export const labTabs = [
  ['strategy','策略选择'],['diagnosis','效果诊断'],['cohorts','群体分析'],['cases','推荐案例'],
  ['reliability','稳定性复核'],['results','实验对比'],['exploration','冷启动与长尾'],['train','训练模型'],['studies','专项研究'],
]
export const studyTabs = [
  ['ranking','统一排序'],['ablation','标签对照'],['content','内容基线'],['diversity','多样性研究'],['prediction','行为预测'],
]
export const kuaiTabs = [
  ['result','总体效果'],['recall','命中与召回'],['rankings','用户榜单'],['cutoffs','名次贡献'],['history','分组诊断'],['shuffle','打乱对照'],
]
function tabs(dataset) {
  return dataset === 'vk_lsvd' ? studies : dataset === KUAIRAND_DATASET ? kuaiTabs : labTabs
}

// New arrays per history entry. Route data never supplies API credentials or experiment parameters.
export function defaultLab(dataset) {
  return {section:tabs(dataset)[0][0], study:'ranking', protocol:'', pair:[], selected:[],
    accuracy:'ndcg', goals:['diversity','coverage'], front:false, invalid:false}
}
function list(text, max, allowed) {
  if (!text || text.length>150) return null
  const parts = text.split(',')
  return parts.length<=max && new Set(parts).size===parts.length && parts.every(allowed) ? parts : null
}
export function readLab(search, dataset) {
  const lab = defaultLab(dataset)
  const tab = search.get('lab')
  if (tab && !tabs(dataset).some(([key])=>key===tab)) {
    lab.invalid=dataset==='shortvideo' && ['protocol','pair','selected'].some(key=>search.has(key))
    return lab
  }
  if (tab) lab.section=tab
  if (dataset!=='shortvideo') return lab
  if (studyTabs.some(([key])=>key===search.get('study'))) lab.study=search.get('study')
  if (Object.hasOwn(accuracyNames,search.get('accuracy'))) lab.accuracy=search.get('accuracy')
  if (search.has('goals')) {
    const raw = search.get('goals')
    lab.goals = raw==='none' ? [] : list(raw,3,k=>Object.hasOwn(objectives,k)) ?? lab.goals
  }
  lab.front=search.get('front')==='1'
  const protocol = search.get('protocol')
  if (search.getAll('protocol').length===1 && (protocol==='history' || /^[a-f0-9]{64}$/.test(protocol))) lab.protocol=protocol
  else if (search.has('protocol')) lab.invalid=true
  for (const [key,max] of [['pair',2],['selected',4]]) {
    if (!search.has(key)) continue
    const ids=list(search.get(key),max,id=>/^[a-f0-9]{32}$/.test(id))
    if (ids && search.getAll(key).length===1) lab[key]=ids
    else lab.invalid=true
  }
  return lab
}
export function writeLab(search, dataset, lab) {
  if (!lab) return
  const base=defaultLab(dataset)
  if (lab.section!==base.section) search.set('lab',lab.section)
  if (dataset!=='shortvideo') return
  if (lab.study!==base.study) search.set('study',lab.study)
  if (lab.protocol) search.set('protocol',lab.protocol)
  if (lab.invalid) search.set('pair','invalid')
  else if (lab.pair.length) search.set('pair',lab.pair.join(','))
  if (lab.selected.length) search.set('selected',lab.selected.join(','))
  if (lab.accuracy!==base.accuracy) search.set('accuracy',lab.accuracy)
  if (lab.goals.join()!==base.goals.join()) search.set('goals',lab.goals.join(',') || 'none')
  if (lab.front) search.set('front','1')
}

export function selectionIssue(lab, groups) {
  if (lab.invalid) return '链接中的实验编号或协议无效。'
  if (!lab.protocol && !lab.pair.length && !lab.selected.length) return ''
  const group=groups.find(g=>g.id===lab.protocol)
  if (!group || (group.id==='history' && (lab.section!=='results'||lab.pair.length||lab.selected.length))) {
    return '当前快照无法核验此协议。'
  }
  const records=new Map(group.rows.map(r=>[r.id,r]))
  if ([...lab.pair,...lab.selected].some(id=>!records.has(id))) return '实验不属于同一个已核验的协议。'
  if (lab.section==='strategy' && new Set(lab.pair.map(id=>records.get(id).config.seed)).size>1) {
    return '矩阵只比较相同训练种子。可返回效果诊断调整对照。'
  }
  return ''
}
