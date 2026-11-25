import test from 'node:test'
import assert from 'node:assert/strict'
import { benchmarkIssues,confidenceMeaning } from '../src/vk-benchmark.js'
import { vkBenchmarkAvailability } from '../src/quality.js'

function complete(){
  const count={positive_events:10,cold_user_events:1,cold_item_events:2,seen_target_events:1,duplicate_target_events:1,target_events:5,evaluated_users:3}
  return {schema:'vk-official-benchmark-v1',dataset_id:'vk_lsvd',top_k:10,protocol_fingerprint:'a'.repeat(64),snapshot_sha256:'b'.repeat(64),
    counts:{valid:{...count},test:{...count}},selection:{partition:'valid',test_used_for_selection:false,neighbors:20,grid:[20,50,100].map(neighbors=>({neighbors,metrics:{ndcg:.1}}))},
    results:{popularity:{recall:.1,ndcg:.05,coverage:.2},itemknn:{recall:.11,ndcg:.06,coverage:.3}},
    paired:{protocol_fingerprint:'a'.repeat(64),paired_users:3,direction:'right minus left',metrics:{recall:{difference:.01,ci_lower:-.1,ci_upper:.1},ndcg:{difference:.01,ci_lower:-.1,ci_upper:.1}}}}
}

test('VK official capability never opens legacy precise-time protocols',()=>{
  const source={id:'vk_lsvd',status:'ready',rows:43158,capabilities:{official_splits:true,precise_time:false},quality:{source_quality:{status:'official_files_verified'}}}
  assert.equal(vkBenchmarkAvailability(source),true)
  for(const value of [{...source,id:'shortvideo'},{...source,rows:0},{...source,quality:{}},{...source,capabilities:{official_splits:true,precise_time:true}}])assert.equal(vkBenchmarkAvailability(value),false)
})
test('complete independent VK evidence permits display',()=>assert.deepEqual(benchmarkIssues(complete()),[]))
test('validation ties cannot be replaced by a test-selected setting',()=>{
  const study=complete();study.selection.neighbors=100
  assert.match(benchmarkIssues(study).join('；'),/选择不符合验证/)
  study.selection.neighbors=20;study.selection.test_used_for_selection=true
  assert.match(benchmarkIssues(study).join('；'),/验证选参凭证/)
})
test('missing or nonnumeric grid evidence is rejected without throwing',()=>{
  for(const bad of [[],[{neighbors:20}], [{neighbors:20,metrics:{ndcg:null}}]]){
    const study=complete();study.selection.grid=bad;assert.ok(benchmarkIssues(study).length)
  }
})
test('cold target exclusions cannot silently disappear from denominators',()=>{
  const study=complete();study.counts.test.cold_item_events=0
  assert.match(benchmarkIssues(study).join('；'),/test的目标排除与分母/)
})
test('cross-source values and a mismatched paired cohort cannot be charted',()=>{
  const study=complete();study.dataset_id='shortvideo';study.paired.paired_users=4
  assert.ok(benchmarkIssues(study).length>=2)
})
test('missing numeric accuracy or inconsistent paired differences never become zero',()=>{
  const study=complete();study.results.itemknn.ndcg=null
  assert.match(benchmarkIssues(study).join('；'),/指标缺失/)
  const second=complete();second.paired.metrics.recall.difference=-.2
  assert.match(benchmarkIssues(second).join('；'),/配对区间/)
})
test('paired interpretation separates within-sample uncertainty and online claims',()=>{
  assert.match(confidenceMeaning({ci_lower:-.1,ci_upper:.2}),/包含零/)
  assert.match(confidenceMeaning({ci_lower:.01,ci_upper:.2}),/不代表跨样本或线上/)
  assert.equal(confidenceMeaning(null),'区间未保存')
})
