import test from 'node:test'
import assert from 'node:assert/strict'
import {filterRecords,reusable} from '../src/experiments.js'

const a={id:'a0',algorithm:'hybrid',config:{top_k:1,seed:0},metrics:{ndcg:0}}
const b={id:'b1',algorithm:'diverse',config:{top_k:10,seed:42},metrics:{ndcg:.2}}
const filters={query:'',seed:'',algorithm:'',order:'recent'}

test('filters keep seed zero and original order, never drop zero scores',()=>{
  const rows=[a,b,{id:'legacy'}]
  assert.deepEqual(filterRecords(rows,{...filters,seed:0}),[a])
  assert.deepEqual(filterRecords(rows,{...filters,order:'ndcg'}).map(r=>r.id),['b1','a0','legacy'])
  assert.deepEqual(filterRecords(rows,{...filters,query:'#A0'}),[a])
  assert.deepEqual(filterRecords(rows,{...filters,query:'重排',algorithm:'diverse'}),[b])
  assert.equal(rows[0],a)
})

test('reuse only copies reproducible form values',()=>{
  assert.ok(reusable(a))
  assert.ok(!reusable({algorithm:'bpr'}))
  assert.ok(!reusable({...b,config:{...b.config,ablation_variant:'duration'}}))
  assert.ok(!reusable({...b,config:{...b.config,top_k:101}}))
  assert.ok(!reusable({...a,algorithm:'legacy'}))
})
