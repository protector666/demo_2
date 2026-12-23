import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {competitionView, reading, schedule} from '../src/cadence.js'

const report=JSON.parse(readFileSync(new URL('../../docs/cadence-results.json',import.meta.url)))

test('switching period changes the score scope but preserves cumulative budgets',()=>{
  const all=schedule(report,-1,'')
  assert.deepEqual(all.rows.map(r=>r.count),[5,2,1,0,0])
  assert.equal(all.scope,report.pooled)
  assert.equal(all.count,5)
  assert.equal(schedule(report,0,0).count,0)
  assert.equal(schedule(report,-1,-1).valid,false)
  const cap=all.rows[0].cost.median_ms/1000
  const first=schedule(report,0,cap)
  assert.equal(first.rows[0].within,true)
  assert.deepEqual(first.rows.map(r=>r.within),schedule(report,4,cap).rows.map(r=>r.within))
  assert.deepEqual(first.rows[1].cells.map(c=>c.trained),[12,16,16,20,20])
  assert.equal(first.scope,report.windows[0])
})

test('hit and position changes always reconcile for each older list pair',()=>{
  for(const p of report.competition) for(const pair of [0,1]) for(const seed of report.plan.seeds) {
    const row=competitionView(p,pair,seed)
    assert.equal(row.after-row.before,row.net)
    assert.ok(row.lowered<=row.retained)
    assert.ok(Math.abs(row.delta-(row.gain-row.loss-row.discount))<1e-13)
    assert.ok(Math.abs(row.segments.reduce((a,b)=>a+b,0)-100)<1e-12)
  }
})

test('score direction is paired and ambiguity does not imply equal outcomes',()=>{
  for(const w of [report.pooled,...report.windows]) for(const c of w.comparisons) {
    assert.equal(w.users,c.gained+c.lost+c.tied)
    assert.ok(Math.abs(w.arms[c.right].ndcg-w.arms[c.left].ndcg-c.delta)<1e-13)
  }
  assert.match(reading([0,.1]),/等效/)
  assert.match(reading(null),/无法/)
  assert.match(reading([-.2,-.1]),/低/)
  assert.match(reading([.1,.2]),/高/)
})

test('exploratory exposure rows align with cutoffs and use fractions',()=>{
  assert.deepEqual(report.exploratory_concentration.map(w=>w.weeks),report.plan.windows)
  for(const w of report.exploratory_concentration) for(const row of Object.values(w.arms)) {
    assert.ok(row.distinct>=report.plan.top_k && row.top_share>0 && row.top_share<=1)
  }
})
