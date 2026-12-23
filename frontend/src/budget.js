export const names = {
  heat:'约束热度', once:'全量 · 仅首窗', select_once:'按需 · 仅首窗',
  rolling:'全量 · 每窗', select_rolling:'按需 · 每窗'
}

export const stages = [
  ['outside','目录外','目标视频在截止周之前（含当周）未出现在样本目录。'],
  ['retrieval','两路召回失败','目录中有目标，但热度与 BPR 的前 200 条都没选到。'],
  ['fusion','融合截断','至少一路选到目标，加权融合后没有进入前 200 条。'],
  ['rank','排序未进前十','目标排在融合榜第 11–200 位，最终也未被分配。'],
  ['displaced','约束分配移除','目标原在融合榜前十，限制曝光、作者去重和末位轮转后离榜。'],
  ['hit','最终命中','目标进入约束融合的最终十条。救回计入命中，仅统计原先排在前十之外的目标。']
]

export function auditRows(scope, people) {
  const total = people ? scope.users : scope.events
  const counts = people ? scope.deepest : scope.stages
  return stages.map(([id,label,note]) => ({
    id,label,note,count:counts[id],fraction:total ? counts[id]/total : null
  }))
}

export function costScale(report) {
  const cap=report.plan.limits.budget_ms
  const span=Math.max(cap*1.12,...Object.values(report.costs).map(c=>c.median_ms))*1.03
  return {marker:100*cap/span+'%', width:ms=>100*ms/span+'%'}
}

export function outcome(decision) {
  if(decision==='ineligible') return '主比较未同时满足预算与分布要求'
  if(decision==='supported') return '按需调用、只训练一次的收益超过预设门槛'
  return '尚不能确认按需调用的收益超过预设门槛'
}
