import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { studies, highlights, primaryResult } from '../src/vkGuide.js'

test('each study has one destination, retaining keyboard order', () => {
  assert.deepEqual(studies.map(row => row[0]), [
    'official','weekly','refresh','cadence','fusion','budget','retrieval','quota','rerank','protection'
  ])
})

test('find the planned contrast even if comparisons are reordered', () => {
  for (const topic of highlights) {
    const report = JSON.parse(readFileSync(new URL('../../docs/'+topic[0]+'-results.json',import.meta.url)))
    const expected = report.pooled.comparisons[0]
    report.pooled.comparisons.reverse()
    const result = primaryResult(report,topic)
    assert.equal(result.users,report.pooled.users)
    assert.equal(result.supported,report.decision.supported)
    if (topic[0] === 'protection') {
      assert.equal(result.total,expected.balance.total)
      assert.equal(result.lost,expected.balance.local.lost)
      assert.equal(result.limit,expected.balance.loss.allowance)
    } else {
      assert.equal(result.delta,expected.ndcg.delta)
      assert.deepEqual(result.interval,expected.ndcg.interval)
    }
    report.pooled.comparisons.pop()
    assert.equal(primaryResult(report,topic),null)
  }
})

test('missing report, decision or interval cannot imply a benefit', () => {
  const [topic] = highlights
  const pair = {left:'author',right:'balanced',ndcg:{delta:0.01}}
  const report = {pooled:{users:1,comparisons:[pair]},decision:{supported:true}}
  assert.equal(primaryResult(null,topic),null)
  assert.equal(primaryResult(report,topic),null)
  pair.ndcg.interval = [0,0.02]
  delete report.decision
  assert.equal(primaryResult(report,topic),null)
})
