import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { newTargets, missedShare, conclusion, status } from '../src/retrieval.js'

const report=JSON.parse(readFileSync(new URL('../../docs/retrieval-results.json',import.meta.url)))

test('new targets exclude local items, switch by policy and add across windows',()=>{
  const all=newTargets(report,-1,'mixed')
  assert.deepEqual(all,{reachable:1590,retrieved:75,hits:6})
  assert.equal(newTargets(report,0,'mixed').hits,4)
  assert.equal(newTargets(report,-1,'wide').hits,0)
  assert.equal(report.windows.reduce((a,w,i)=>a+newTargets(report,i,'author').hits,0),7)
  assert.equal(missedShare(report.prior),1125/5828)
  assert.equal(missedShare({expanded:0,unseen:0}),null)
})

test('primary retrieval evidence stays distinct from deployment gates',()=>{
  assert.equal(status(report.gates.mixed),'通过')
  assert.equal(status(report.gates.wide),'覆盖不足')
  assert.equal(status({checks:{budget:false}}),'超预算')
  assert.match(conclusion(report.decision),/未同时/)
  assert.match(conclusion({retrieval_gain:false}),/未确认/)
  assert.match(conclusion({supported:true}),/通过/)
})
