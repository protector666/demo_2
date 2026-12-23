import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { auditRows, costScale, outcome } from '../src/budget.js'

const report=JSON.parse(readFileSync(new URL('../../docs/budget-results.json',import.meta.url)))

test('attribution rows keep event and distinct person denominators separate',()=>{
  const {pooled,slices}=report.attribution
  for(const sample of [pooled,...slices]){
    for(const r of [sample.all,sample.missed]){
      for(const people of [false,true]){
        const rows=auditRows(r,people)
        assert.equal(rows.reduce((a,b)=>a+b.count,0),people?r.users:r.events)
        assert.ok(Math.abs(rows.reduce((a,b)=>a+b.fraction,0)-1)<1e-10)
      }
      assert.ok(r.rescued<=r.stages.hit)
    }
    assert.equal(sample.missed.stages.hit,0)
  }
  assert.equal(auditRows({events:0,stages:{}},false)[0].fraction,null)
})

test('budget rule stays fixed when comparing arms',()=>{
  const {width,marker}=costScale(report)
  for(const [k,c] of Object.entries(report.costs)){
    assert.equal(parseFloat(width(c.median_ms))<=parseFloat(marker),report.gates[k].checks.budget)
  }
  assert.equal(width(9000),marker)
  assert.match(outcome('insufficient'),/尚不能/)
  assert.match(outcome('ineligible'),/未同时/)
  assert.match(outcome('supported'),/超过/)
})
