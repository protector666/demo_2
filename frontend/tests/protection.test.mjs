import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {activity,comparison,evidenceText} from '../src/protection.js'

const r=JSON.parse(readFileSync(new URL('../../docs/protection-results.json',import.meta.url)))

test('loss bars charge lost originals before offset and share one axis',()=>{
  const rows=comparison(r.pooled)
  assert.equal(rows[0].actual,80)
  assert.equal(rows[0].allowed,16)
  assert.equal(rows[0].balance.total,-3)
  for(const w of [r.pooled,...r.windows]) for(const p of comparison(w)){
    assert.equal(p.actual<=p.allowed,p.balance.loss.passed)
    assert.equal(p.balance.total,p.balance.local.net+p.balance.new.net)
  }
})

test('trigger accounting counts lists across windows and isolates no-signal proposals',()=>{
  const pooled=activity(r,'ninth',0)
  assert.equal(pooled.opportunities,5018)
  assert.equal(pooled.moved,pooled.author+pooled.co)
  assert.equal(pooled.moved+pooled.weak,activity(r,'fixed',0).moved)
  assert.equal(pooled.lists,pooled.untouched+pooled.moved)
  assert.equal(activity(r,'ninth',2).indirect,77)
})

test('suppressed intervals are not zero gains',()=>{
  const policies=r.decision.policies
  assert.match(evidenceText(policies.ninth.new_evidence,10),/仅 9 人/)
  assert.match(evidenceText(policies.sixth.new_evidence,10),/95%/)
})
