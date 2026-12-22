import assert from 'node:assert/strict'
import test from 'node:test'
import { intervalText, pairedValue, splitNote, supportText, waterfall } from '../src/components/changes/diagnostics.js'
import { routeState, workspaceHref } from '../src/workspace-route.js'
import { fraction, status, value, warning } from '../src/components/changes/format.js'

test('click-through comparison options survive hashes and stay within their dataset', () => {
  for (const page of ['behaviors','reports']) {
    const tab = page==='behaviors'?'changes':'analysis'
    const href = '#'+page+'?dataset=kuairand_pure&exposure=random&threshold=0.8&tab='+tab+'&metric=like_rate&group=exposure_policy&compare=previous'
    const state = routeState(href)
    assert.equal(state.changeGroup,'exposure_policy')
    assert.equal(workspaceHref(page,state.dataset,state),href)
  }
  const weekly = routeState('#behaviors?dataset=vk_lsvd&week=0&tab=changes&group=category&metric=unknown')
  assert.equal(weekly.changeGroup,'duration')
  assert.equal(weekly.changeMetric,'completion_rate')
  assert.equal(workspaceHref('behaviors',weekly.dataset,weekly),'#behaviors?dataset=vk_lsvd&week=0&tab=changes')
  assert.equal(routeState('#reports?tab=history&metric=views').changeMetric,'completion_rate')
})

test('distinguish rates, points, seconds, unknown values and zero counts', () => {
  assert.equal(value(.02,'completion_rate'), '2.00%')
  assert.equal(value(.02,'completion_rate',true), '+2.00 个百分点')
  assert.equal(value(-2,'avg_watch_time',true), '-2.00 秒')
  assert.equal(value(null,'views'), '—')
  assert.equal(value(0,'views'), '0')
  assert.equal(fraction({rows:0},'views'),'无记录')
  assert.equal(status({small:true,flag:null}), '样本不足')
  assert.equal(status({small:false,flag:null}), '历史不足')
  assert.match(warning({windows:[],mode:'previous'}),/起点/)
  assert.match(warning({windows:[{rows:8,small:true}],delta:0,rules:{min_sample:30}}),/样本不足/)
})

test('decomposition preserves negative, single-sided and zero totals', () => {
  const steps = waterfall({within:.125,mix:-.25,unmatched:.0625,complete:false},-.0625)
  assert.deepEqual(steps.map(step=>step.end),[.125,-.125,-.0625,-.0625])
  assert.ok(steps.every(step=>step.left>=0 && step.left+step.width<=100))
  assert.ok(waterfall({within:0,mix:0,complete:true},0).every(step=>step.width===0 && step.left===50))
  assert.match(splitNote({fixed:null},'like_rate'),/单列/)
  assert.match(splitNote({fixed:[.2,.3],reversal:true},'completion_rate'),/相反/)
})

test('paired user diagnostics distinguish counts, uncertain direction and missing users', () => {
  assert.equal(pairedValue(.125,'views',true),'+0.13 条/人')
  assert.match(intervalText({shared:0},'views'),/没有共同/)
  assert.match(intervalText({shared:4,min_users:30},'views'),/少于 30/)
  assert.match(intervalText({shared:30,interval:[-.01,.01]},'like_rate'),/包含零/)
  assert.match(supportText([{standard:7,random:6,shared:6}]),/单侧/)
})
