import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {refreshView, splitMisses, duration, interpretation} from '../src/refresh.js'

const report=JSON.parse(readFileSync(new URL('../../docs/refresh-results.json',import.meta.url)))

test('each update contrast preserves roles, units and denominators',()=>{
  for(const w of report.windows) {
    for(const [i,c] of w.comparisons.entries()) {
      const view=refreshView(w,i)
      const [a,b]=view.pair
      assert.equal(a.role,'基准')
      assert.equal(b.role,'对照')
      assert.ok(view.note)
      assert.equal(a.targets,b.targets)
      assert.equal(a.users,b.users)
      assert.equal(a.users,c.gained+c.lost+c.tied)
      assert.ok(Math.abs((b.ndcg-a.ndcg)-c.delta)<1e-12)
      assert.equal(view.costDelta,b.cost.median_ms-a.cost.median_ms)
      assert.equal(view.sameCatalog,[2,4].includes(i))
      assert.ok(view.rows.every(r=>r.width>=0&&r.width<=100))
    }
  }
})

test('failures plus hits reconcile by target and user for each seed',()=>{
  for(const w of report.windows) for(const r of Object.values(w.arms)) {
    for(const s of report.plan.seeds) for(const mode of ['targets','users']) {
      const parts=splitMisses(r,s,mode)
      assert.equal(parts.reduce((n,p)=>n+p.count,0),r[mode])
      assert.ok(Math.abs(parts.reduce((n,p)=>n+p.width,0)-100)<1e-8)
      assert.ok(parts.every(p=>p.count>=0))
    }
  }
})

test('timing comparisons retain units, zero and negative signs',()=>{
  assert.equal(duration(-1550,true),'-1.55 秒')
  assert.equal(duration(252,true),'+252.0 ms')
  assert.equal(duration(0,true),'0.0 ms')
  assert.ok(splitMisses({users:0,no_candidate_users:0,seeds:{7:{missed_users:0,hit_users:0}}},7,'users').every(p=>p.width===0))
})

test('a wider catalog need not improve ranking and small timing differences stay descriptive',()=>{
  assert.match(refreshView(report.windows[1],1).reading,/含零/)
  assert.match(refreshView(report.windows[0],1).reading,/得分下降/)
  assert.match(refreshView(report.windows[1],3).reading,/耗时范围重叠/)
  assert.match(interpretation(null,{coverage:0},{coverage:1}),/未估计/)
})
