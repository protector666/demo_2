import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { slots, share, saving, lossSummary } from '../src/quota.js'

const report=JSON.parse(readFileSync(new URL('../../docs/quota-results.json',import.meta.url)))

test('priority is distinct from observed use and measured savings',()=>{
  assert.equal(slots(report.plan,'balanced').join(''),'HAHPHHAHPH')
  assert.equal(slots(report.plan,'early')[0],'P')
  assert.equal(share({H:0,A:0,P:0},'P'),null)
  assert.equal(share(report.costs.balanced.fills,'P'),213543/(1942*3*200))
  assert.equal(Math.round(saving(report)*1000),587)
})

test('prior and new cohorts stay separate, rescues already count as hits',()=>{
  const all=lossSummary(report,'balanced',-1)
  assert.deepEqual([all.count,all.hits,all.lost,all.rescued],[68,8,60,7])
  assert.equal(all.localHits,416)
  assert.equal(lossSummary(report,'author',-1).localHits,341)
  assert.equal(lossSummary(report,'mixed',-1).localHits,null)
  assert.equal(lossSummary(report,'balanced',1).removed.author,1)
  assert.equal(lossSummary(report,'mixed',-1).count,75)
  for(const k of [...report.plan.policies,'mixed']) for(const i of [-1,0,1,2]){
    const r=lossSummary(report,k,i)
    assert.equal(r.bands[0].lost,Object.values(r.removed).reduce((a,b)=>a+b,0))
    assert.equal(r.count,r.bands[0].hits+r.rescued+r.lost)
  }
})
