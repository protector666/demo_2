import { defaultLab, readLab, writeLab } from './lab-route.js'
import { KUAIRAND_DATASET } from './quality.js'

const pages = ['overview', 'data', 'behaviors', 'users', 'experiments', 'bias', 'reports']
const defaultDataset = 'shortvideo'
const datasets = [defaultDataset, 'vk_lsvd', KUAIRAND_DATASET]
export const defaultFilters = Object.freeze({
  start:'', end:'', week:'', category:'', exposurePolicy:'', threshold:0.9, cohort:'',
})
export const defaultView = Object.freeze({
  behaviorTab:'logs', changeMetric:'completion_rate', changeGroup:'duration', changeMode:'auto',
  query:'', pageNumber:1, orderBy:'time', direction:'desc', profile:'', reportTab:'', reportKind:'overview',
})

function date(text) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(text)) return ''
  const value = new Date(text)
  return Number.isFinite(+value) && value.toISOString().slice(0,10) === text ? text : ''
}

export function readWorkspaceRoute(hash) {
  const [path, raw] = hash.slice(1).split('?', 2)
  const search = new URLSearchParams(raw)
  const source = search.get('dataset') ?? defaultDataset
  const page = pages.includes(path) ? path : 'overview'
  const dataset = datasets.includes(source) ? source : defaultDataset
  const route = {page, dataset}
  if (dataset !== source || page !== path) return route
  const field = (name, limit = 150) => {
    const value = search.get(name) || ''
    return value.length <= limit ? value : ''
  }
  if (dataset === 'vk_lsvd') {
    const week = field('week')
    if (/^(?:[0-9]|1[0-9]|2[0-6])$/.test(week)) route.week = Number(week)
  } else {
    const start = date(field('start')), end = date(field('end'))
    if (!start || !end || start <= end) {
      if (start) route.start = start
      if (end) route.end = end
    }
  }
  if (field('category')) route.category = field('category')
  const policy = field('exposure')
  if (dataset === KUAIRAND_DATASET && ['random','standard'].includes(policy)) route.exposurePolicy = policy
  const threshold = Number(field('threshold'))
  if (threshold >= .5 && threshold <= 1 && threshold !== .9) route.threshold = threshold
  // Never interpret a broken group link as permission to broaden an export.
  if (search.has('cohort')) route.cohort = field('cohort', 2048) || 'invalid'
  const detailReport = page === 'reports' && field('kind') === 'behaviors'
  if (['users','behaviors'].includes(page) || detailReport) {
    const number = Number(field('p'))
    if (!detailReport && Number.isInteger(number) && number > 1 && number <= 10000) route.pageNumber = number
    if (field('q')) route.query = field('q')
  }
  if (page === 'behaviors' || detailReport) {
    if (['duration','watch_time','watch_ratio'].includes(field('sort'))) route.orderBy = field('sort')
    if (field('dir') === 'asc') route.direction = 'asc'
  }
  if (page === 'experiments') {
    const lab=readLab(search,dataset)
    const canonical=new URLSearchParams()
    writeLab(canonical,dataset,lab)
    if (canonical.size) route.lab=lab
  }
  if (page === 'users' && field('user')) route.profile = field('user')
  if (page === 'reports') {
    if (['history','export','evidence','analysis'].includes(field('tab'))) route.reportTab = field('tab')
    if (['experiments','behaviors'].includes(field('kind'))) route.reportKind = field('kind')
  }
  if (page === 'behaviors' && ['changes','insights'].includes(field('tab'))) route.behaviorTab = field('tab')
  if (page === 'overview' && ['effective_rate','avg_watch_time'].includes(field('metric'))) route.changeMetric = field('metric')
  if (route.behaviorTab === 'changes' || route.reportTab === 'analysis') {
    if (['effective_rate','like_rate','views','avg_watch_time'].includes(field('metric'))) route.changeMetric = field('metric')
    const group = field('group')
    if ((group === 'category' && dataset !== 'vk_lsvd') || (group === 'exposure_policy' && dataset === KUAIRAND_DATASET)) route.changeGroup = group
    if (['previous','halves'].includes(field('compare'))) route.changeMode = field('compare')
  }
  return route
}

export function workspaceHref(page, dataset, scope = {}) {
  const search = new URLSearchParams()
  if (dataset !== defaultDataset) search.set('dataset',dataset)
  const put = (key, value) => {
    if (value != null && value !== '') search.set(key, value)
  }
  if (dataset === 'vk_lsvd') put('week',scope.week)
  else {
    put('start',scope.start)
    put('end',scope.end)
  }
  put('category',scope.category)
  if (dataset === KUAIRAND_DATASET) put('exposure',scope.exposurePolicy)
  if (scope.threshold !== .9) put('threshold',scope.threshold)
  put('cohort',scope.cohort)
  const detailReport = page === 'reports' && scope.reportKind === 'behaviors'
  if (['behaviors','users'].includes(page) || detailReport) {
    if (!detailReport && scope.pageNumber > 1) put('p',scope.pageNumber)
    put('q',scope.query)
  }
  if (page === 'behaviors' || detailReport) {
    if (scope.orderBy !== 'time') put('sort',scope.orderBy)
    if (scope.direction === 'asc') put('dir','asc')
  }
  if (page === 'experiments') writeLab(search,dataset,scope.lab)
  if (page === 'users') put('user',scope.profile)
  if (page === 'reports') {
    put('tab',scope.reportTab)
    if (scope.reportKind !== 'overview') put('kind',scope.reportKind)
  }
  if (page === 'behaviors' && scope.behaviorTab !== 'logs') put('tab',scope.behaviorTab)
  if (page === 'overview' && ['effective_rate','avg_watch_time'].includes(scope.changeMetric)) put('metric',scope.changeMetric)
  if ((page === 'behaviors' && scope.behaviorTab === 'changes') || (page === 'reports' && scope.reportTab === 'analysis')) {
    if (scope.changeMetric !== defaultView.changeMetric) put('metric', scope.changeMetric)
    if (scope.changeGroup !== defaultView.changeGroup) put('group', scope.changeGroup)
    if (scope.changeMode !== defaultView.changeMode) put('compare', scope.changeMode)
  }
  return '#' + page + (search.size ? '?' + search : '')
}

export function routeState(hash) {
  const route=readWorkspaceRoute(hash)
  return {...defaultFilters, ...defaultView, lab:defaultLab(route.dataset), ...route}
}
