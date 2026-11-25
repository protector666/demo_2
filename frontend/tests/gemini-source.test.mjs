import test from 'node:test'
import assert from 'node:assert/strict'
import {catalogFreshness,fieldStatus,searchFields,fileSize} from '../src/gemini-source.js'

test('metadata status requires every input and never claims SHA verification',()=>{
  const checks=['interactions','categories','dictionary','recovered','recovery_manifest'].map(key=>({key,status:'metadata_matches'}))
  const payload={available:true,freshness:{mode:'metadata_only',inputs_match:true,checks}}
  assert.equal(catalogFreshness(payload).matches,true)
  assert.equal(catalogFreshness(payload).label,'文件元信息与审计时一致')
  for(const bad of [{...payload,freshness:{...payload.freshness,checks:checks.slice(1)}},
    {...payload,freshness:{...payload.freshness,checks:checks.map(x=>x.key==='dictionary'?{...x,status:'missing'}:x)}},
    {...payload,freshness:{...payload.freshness,inputs_match:false}}])assert.equal(catalogFreshness(bad).matches,false)
  assert.equal(catalogFreshness(null).matches,false)
})

test('source click and derived view have distinct origin labels and searchable warnings',()=>{
  const fields=[{name:'click',in_source:true,in_dictionary:false,note:'CTR 口径未知'},
    {name:'effective_view',in_source:false,in_dictionary:true,description:'有效观看超过3秒'}]
  assert.equal(fieldStatus(fields[0]),'原始字段 · 未说明')
  assert.equal(fieldStatus(fields[1]),'派生口径 · 原件无此列')
  assert.deepEqual(searchFields(fields,' ctr '),[fields[0]])
  assert.deepEqual(searchFields(fields,'有效观看'),[fields[1]])
  assert.equal(searchFields(fields,'不存在').length,0)
})

test('small auxiliary files retain a visible nonzero size and correct binary units',()=>{
  assert.equal(fileSize(31506),'30.8 KiB')
  assert.equal(fileSize(13378),'13.1 KiB')
  assert.equal(fileSize(834754018),'796.1 MiB')
  assert.equal(fileSize(null),'大小未知')
})
