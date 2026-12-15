import test from 'node:test'
import assert from 'node:assert/strict'
import { validateMapping } from '../src/import-mapping.js'

const fields = {user_id:'人', video_id:'视频', duration:'秒', watch_time:'观看', period:'周期'}

test('mapping allows custom names and rejects ambiguous or missing inputs', () => {
  assert.equal(validateMapping(fields, 'shortvideo'), '')
  assert.match(validateMapping({...fields, video_id:'人'}, 'shortvideo'), /同一列/)
  assert.match(validateMapping({...fields, user_id:''}, 'shortvideo'), /补齐/)
  assert.match(validateMapping({...fields, period:''}, 'shortvideo'), /日期/)
})

test('weekly data cannot silently use a timestamp', () => {
  assert.equal(validateMapping(fields, 'vk_lsvd'), '')
  assert.match(validateMapping({...fields, event_time:'time'}, 'vk_lsvd'), /周次/)
  assert.equal(validateMapping({...fields, event_time:'time', period:''}, 'shortvideo'), '')
})
