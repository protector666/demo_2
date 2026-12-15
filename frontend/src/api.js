export function queryString(params = {}) {
  return new URLSearchParams(Object.entries(params).filter(([,v]) => v !== '' && v !== null && v !== undefined)).toString()
}
export const operationId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)),
  byte=>byte.toString(16).padStart(2,'0')).join('')

export async function responseError(response) {
  const body = await response.json().catch(()=>({}))
  const detail = body?.detail
  const message = typeof detail==='string'?detail:Array.isArray(detail)?detail.map(x=>x.msg).join('，'):
    '请求未完成（'+response.status+'）'
  const trace = response.headers.get('X-Request-ID')||body?.request_id
  const error = new Error(message+(trace&&response.status>=500?' · 编号 '+trace:''))
  error.status=response.status
  return error
}

export async function request(path, options = {}) {
  const read = (options.method||'GET').toUpperCase()==='GET'
  const {signal, timeoutMs=read?30000:180000, ...init}=options
  const retryable = read && !path.startsWith('/reports/export')
  for(let attempt=0;attempt<2;attempt++){
    const controller=new AbortController()
    const abort=()=>controller.abort()
    if(signal?.aborted)abort()
    signal?.addEventListener('abort',abort,{once:true})
    const timer=setTimeout(abort,timeoutMs)
    try{
      const response=await fetch('/api'+path,{...init,signal:controller.signal})
      if(!response.ok)throw await responseError(response)
      return await response.json()
    }catch(error){
      if(signal?.aborted)throw error
      const timedOut=controller.signal.aborted
      const network=error instanceof TypeError
      const transient=timedOut||network||[408,502,503,504].includes(error.status)
      if(!retryable||attempt||!transient){
        if(timedOut||network){
          const reason=timedOut?'请求超时':'无法连接本地服务'
          throw new Error(reason+(read?'，请检查服务后重新读取。':'，操作结果待确认，请先核对当前状态。'))
        }
        throw error
      }
    }finally{
      clearTimeout(timer)
      signal?.removeEventListener('abort',abort)
    }
    await new Promise(resolve=>setTimeout(resolve,250))
    if(signal?.aborted)throw new DOMException('已停止读取','AbortError')
  }
}
export const number = value => value == null ? '—' : Number(value).toLocaleString('zh-CN', {maximumFractionDigits: 1})
export const percent = value => value == null ? '—' : `${(Number(value) * 100).toFixed(1)}%`
export const shortDate = value => {
  if(!value)return '—'
  if(/^\d{4}-\d{2}-\d{2}$/.test(String(value)))return String(value)
  const date=new Date(value)
  return Number.isNaN(date.getTime())?String(value):new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Singapore',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false}).format(date).replaceAll('/','-')
}
export const algorithmLabel = value => ({popularity:'热门推荐', itemknn:'ItemKNN', bpr:'BPR-MF', hybrid:'混合推荐', diverse:'多样性重排', lightgbm_rank:'LightGBM 排序'})[value] || value
