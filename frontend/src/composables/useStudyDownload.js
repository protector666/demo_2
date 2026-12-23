import { onScopeDispose, ref } from 'vue'
import { queryString, responseError } from '../api'

export function useStudyDownload(endpoint,params,name) {
  const exporting=ref(false), downloadError=ref('')
  const controller=new AbortController()
  onScopeDispose(()=>controller.abort())
  async function download() {
    exporting.value=true
    downloadError.value=''
    const study=name()
    const path='/api'+endpoint()+'?'+queryString({...params(),download:1})
    try {
      const response=await fetch(path,{signal:controller.signal})
      if(!response.ok) throw await responseError(response)
      // Keep JSON numeric types and precision intact for the Python replay.
      const url=URL.createObjectURL(await response.blob())
      const link=document.createElement('a')
      link.href=url
      link.download='PulseLens-'+study+'.json'
      link.click()
      setTimeout(()=>URL.revokeObjectURL(url),1000)
    } catch (err) {
      if(!controller.signal.aborted) downloadError.value='下载失败。'+err.message
    } finally { exporting.value=false }
  }
  return { exporting, downloadError, download }
}
