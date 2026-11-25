import test from 'node:test'
import assert from 'node:assert/strict'
import { matchedComparisons,matchedStudyIssues } from '../src/matched-studies.js'
import { trainingVariantLabel } from '../src/studies.js'

const metrics=()=>({recall:.005,ndcg:.003,coverage:.004})
const study=()=>({schema:'matched-support-v1',status:'completed',direction:'target minus matched control',dataset_version:'v2',snapshot_sha256:'sha',protocol_fingerprint:'fixed',parent_study:{id:'parent',manifest_sha256:'parent-sha'},seeds:[42,7,2026],comparisons:matchedComparisons.map(spec=>({id:spec.id,target_variant:spec.targetVariant,control_variant:spec.controlVariant,runs:[42,7,2026].map(seed=>({seed,target_experiment_id:`target${seed}`,control_experiment_id:`control${seed}`,protocol_fingerprint:'fixed',target_metrics:metrics(),control_metrics:metrics(),paired:{seed,training_seed:seed,bootstrap_seed:1729,protocol_fingerprint:'fixed',direction:'right minus left',metrics:{recall:{difference:0,ci_lower:-.001,ci_upper:.001},ndcg:{difference:0,ci_lower:-.001,ci_upper:.001}}},support:{target_pairs:23304,control_pairs:23304,per_user_counts_match:true,mandatory_pairs_retained:true}}))}))})

test('complete count-matched controls preserve fixed targets, seeds and mandatory feedback',()=>{
  assert.deepEqual(matchedStudyIssues(study()),[])
})

test('equal global count cannot conceal unequal per-user positive histories',()=>{
  const value=study();value.comparisons[0].runs[1].support.per_user_counts_match=false
  assert.ok(matchedStudyIssues(value).includes('逐用户正例对数未确认一致'))
  value.comparisons[0].runs[1].support.per_user_counts_match=true
  value.comparisons[0].runs[1].support.control_pairs=23303
  assert.ok(matchedStudyIssues(value).includes('逐用户正例对数未确认一致'))
})

test('unknown mandatory retention is not presented as a successful match',()=>{
  const value=study();delete value.comparisons[1].runs[0].support.mandatory_pairs_retained
  assert.ok(matchedStudyIssues(value).includes('已知正向互动的保留凭证缺失'))
})

test('matched study rejects altered protocol on either comparison or paired evidence',()=>{
  const changed=study();changed.comparisons[0].runs[0].protocol_fingerprint='changed'
  assert.ok(matchedStudyIssues(changed).includes('存在不同评价目标或候选协议'))
  const missing=study();delete missing.comparisons[1].runs[0].paired.protocol_fingerprint
  assert.ok(matchedStudyIssues(missing).includes('存在不同评价目标或候选协议'))
})

test('matched runs cannot use bootstrap identity as training seed or drop a seed',()=>{
  const wrong=study();wrong.comparisons[1].runs[2].paired.training_seed=1729
  assert.ok(matchedStudyIssues(wrong).includes('配对比较的训练种子不一致'))
  const incomplete=study();incomplete.comparisons[0].runs.pop()
  assert.ok(matchedStudyIssues(incomplete).includes('匹配对照的训练种子不一致'))
})

test('mismatched arms or missing parent cannot borrow the original study provenance',()=>{
  const duplicated=study();duplicated.comparisons[1]={...duplicated.comparisons[0]}
  assert.ok(matchedStudyIssues(duplicated).includes('两项匹配对照不完整或重复'))
  const missing=study();delete missing.parent_study.manifest_sha256
  assert.ok(matchedStudyIssues(missing).includes('原消融研究的关联凭证缺失'))
})

test('missing observed score is never silently displayed as zero',()=>{
  const value=study();value.comparisons[1].runs[2].control_metrics.ndcg=null
  assert.ok(matchedStudyIssues(value).includes('真实运行指标缺失或无效'))
})

test('experiment list names matched controls from their explicit saved training variant',()=>{
  assert.equal(trainingVariantLabel({config:{ablation_variant:'matched_duration'}}),'等量观看正例对照')
  assert.equal(trainingVariantLabel({config:{ablation_variant:'matched_combined'}}),'等量多行为正例对照')
})

test('direction evidence must agree with the displayed target-minus-control comparison',()=>{
  const value=study();value.direction='matched control minus target'
  assert.ok(matchedStudyIssues(value).includes('匹配差值方向凭证不一致'))
  value.direction='target minus matched control';value.comparisons[0].runs[0].paired.direction='left minus right'
  assert.ok(matchedStudyIssues(value).includes('配对差值方向凭证不一致'))
})

test('missing, inverted or nonfinite paired intervals cannot appear as complete evidence',()=>{
  const missing=study();delete missing.comparisons[1].runs[0].paired.metrics.ndcg.ci_lower
  assert.ok(matchedStudyIssues(missing).includes('配对差值区间缺失或无效'))
  const inverted=study();inverted.comparisons[0].runs[0].paired.metrics.recall={difference:0,ci_lower:.01,ci_upper:-.01}
  assert.ok(matchedStudyIssues(inverted).includes('配对差值区间缺失或无效'))
  const nonfinite=study();nonfinite.comparisons[0].runs[0].paired.metrics.recall.difference=NaN
  assert.ok(matchedStudyIssues(nonfinite).includes('配对差值区间缺失或无效'))
})
