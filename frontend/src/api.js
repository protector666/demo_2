export function queryString(params = {}) {
  return new URLSearchParams(Object.entries(params).filter(([,v]) => v !== '' && v !== null && v !== undefined)).toString()
}
export async function request(path, options = {}) {
  const response = await fetch(`/api${path}`, options)
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    const detail = body.detail
    throw new Error(typeof detail === 'string' ? detail : Array.isArray(detail) ? detail.map(x => x.msg).join('；') : `请求失败（${response.status}）`)
  }
  return response.json()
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
