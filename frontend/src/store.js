import { reactive, computed, onScopeDispose, ref, watch } from 'vue'
import { rememberPosition } from './workspace-return'
import { trail } from './cohorts'
import { followTask } from './task-poll'
import { reportBlob } from './report-download'
import { request, queryString, responseError, operationId } from './api'
import { KUAIRAND_DATASET } from './quality'
import { defaultFilters, defaultView, routeState, workspaceHref } from './workspace-route'

export const state = reactive({
  ...routeState(location.hash),
  dark: localStorage.getItem('pulselens-dark') === 'true', presentation: false,
  revision: 0, exporting: false, exportProgress: null, exportSeconds: 0, exportJob: null, datasets: [], metadata_loading:false, metadata_error:'', metric: null, toast: '', toastError:false, exportError:'',
})
let restoring = false
let lastLab
const currentHref = () => workspaceHref(state.page, state.dataset, state)
function syncWorkspaceRoute() {
  restoring = true
  const next=routeState(location.hash)
  if (state.dataset!==next.dataset) lastLab=null
  else if (state.page==='experiments') lastLab=state.lab
  try { Object.assign(state, next) }
  finally { restoring = false }
}
window.addEventListener('hashchange', syncWorkspaceRoute)
window.addEventListener('popstate', syncWorkspaceRoute)
watch(() => [...Object.keys(defaultFilters).map(key=>state[key]), state.query, state.orderBy, state.direction], () => {
  if (!restoring) state.pageNumber = 1
}, {flush:'sync'})
watch(currentHref, href => {
  if (href !== location.hash) history.replaceState(history.state, '', href)
}, {flush:'post'})

export function navigateWorkspace(page, dataset = state.dataset, changes = {}, steps = null) {
  const sameSource = dataset === state.dataset
  const scope = sameSource ? {...state, ...(page === state.page ? {} : defaultView), ...changes} : {}
  if (page === 'reports' && scope.cohort && !scope.reportTab) scope.reportTab = 'export'
  if (sameSource && page==='experiments' && state.page!==page && lastLab && !changes.lab) scope.lab=lastLab
  const target = workspaceHref(page, dataset, scope)
  if (target === location.hash) return
  // Preserve the exact origin, even when a drill-down happens in the same tick.
  rememberPosition(currentHref())
  history.pushState({steps: steps ?? (sameSource ? trail(history.state?.steps, state) : [])}, '', target)
  syncWorkspaceRoute()
}
watch(() => state.dark, dark => localStorage.setItem('pulselens-dark', String(dark)))
export const selectedDataset = computed(() => state.datasets.find(x => x.id === state.dataset))
export function resetFilters() {
  Object.assign(state, defaultFilters)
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
    ...(state.cohort && extra.kind !== 'experiments' ? {cohort:state.cohort} : {}),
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
export function notify(text,failed=false) {state.toastError=failed;state.toast = text; setTimeout(() => {if(state.toast === text) state.toast = ''}, 5000)}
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
let transfer=null
export function cancelDownload() {
  transfer?.controller.abort()
}
export async function download(kind, format = 'xlsx', q = '', options = {}) {
  if (state.exporting) return
  const controller=new AbortController()
  const id=operationId()
  transfer={controller}
  state.exporting=true
  state.exportError=''
  state.exportProgress=null
  state.exportSeconds=0
  state.exportJob=null
  const started=Date.now()
  let expired=false, generated=false
  const timer=setTimeout(()=>{expired=true;controller.abort()},180000)
  const clock=setInterval(()=>{state.exportSeconds=Math.floor((Date.now()-started)/1000)},1000)
  const dataset=state.dataset
  const stopTracking=followTask(
    signal=>request('/reports/exports/'+id,{signal,timeoutMs:3000}),
    job=>{if(job.stage==='writing')state.exportJob=job},
  )
  const exportParams=params({...options,kind,format,q,dataset_version:selectedDataset.value?.version,export_id:id})
  try {
    const response=await fetch('/api/reports/export?'+queryString(exportParams),{signal:controller.signal})
    if(!response.ok)throw await responseError(response)
    generated=true
    stopTracking()
    state.exportJob=null
    const blob=await reportBlob(response,percent=>{state.exportProgress=percent})
    if(controller.signal.aborted)throw new DOMException('已取消','AbortError')
    const url=URL.createObjectURL(blob)
    const a=document.createElement('a')
    a.href=url
    a.download='PulseLens_'+dataset+'_'+kind+'.'+format
    a.click()
    setTimeout(()=>URL.revokeObjectURL(url),1000)
    notify('报表已生成，正在交给浏览器下载')
  }catch(e){
    if(controller.signal.aborted){
      const prefix=expired?'导出超时，':''
      let message='已停止下载，生成状态请在导出记录中核对。'
      if(!generated){
        try{
          const result=await request('/reports/exports/'+id+'/cancel',{method:'POST',timeoutMs:8000})
          if(['cancelling','cancelled'].includes(result.status))message='已取消生成，不会新增导出记录。'
        }catch{/* Cancellation acknowledgement may be lost. */}
      }else message='下载已停止，已生成的报表记录保留。'
      notify(prefix+message,expired)
    }else{
      state.exportError=e instanceof TypeError?'网络中断，请先核对导出记录。':e.message
      notify(state.exportError,true)
    }
  }finally{
    clearTimeout(timer)
    clearInterval(clock)
    stopTracking()
    state.exportJob=null
    transfer=null
    state.exporting=false
    if(state.page==='reports'&&dataset===state.dataset)state.revision+=1
  }
}
