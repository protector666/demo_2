import test from 'node:test'
import assert from 'node:assert/strict'
import { initialPair, experimentTitle, flowParts, flowPath, points, caseReason } from '../src/diagnostics.js'

function row(id, algorithm, seed=42, ablation_variant) {
  return {id, algorithm, config:{seed, ablation_variant}}
}

test('default pair favors the recorded baseline and a raw same-seed comparison', () => {
  const rows = [row('a','bpr',42,'duration'),row('b','bpr',7),row('c','popularity'),row('d','bpr')]
  assert.deepEqual(initialPair(rows),['c','d'])
  assert.deepEqual(initialPair(rows.slice(0,3)),['c','a'])
  assert.deepEqual(initialPair([rows[0]]),['a'])
  assert.deepEqual(initialPair([]),[])
  assert.equal(experimentTitle(rows[0]),'BPR-MF · 时长校准')
  assert.equal(experimentTitle(rows[3]),'BPR-MF · 观看基线')
})

test('a BPR-only seed uses the raw control regardless of experiment creation order', () => {
  const rows=[row('a','bpr',7,'matched_duration'),row('b','bpr',7,'multi'),row('c','bpr',7)]
  assert.deepEqual(initialPair(rows),['c','b'])
  assert.deepEqual(initialPair(rows.reverse()),['c','b'])
})

test('disjoint event paths keep the warm-user exclusions separate from catalog and targets', () => {
  const counts = {positive_events:9302, new_user_events:170, insufficient_history_events:114,
    cold_user_events:284, cold_item_events:6102, target_events:2902, seen_target_events:14, duplicate_target_events:0}
  const parts = flowParts(counts)
  assert.deepEqual(parts.map(p=>p.count),[2902,6102,298])
  assert.equal(parts.reduce((sum,p)=>sum+p.count,0),counts.positive_events)
  assert.equal(parts[0].share,2902/9302)
  assert.ok(parts.every((part,i)=>!flowPath(parts,i).includes('NaN')))
  assert.equal(flowParts({...counts,positive_events:0})[0].share,null)
})

test('delta is in percentage points and unavailable measures stay distinct from zero', () => {
  assert.equal(points(.0015),'+0.150')
  assert.equal(points(-.0031),'-0.310')
  assert.equal(points(0),'0.000')
  assert.equal(points(null),'—')
})

test('case explanations distinguish actual neighbor evidence from fallback', () => {
  assert.match(caseReason({method:'item_similarity', source:'0004',contribution:.1496}),/#0004.*0.150/)
  assert.match(caseReason({method:'popularity_fallback'}),/补位/)
  assert.match(caseReason({method:'unverified'}),/未核验/)
  assert.match(caseReason({method:'bpr_score', affinity:1.2, bias:-.4, score:.8}),/1.2000.*-0.4000.*0.8000/)
})
