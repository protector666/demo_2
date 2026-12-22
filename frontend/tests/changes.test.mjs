import assert from 'node:assert/strict'
import test from 'node:test'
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
