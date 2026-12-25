export const sections = [
  { name:'基线与时效', items:[
    ['official','官方划分基线','官方周次下，基线表现如何？'],
    ['weekly','同用户跨周复核','同一批用户的表现能否跨周保持？'],
    ['refresh','动态更新对照','更新目录和滚动训练各带来多少收益？'],
    ['cadence','重训间隔与挤出','多久重训一次，新增命中挤出了什么？'],
  ]},
  { name:'融合与预算', items:[
    ['fusion','热度融合','融合个性化信号后，哪些用户受益？'],
    ['budget','未命中与预算','未命中发生在哪一步，能否减少计算？'],
  ]},
  { name:'召回与排序', items:[
    ['retrieval','多路召回','作者和共现能补回多少候选？'],
    ['quota','召回名额','前 200 个名额应该怎样分配？'],
    ['rerank','个性化重排','把共现放在首位能改善前十吗？'],
    ['protection','收益保护','前移新视频能保住原有命中吗？'],
  ]},
]
export const studies = sections.flatMap(section => section.items)
export const highlights = [
  ['quota','名额','author','balanced','共现 20% 对比热度＋作者'],
  ['rerank','首位','balanced','early','首位共现 20% 对比原共现 20%'],
  ['protection','保护','early','ninth','按需第 9 位对比首位共现 20%'],
]

export function primaryResult(report, topic) {
  const [id,,left,right,title] = topic
  const pair = report?.pooled?.comparisons?.find(p => p.left === left && p.right === right)
  const supported = report?.decision?.supported
  if (!pair || typeof supported !== 'boolean' || !report.pooled.users) return null
  const base = { title, supported, users: report.pooled.users }
  if (id === 'protection') {
    const { total, local, loss } = pair.balance || {}
    if (![total,local?.lost,loss?.allowance].every(Number.isInteger)) return null
    return { ...base, total, lost:local.lost, limit:loss.allowance }
  }
  const { delta, interval } = pair.ndcg || {}
  if (!Number.isFinite(delta) || !Array.isArray(interval) || interval.length !== 2 ||
      !interval.every(Number.isFinite)) return null
  return { ...base, delta, interval }
}
