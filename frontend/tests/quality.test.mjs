import test from 'node:test'
import assert from 'node:assert/strict'
import { sourceQuality,evaluationAvailability,periodAxisLabel,recordPeriod,recordSource,samplingDescription,deduplicationDescription } from '../src/quality.js'

const vk={id:'vk_lsvd',rows:1200,time_granularity:'week',capabilities:{precise_time:false}}

test('official byte matching has a distinct label without claiming unbiased exposure',()=>{
  const quality=sourceQuality({...vk,quality:{source_quality:{status:'official_files_verified',upstream_verified:false}}})
  assert.equal(quality.label,'官方发布文件字节已核对')
  assert.equal(quality.upstream_verified,false)
  assert.match(quality.detail,/不代表平台曝光完整/)
})

test('weekly rows do not authorize the existing precise-time evaluation protocol',()=>{
  const availability=evaluationAvailability(vk)
  assert.equal(availability.supported,false)
  assert.match(availability.reason,/官方周次/)
  assert.match(availability.reason,/通用精确时间实验与逐用户推荐演示仍不适用/)
  assert.equal(evaluationAvailability({...vk,capabilities:{precise_time:true}}).supported,true)
})

test('missing source metadata and empty sources never enable training',()=>{
  assert.equal(evaluationAvailability(undefined).supported,false)
  assert.equal(evaluationAvailability({rows:20}).supported,false)
  assert.equal(evaluationAvailability({rows:0,capabilities:{precise_time:true}}).supported,false)
})

test('weekly labels stay complete while only ISO calendar dates are shortened',()=>{
  assert.equal(periodAxisLabel('official_week_00','week'),'official_week_00')
  assert.equal(periodAxisLabel('2026-11-15','week'),'2026-11-15')
  assert.equal(periodAxisLabel('2026-11-15','day'),'11-15')
  assert.equal(periodAxisLabel('unknown-date','day'),'unknown-date')
})

test('official week zero and row zero survive display without inventing a date',()=>{
  const row={official_week:0,official_split:'train',source_file:'train/week_00.parquet',source_row:0,period:'week_00'}
  assert.equal(recordPeriod(row,vk),'官方周次 00')
  assert.equal(recordSource(row),'split: train · train/week_00.parquet · 零基行 0')
  assert.equal(recordPeriod({period:'2026-11-15'},{time_granularity:'day'}),'2026-11-15')
})

test('opaque source objects and absent coordinates are not rendered as provenance',()=>{
  assert.equal(recordSource({source_context:{split:'train'},source_row_ids:[{file:'one',row:0}]}),'')
  assert.equal(recordSource({official_split:{name:'train'},source_file:{path:'one'},source_row:'0'}),'')
  assert.equal(recordPeriod({official_week:null},vk),'未记录')
})

test('VK hash cohorts describe downloaded official splits rather than platform-wide windows',()=>{
  const description=samplingDescription({...vk,quality:{sampling_config:{method:'training_user_sha256_cohort',selected_users:1000,seed:42,window_complete:true}}})
  assert.match(description,/训练用户哈希/)
  assert.match(description,/1000 位用户/)
  assert.match(description,/已下载官方 split/)
  assert.match(description,/范围限于已下载子样本/)
  assert.doesNotMatch(description,/前 .*原始行的顺序样本/)
})

test('ShortVideo cohort wording and saved deduplication evidence remain intact',()=>{
  const dataset={id:'shortvideo',rows:100,quality:{sampling_config:{method:'user_hash_cohort',selected_users:2,seed:42,window_complete:true},deduplication:'已保存的去重证据'}}
  assert.match(samplingDescription(dataset),/保留这些用户的完整观察窗口/)
  assert.equal(deduplicationDescription(dataset),'已保存的去重证据')
  assert.match(deduplicationDescription(vk),/零基行号/)
  assert.match(deduplicationDescription(vk),/不推断同次曝光或跨行去重/)
})
