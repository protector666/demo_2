import test from 'node:test'
import assert from 'node:assert/strict'
import {describeScope,readPresets,restoreFilters,settingsIssue} from '../src/reports.js'

const saved={dataset_id:'vk_lsvd',dataset_version:'v1',kind:'behaviors',fields:['user_id'],format:'csv',
  week:0,completion_threshold:.8,q:'12',sort:'time',direction:'asc'}
test('week zero survives restore and incompatible date filters are cleared',()=>{
  assert.deepEqual(restoreFilters(saved),{start:'',end:'',week:0,category:'',exposurePolicy:'',threshold:.8})
  assert.match(describeScope(saved),/第 0 周.*12.*时间升序/)
  assert.equal(settingsIssue(saved,{id:'vk_lsvd',version:'v1'}),'')
  assert.ok(settingsIssue(saved,{id:'shortvideo',version:'v1'}))
  assert.ok(settingsIssue(saved,{id:'vk_lsvd',version:'v2'}))
})
test('broken presets are ignored and experiment restore leaves behavior filters alone',()=>{
  assert.deepEqual(readPresets({getItem:()=>'{'} ,'x'),[])
  assert.deepEqual(readPresets({getItem:()=>'[null,{}]'} ,'x'),[])
  assert.deepEqual(restoreFilters({kind:'experiments'}),{})
})
