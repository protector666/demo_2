import { reactive, computed, onScopeDispose, ref, watch } from 'vue'
import { reportBlob } from './report-download'
import { request, queryString } from './api'
import { KUAIRAND_DATASET } from './quality'
import { readWorkspaceRoute, workspaceHref } from './workspace-route'

export const state = reactive({
  ...readWorkspaceRoute(location.hash),
  start: '', end: '', week: '', category: '', exposurePolicy: '', threshold: 0.9,
  dark: localStorage.getItem('pulselens-dark') === 'true', presentation: false,
  revision: 0, exporting: false, exportProgress: null, exportSeconds: 0, datasets: [], metadata_loading:false, metadata_error:'', metric: null, toast: '',
})
function syncWorkspaceRoute() {
  const route = readWorkspaceRoute(location.hash)
  if (route.dataset !== state.dataset) resetFilters()
  Object.assign(state, route)
}
window.addEventListener('hashchange', syncWorkspaceRoute)

export function navigateWorkspace(page, dataset = state.dataset) {
  if (page === state.page && dataset === state.dataset) return
  location.hash = workspaceHref(page, dataset)
  syncWorkspaceRoute()
}
watch(() => state.dark, dark => localStorage.setItem('pulselens-dark', String(dark)))
export const selectedDataset = computed(() => state.datasets.find(x => x.id === state.dataset))
export function resetFilters() {
  Object.assign(state, {start:'', end:'', week:'', category:'', exposurePolicy:''})
}
export function params(extra = {}) {
  const weekly=state.dataset==='vk_lsvd'
  return {
    dataset_id:state.dataset,
    start:weekly?'':state.start,
    end:weekly?'':state.end,
    week:weekly?state.week:'',
    category:state.category,
    exposure_policy:state.dataset===KUAIRAND_DATASET?state.exposurePolicy:'',
    completion_threshold:state.threshold,
    ...extra,
  }
}
let metadataSequence = 0
export async function refreshDatasets() {
  const seq = ++metadataSequence
  state.metadata_loading=true;state.metadata_error=''
  try {
    const datasets = await request('/datasets?include_categories=true')
    if (seq === metadataSequence) state.datasets = datasets
  } catch (error) {
    if (seq === metadataSequence) state.metadata_error = error.message
    throw error
  } finally {
    if (seq === metadataSequence) state.metadata_loading = false
  }
}
export function notify(text) {state.toast = text; setTimeout(() => {if(state.toast === text) state.toast = ''}, 5000)}
export async function refreshAll() {await refreshDatasets();state.revision += 1}
export function useQuery(path, extra = () => ({}), useFilters = true) {
  const data = ref(null), loading = ref(false), error = ref('')
  let sequence = 0, controller
  onScopeDispose(() => { sequence++; controller?.abort() })
  async function reload() {
    const current = ++sequence
    controller?.abort()
    controller = new AbortController()
    loading.value = true; error.value = ''
    try {
      const value = await request(`${typeof path==='function'?path():path}?${queryString(useFilters ? params(extra()) : extra())}`, {signal:controller.signal})
      if(current === sequence) data.value = value
    } catch(e) {if(current === sequence) {error.value = e.message; data.value = null}}
    finally {if(current === sequence) loading.value = false}
  }
  watch(() => JSON.stringify([typeof path==='function'?path():path,useFilters ? params(extra()) : extra(), state.revision]), reload, {immediate:true})
  return {data, loading, error, reload}
}
export async function download(kind, format = 'xlsx', q = '', options = {}) {
  if (state.exporting) return
  state.exporting = true
  state.exportProgress = null
  state.exportSeconds = 0
  const started = Date.now()
  const clock = setInterval(() => { state.exportSeconds = Math.floor((Date.now() - started) / 1000) }, 1000)
  const dataset=state.dataset, exportParams=params({...options,kind,format,q,dataset_version:selectedDataset.value?.version})
  try {
    const response = await fetch(`/api/reports/export?${queryString(exportParams)}`)
    if(!response.ok) {const error = await response.json().catch(() => ({})); throw new Error(error.detail || '导出失败')}
    const blob = await reportBlob(response, percent => { state.exportProgress = percent })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a'); a.href = url; a.download = `PulseLens_${dataset}_${kind}.${format}`; a.click()
    setTimeout(() => URL.revokeObjectURL(url),1000)
    notify(kind === 'experiments' ? '已导出各实验的独立评价口径' : '已导出全部匹配记录及筛选条件')
    if (state.page === 'reports' && dataset === state.dataset) state.revision += 1
  } catch(e) {notify(e.message)}
  finally {
    clearInterval(clock)
    state.exporting = false
  }
}
