import test from 'node:test'
import assert from 'node:assert/strict'
import { factorCells,studyIssues,seedSummary,intervalMeaning,trainingVariantLabel,trainingCoverage } from '../src/studies.js'

const study = () => ({status:'completed',dataset_version:'version',snapshot_sha256:'sha',protocol_fingerprint:'fixed',seeds:[42,7,2026],variants:factorCells.map((cell,index)=>({
  variant:String(index),duration_calibrated:cell.duration,multi_behavior:cell.behavior,runs:[42,7,2026].map(seed=>({seed,protocol_fingerprint:'fixed'})),paired:[42,7,2026].map(seed=>({seed,training_seed:seed,bootstrap_seed:1729})),
}))})

test('complete factorial study preserves all four training factors and common seeds',()=>{
  assert.deepEqual(studyIssues(study()),[])
})
test('missing or duplicate factors cannot produce an apparently complete comparison',()=>{
  const value=study();value.variants[3]={...value.variants[2]}
  assert.ok(studyIssues(value).includes('四组训练因素不完整或重复'))
  value.variants.pop()
  assert.ok(studyIssues(value).includes('四组训练因素不完整或重复'))
})
test('unknown provenance and incomplete training seeds cannot inherit current study truth',()=>{
  const value=study();value.protocol_fingerprint='';value.variants[0].runs.pop()
  assert.ok(studyIssues(value).includes('评价协议凭证缺失'))
  assert.ok(studyIssues(value).includes('四组使用的训练种子不一致'))
  value.variants[1].runs[0].protocol_fingerprint='changed-target'
  assert.ok(studyIssues(value).includes('存在不同评价目标或候选协议'))
})
test('seed dispersion is not silently converted from missing data to zero',()=>{
  assert.equal(seedSummary({mean:.005,std:.001}),'0.500% ± 0.100 个百分点')
  assert.equal(seedSummary({mean:.005}),'未保存')
  assert.equal(seedSummary({mean:0,std:0}),'0.000% ± 0.000 个百分点')
})
test('per-seed positive confidence interval never states overall algorithm improvement',()=>{
  assert.equal(intervalMeaning({ci_lower:.001,ci_upper:.002}),'该种子区间为正')
  assert.equal(intervalMeaning({ci_lower:0,ci_upper:.002}),'该种子区间跨 0')
  assert.equal(intervalMeaning({ci_lower:-.001,ci_upper:-.0001}),'该种子区间为负')
  assert.equal(intervalMeaning({ci_lower:null,ci_upper:.1}),'区间未保存')
})
test('training factors require a saved variant and never infer a missing label',()=>{
  assert.equal(trainingVariantLabel({algorithm:'bpr',config:{}}),'')
  assert.equal(trainingVariantLabel({config:{ablation_variant:'combined'}}),'时长校准 + 多行为')
  assert.equal(trainingVariantLabel({config:{ablation_variant:'unknown'}}),'')
})
test('sparse training histories remain in the fixed evaluation denominator',()=>{
  assert.equal(trainingCoverage({}),null)
  assert.deepEqual(trainingCoverage({retained_history:{test:{evaluated_users:488,users_with_zero_training_positive_pairs:4,users_with_one_training_positive_pair:3}}}),{users:488,zero:4,one:3})
})
test('paired evidence cannot relabel all training seeds with the bootstrap seed',()=>{
  const value=study()
  value.variants[1].paired=value.variants[1].paired.map(pair=>({...pair,seed:1729,training_seed:1729}))
  assert.ok(studyIssues(value).includes('配对比较的训练种子不一致'))
  const missing=study();delete missing.variants[0].paired[0].bootstrap_seed
  assert.ok(studyIssues(missing).includes('配对重采样种子凭证缺失'))
  const contradictory=study();contradictory.variants[2].paired[0].seed=1729
  assert.ok(studyIssues(contradictory).includes('配对比较的训练种子不一致'))
})
