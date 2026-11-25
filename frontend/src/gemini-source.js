export function catalogFreshness(payload) {
  if (!payload?.available) return {label:'尚未建立文件目录', tone:'quiet', matches:false}
  const checks=payload.freshness?.checks
  const keys=['interactions','categories','dictionary','recovered','recovery_manifest']
  const matches=payload.freshness?.mode==='metadata_only' && payload.freshness?.inputs_match===true &&
    Array.isArray(checks) && checks.length===keys.length && keys.every(key=>checks.filter(x=>x.key===key && x.status==='metadata_matches').length===1)
  return matches ? {label:'文件元信息与审计时一致',tone:'blue',matches:true} : {label:'输入文件有变化或缺失',tone:'amber',matches:false}
}

export function fieldStatus(field) {
  if (field.in_source) return field.in_dictionary ? '原始字段 · 有说明' : '原始字段 · 未说明'
  return field.name==='effective_view' ? '派生口径 · 原件无此列' : '仅在说明中'
}

export function searchFields(fields, query) {
  const term=query.trim().toLocaleLowerCase()
  return fields.filter(field=>[field.name,field.description,field.note].some(value=>String(value||'').toLocaleLowerCase().includes(term)))
}

export function fileSize(bytes) {
  if (!Number.isFinite(bytes) || bytes < 0) return '大小未知'
  const [unit,divisor]=bytes>=1024**2 ? ['MiB',1024**2] : bytes>=1024 ? ['KiB',1024] : ['B',1]
  return `${(bytes/divisor).toLocaleString('zh-CN',{maximumFractionDigits:1})} ${unit}`
}
