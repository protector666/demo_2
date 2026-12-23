import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { breakdown, criteria, headline } from '../src/fusion.js'

const study=JSON.parse(readFileSync(new URL('../../docs/fusion-results.json',import.meta.url)))

test('both breakdowns share the pooled reference and draw true interval widths',()=>{
  for(const windows of [true,false]){
    for(let i=0;i<study.plan.contrasts.length;i++){
      const {bound,rows}=breakdown(study,windows,i)
      assert.equal(rows[0].pair,study.pooled.comparisons[i])
      for(const {pair,dot,line,users} of rows){
        assert.equal(users,pair.gained+pair.lost+pair.tied)
        assert.ok(pair.both_missed>=0 && pair.both_missed<=pair.tied)
        const [lo,hi]=pair.interval
        const pixel=n=>50+50*n/bound
        assert.equal(parseFloat(dot),pixel(pair.delta))
        assert.ok(Math.abs(parseFloat(line.left)+parseFloat(line.width)-pixel(hi))<1e-8)
        assert.equal(parseFloat(line.left),pixel(lo))
      }
    }
  }
  assert.equal(breakdown(study,true,0).rows.at(-1).uncertain,true)
  assert.equal(breakdown(study,false,0).rows.at(-1).label,'30 条以上')
})

test('suppress empty groups, missing intervals and unsupported conclusions',()=>{
  const sample={...study,bands:[{minimum:2,maximum:9,warm:1,users:0},
    {minimum:10,users:1,comparisons:[{delta:0,interval:null}]}]}
  const {rows}=breakdown(sample,false,0)
  assert.equal(rows[1].pair,undefined)
  assert.equal(rows[2].dot,'50%')
  assert.equal(rows[2].uncertain,true)
  assert.match(headline('ineligible'),/约束/)
  assert.match(headline('uncertain'),/不足/)
  assert.match(headline(study.decision),/约束融合/)
  assert.deepEqual(criteria(study.plan.limits).map(c=>c[0]),Object.keys(study.gates.heat.checks))
})
