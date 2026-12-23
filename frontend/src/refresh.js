export const policyNames = {
  fixed:'保留原模型和目录', catalog:'只更新目录', model:'仅重训，限旧目录', both:'重训并更新目录'
}

export const contrastNotes = {
  'fixed-both':'同时改变训练数据和候选目录，衡量整套更新的收益。',
  'model-both':'同一份重训模型，只放开新增候选，单独观察目录的作用。',
  'catalog-both':'同一扩展目录，比较统一重训排序与旧模型加两个新视频位的整体差别。',
  'fixed-catalog':'旧模型保持不变。按近期热度把新视频插入第 4、9 位，收益包含插入规则的影响。',
  'fixed-model':'仅在旧目录出榜，检查用更多历史重训后对旧视频的排序变化。'
}

export function interpretation(interval, a, b) {
  const coverage=b.coverage>a.coverage?'更多目标可达，':'同一可达范围内，'
  if (!interval) return coverage+'得分变化区间未估计。'
  if (interval[0]<=0 && interval[1]>=0) return coverage+'得分差值区间含零，改善尚不确定。'
  const direction=interval[0]>0?'得分提高':'得分下降'
  const overlap=a.cost.min_ms<=b.cost.max_ms && b.cost.min_ms<=a.cost.max_ms
  if (overlap) return coverage+direction+'，两组耗时范围重叠。'
  return coverage+direction+(b.cost.median_ms>a.cost.median_ms?'，整批用时增加。':'，整批用时减少。')
}

export function refreshView(window, index) {
  const contrast = window.comparisons[index]
  const {left,right} = contrast
  const rows = Object.entries(policyNames).map(([id,name])=>({
    id,name,...window.arms[id],cost:window.timing.summary[id],
    role:id===left?'基准':id===right?'对照':''
  }))
  const max = Math.max(...rows.map(r=>r.ndcg))
  const byId = Object.fromEntries(rows.map(row=>[row.id,row]))
  const pair = [byId[left],byId[right]]
  return {
    rows:rows.map(row=>({...row,width:max>0?row.ndcg/max*100:0})),
    pair, contrast, note:contrastNotes[left+'-'+right], reading:interpretation(contrast.interval,...pair),
    costDelta:pair[1].cost.median_ms-pair[0].cost.median_ms,
    sameCatalog:pair[0].catalog_sha256===pair[1].catalog_sha256
  }
}

export function splitMisses(row, seed, unit) {
  const s=row.seeds[seed]
  const people=unit==='users'
  const total=people?row.users:row.targets
  const values=people?[row.no_candidate_users,s.missed_users,s.hit_users]:[row.unavailable,s.missed,s.hits]
  return values.map(count=>({count,width:total?100*count/total:0}))
}

export function duration(ms, signed=false) {
  const sign=signed&&ms>0?'+':''
  return sign+(Math.abs(ms)>=1000?(ms/1000).toFixed(2)+' 秒':ms.toFixed(1)+' ms')
}
