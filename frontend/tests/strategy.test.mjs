import test from 'node:test'
import assert from 'node:assert/strict'
import { intervals, pareto, scopeForSeed } from '../src/strategy.js'

const sample = [
  {id:'a', ndcg:.5, coverage:.4, seconds:6},
  {id:'b', ndcg:.5, coverage:.5, seconds:8},
  {id:'c', ndcg:.5, coverage:.5, seconds:8},
  {id:'d', ndcg:.4, coverage:.2, seconds:10},
  {id:'e', ndcg:.9, coverage:0, seconds:null},
]

test('equal vectors remain tied, strict dominance reports actual evidence, zero is a valid score', () => {
  const result = pareto(sample,['ndcg','coverage'],true)
  assert.deepEqual(result.results.map(r=>r.status),['dominated','front','front','dominated','front'])
  assert.deepEqual(result.results[0].by,['b','c'])
  assert.deepEqual(result.results[3].by,['a','b','c'])
  assert.equal(result.front,3)
  assert.equal(result.eligible,5)
})

test('elapsed time is minimized only on request and unknown costs never become zero', () => {
  const result=pareto(sample,['ndcg','coverage','seconds'],true)
  assert.deepEqual(result.results.map(r=>r.status),['front','front','front','dominated','missing'])
  assert.equal(result.eligible,4)
  assert.equal(pareto(sample,['ndcg','seconds'],false).eligible,0)
  assert.equal(pareto([...sample,{seconds:0,ndcg:1}],['ndcg','seconds'],true).eligible,4)
})

test('one observation, incomplete vectors or a single objective cannot establish a front', () => {
  assert.equal(pareto(sample,['ndcg'],true).front,0)
  assert.equal(pareto(sample.slice(0,1),['ndcg','coverage'],true).enough,false)
  assert.equal(pareto(sample,['ndcg','diversity'],true).eligible,0)
  const r=pareto([sample[0],{...sample[1],coverage:NaN}],['ndcg','coverage'],true)
  assert.deepEqual(r.results.map(r=>r.status),['insufficient','missing'])
})

test('seed selection is strict, honors zero, moves only the chosen baseline and preserves history order', () => {
  const rows=[0,42,0,7].map((seed,id)=>({id,config:{seed}}))
  assert.deepEqual(scopeForSeed(rows,0,2).map(r=>r.id),[2,0])
  assert.deepEqual(rows.map(r=>r.id),[0,1,2,3])
})

test('paired effects share a symmetric scale, with exact zero and missing intervals distinct', () => {
  const row=(delta,interval)=>({paired:{ndcg:{delta,interval}}})
  const bars=intervals([{paired:{}},row(0,null),row(.125,[-.25,.25]),row(-.125,[-.25,-.0625])],'ndcg')
  assert.equal(bars[0],null)
  assert.deepEqual(bars[1],{point:50,left:50,width:0,meaning:'未估计区间'})
  assert.deepEqual(bars[2],{point:75,left:0,width:100,meaning:'区间含零'})
  assert.equal(bars[3].meaning,'区间低于零')
  assert.equal(intervals([row(0,null)],'ndcg')[0].point,50)
})
