import test from 'node:test'
import assert from 'node:assert/strict'
import { comparisonLines, decision, measurementRows, pairedIds } from '../src/reliability.js'

test('agreement alone is insufficient and a zero endpoint is inconclusive',()=>{
  assert.match(decision({interval:[0,.03],all_positive:true}),/包含零/)
  assert.match(decision({interval:[-.01,.03],all_positive:true}),/不确定/)
  assert.match(decision({interval:[.01,.03],all_positive:false}),/方向不一致/)
  assert.match(decision({interval:[.01,.03],all_positive:true}),/均提高/)
  assert.match(decision({interval:[-.03,-.02]}),/退化/)
  assert.match(decision({interval:null}),/无法估计/)
})

test('confidence lines use a common zero, preserve missing intervals and include both extrema',()=>{
  const pair={seeds:[{seed:7,metrics:{ndcg:{delta:0,interval:null}}},
    {seed:42,metrics:{ndcg:{delta:-.002,interval:[-.005,.001]}}}],
    metrics:{ndcg:{delta:-.001,interval:[-.002,.0009]}}}
  const {limit,rows}=comparisonLines(pair,'ndcg')
  assert.equal(limit,.005)
  assert.equal(rows[0].x,50)
  assert.equal(rows[0].width,null)
  assert.equal(rows[1].left,0)
  assert.equal(rows[1].width,60)
  assert.equal(rows[2].seed,null)
  assert.equal(rows[2].x,40)
  assert.equal(pair.seeds.length,2)
})

test('paired drilldown requires both exact IDs in one verified group and always orders raw first',()=>{
  const settings=[{seed:7,id:'b',variant:'multi'},{seed:7,id:'a',variant:'raw'},{seed:42,id:'c',variant:'raw'}]
  const groups=[{rows:[{id:'b'},{id:'a'},{id:'c'}]}]
  assert.deepEqual(pairedIds(settings,7,groups),['a','b'])
  assert.deepEqual(pairedIds(settings,42,groups),[])
  assert.deepEqual(pairedIds(settings,7,[{rows:[{id:'a'}]},{rows:[{id:'b'}]}]),[])
})

test('time dots follow model identity through rotated orders and share one millisecond scale',()=>{
  const run=(model,n)=>({model,rank_ns:n*1e6,fit_ns:n*1e7})
  const timing={summary:{raw:{rank:{median_ms:2,max_ms:3},amortized_ms:.2},
    multi:{rank:{median_ms:3,max_ms:4},amortized_ms:.3}},
    rounds:[[run('raw',1),run('multi',4)],[run('multi',2),run('raw',3)]]}
  const [a,b]=measurementRows(timing,'rank')
  assert.deepEqual(a.positions,[25,75])
  assert.deepEqual(b.samples,[4,2])
  assert.equal(a.center,50)
  assert.equal(b.amortized,.3)
  assert.equal(timing.rounds[1][0].model,'multi')
})
