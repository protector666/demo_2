import test from 'node:test'
import assert from 'node:assert/strict'
import { assessChange, contributionNote, evidenceNote, periodSpan } from '../src/overview-insight.js'
import { routeState, workspaceHref } from '../src/workspace-route.js'

const snapshot = {id:'shortvideo',version:'A',rows:150}
const metric = 'completion_rate'
function report() {
  return {
    source:{dataset_id:snapshot.id,version:snapshot.version},rows:150,metric,mode:'halves',
    comparison:'auto',length:3,group_by:'duration',delta:-.125,rules:{min_sample:30},
    windows:[.375,.25].map(value=>({value,rows:50,denominator:48,observed:1,length:1})),
    groups:[{label:'a',contribution:-.25},{label:'b',contribution:.125}],
    diagnostics:{decomposition:{rows:[{label:'b',within:.05,mix:.075}]}},
  }
}
const check = data=>assessChange(data,snapshot,metric)
test('unrounded signed contributions use one zero centre and match splits by label',()=>{
  const data=report()
  const result=check(data)
  assert.equal(result.odd,true)
  assert.deepEqual(result.groups.map(g=>g.width),[50,25])
  assert.equal(result.groups[1].split.mix,.075)
  data.windows[0].value=.25
  data.delta=0
  data.groups.forEach(g=>g.contribution=0)
  assert.deepEqual(check(data).groups.map(g=>g.width),[0,0])
})
test('do not render a comparison from another dataset, snapshot, scope or protocol',()=>{
  for (const patch of [{source:{dataset_id:'vk_lsvd',version:'A'}},{source:{dataset_id:'shortvideo',version:'B'}},
    {rows:151},{metric:'avg_watch_time'},{comparison:'previous'},{group_by:'category'},
    {delta:.125},{groups:[{contribution:.125}]}]) {
    assert.ok(check({...report(),...patch}).reason)
  }
})
test('no directional statement for missing periods, empty data or too few valid rows',()=>{
  for(const patch of [{rows:0},{denominator:0},{denominator:29},{small:true},{observed:0},{value:null}]){
    const data=report()
    Object.assign(data.windows[0],patch)
    assert.ok(check(data).reason)
  }
  assert.ok(check({...report(),windows:[],mode:'previous'}).reason)
  assert.ok(check({...report(),delta:null}).reason)
})
test('signed group interpretation respects absent and small denominators',()=>{
  const row = {before:{denominator:42},after:{denominator:0},split:{within:-.03,mix:.04}}
  assert.match(contributionNote(row,metric),/仅一期/)
  row.after={denominator:20,small:true}
  assert.match(contributionNote(row,metric),/偏少/)
  row.after={denominator:50,small:false}
  assert.match(contributionNote(row,metric),/-3.00 个百分点.*\+4.00 个百分点/)
})
test('different exposure dates override paired evidence, no overclaim for zero crossing',()=>{
  const data=report()
  const pair=data.diagnostics.paired={shared:50,interval:null,delta:.01}
  assert.match(evidenceNote(data),/未估计/)
  pair.interval=[0,.02]
  assert.match(evidenceNote(data),/含零/)
  pair.interval=[.001,.02]
  assert.match(evidenceNote(data),/仅描述共同用户/)
  pair.shared=0
  assert.match(evidenceNote(data),/没有共同/)
  data.diagnostics.exposure_days=[{standard:4,random:3,shared:3}]
  assert.match(evidenceNote(data),/日期/)
})
test('period ranges retain years and official week zero',()=>{
  assert.equal(periodSpan({start:'week_00',end:'week_12'}),'第 00–12 周')
  assert.equal(periodSpan({start:'2022-12-30',end:'2023-01-01'}),'2022-12-30 至 2023-01-01')
})
test('overview only restores supported metrics and retains filters through history',()=>{
  const source='#overview?dataset=vk_lsvd&week=0&threshold=0.8&metric=avg_watch_time'
  const state=routeState(source)
  assert.equal(workspaceHref(state.page,state.dataset,state),source)
  assert.equal(routeState('#overview?metric=like_rate').changeMetric,'completion_rate')
  assert.equal(routeState('#overview?metric=views').changeMetric,'completion_rate')
  assert.equal(routeState('#overview?metric=effective_rate').changeMetric,'effective_rate')
})
