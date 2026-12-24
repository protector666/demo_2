export const labels={fixed:'固定第 3 位',third:'按需第 3 位',sixth:'按需第 6 位',ninth:'按需第 9 位'}
export const rules={eligible:'预算与分布',loss:'原目录损失',quality:'排序退化',total:'总命中净增',new_gain:'新增命中证据'}

export function comparison(scope) {
  const limit=Math.max(1,...scope.comparisons.map(p=>Math.max(p.balance.local.lost,p.balance.loss.allowance)))
  return scope.comparisons.map(p=>{
    const {loss,local}=p.balance
    return {...p,actual:100*local.lost/limit,allowed:100*loss.allowance/limit}
  })
}

export function activity(report,key,period) {
  const rows=period?[report.windows[period-1]]:report.windows
  const result={lists:rows.length*report.sample.warm}
  for(const w of rows){
    for(const [k,n] of Object.entries(w.losses.moves[key]))result[k]=(result[k]??0)+n
  }
  return {...result,untouched:result.lists-result.moved,opportunities:result.lists-result.absent}
}

export function evidenceText(evidence,minimum) {
  if(evidence.changed<minimum)return '仅 '+evidence.changed+' 人的新增命中次数变化，少于 '+minimum+' 人，区间未估计。'
  if(!evidence.interval)return '样本不足或差值恒定，区间未估计。'
  return '新增命中次数变化涉及 '+evidence.changed+' 人，人均差的 95% 区间为 ['+
    evidence.interval.map(v=>v.toFixed(4)).join(', ')+'] 次。'
}
