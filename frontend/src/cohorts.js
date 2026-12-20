import { EXPOSURE_LABELS } from './quality.js'
import { routeState, workspaceHref } from './workspace-route.js'

export const segments = {all:'全部分群', deep:'深度观看', explore:'高频探索', light:'轻度浏览'}
// Keep the band, legend and table in sync even when a segment is missing.
export function segmentStyle(name) {
  const index = [segments.deep,segments.explore,segments.light].indexOf(name)
  const order = index < 0 ? 3 : index
  return {order,color:order===3?'var(--muted)':`var(--chart-${order+1})`}
}
export const pages = {overview:'概览', behaviors:'行为明细', users:'用户画像', bias:'时长分析', reports:'报表'}
export const shelfKey = dataset => 'pulselens-cohorts-v1/' + dataset

export function definition(scope, version, form) {
  const rule = {
    v:1, dataset_id:scope.dataset, version, name:form.name.trim(),
    completion_threshold:scope.threshold, min_views:form.min, segment:form.segment,
  }
  if (form.max !== '') rule.max_views = form.max
  if (scope.start) rule.start = scope.start
  if (scope.end) rule.end = scope.end
  if (scope.week !== '') rule.week = scope.week
  if (scope.category) rule.category = scope.category
  if (scope.exposurePolicy) rule.exposure_policy = scope.exposurePolicy
  return rule
}

export function parseRule(raw) {
  try {
    const value = JSON.parse(raw)
    if (value?.v === 1 && typeof value.name === 'string' && typeof value.version === 'string'
        && Object.hasOwn(segments,value.segment) && Number.isInteger(value.min_views)) return value
  } catch { /* The server rejects invalid or outdated definitions. */ }
  return null
}

export function describeRule(rule) {
  if (!rule) return '群体定义无效'
  const range = rule.week != null ? '第 ' + rule.week + ' 周' :
    rule.start || rule.end ? (rule.start || '起始') + ' 至 ' + (rule.end || '末尾') : '全部时段'
  const views = rule.max_views == null ? '至少 ' + rule.min_views : rule.min_views + '–' + rule.max_views
  return [range, rule.category, EXPOSURE_LABELS[rule.exposure_policy], views + ' 次交互',
    rule.segment !== 'all' ? segments[rule.segment] + '（阈值 ' + +(rule.completion_threshold*100).toFixed(3) + '%）' : '']
    .filter(Boolean).join(' · ')
}

// Persist the analytical filters and destinations. Omit searches, personal detail and member lists.
export function step(scope) {
  if (!Object.hasOwn(pages,scope.page)) return null
  return workspaceHref(scope.page,scope.dataset,{
    ...scope, query:'', pageNumber:1, profile:'', cohort:'',
    reportTab:scope.page === 'reports' ? 'export' : '',
    reportKind:scope.reportKind === 'behaviors' ? 'behaviors' : 'overview',
  })
}

export function trail(steps, scope) {
  const previous = Array.isArray(steps) ? steps.filter(s => typeof s==='string' && routeState(s).dataset===scope.dataset) : []
  const next = step(scope)
  if (next && previous.at(-1) !== next) previous.push(next)
  return previous.slice(-6)
}

export function readShelf(storage, dataset) {
  const list = JSON.parse(storage.getItem(shelfKey(dataset)) || '[]')
  if (!Array.isArray(list) || !list.every(item => {
    const rule = parseRule(item?.raw)
    return rule?.dataset_id === dataset && Array.isArray(item.steps) && item.steps.length > 0 &&
      item.steps.every(s => typeof s === 'string' && s === step(routeState(s)) && routeState(s).dataset === dataset)
  })) throw new Error('保存的群体记录无法解析，未覆盖本机记录。')
  return list
}
