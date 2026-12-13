import test from 'node:test'
import assert from 'node:assert/strict'
import { experimentPreview, comparisonMismatches, protocolFingerprint, rankingPercent, intervalText } from '../src/experiments.js'

const experiment = overrides => ({
  id:'one', dataset_id:'shortvideo', status:'completed', algorithm:'popularity',
  config:{dataset_version:'current',top_k:10,protocol_fingerprint:'shared-protocol'},
  protocol:{fingerprint:'shared-protocol'}, ...overrides,
})

test('same saved protocol permits different actual models', () => {
  assert.deepEqual(comparisonMismatches([experiment(), experiment({algorithm:'itemknn'})]), [])
})

test('identical legacy text and missing values do not prove comparability', () => {
  const old = experiment({config:{dataset_version:'old',top_k:10},protocol:'same old text'})
  assert.deepEqual(comparisonMismatches([old, old]), ['协议指纹凭证缺失'])
  assert.ok(comparisonMismatches([experiment({config:{}})]).includes('数据版本凭证缺失'))
})

test('fingerprint binds the cohort and candidate rules even when headline counts match', () => {
  const changed = experiment({config:{dataset_version:'current',top_k:10,protocol_fingerprint:'different-cohort'},protocol:{fingerprint:'different-cohort'}})
  assert.deepEqual(comparisonMismatches([experiment(), changed]), ['协议指纹不同'])
})

test('conflicting saved fingerprints and incomplete experiments cannot compare', () => {
  assert.equal(protocolFingerprint(experiment({protocol:{fingerprint:'other'}})), '')
  assert.ok(comparisonMismatches([experiment(), experiment({status:'failed'})]).includes('存在未完成实验'))
})

test('canonical structured protocol is used while legacy protocol text remains explanatory', () => {
  const saved=experiment({config:{dataset_version:'current',top_k:10,evaluation_protocol:{fingerprint:'saved-structure'}},protocol:'human readable summary'})
  assert.equal(protocolFingerprint(saved),'saved-structure')
  assert.equal(protocolFingerprint(experiment({config:{protocol_fingerprint:'mismatch',evaluation_protocol:{fingerprint:'saved-structure'}}})), '')
})

test('different source, snapshot, or K cannot enter a shared chart', () => {
  assert.ok(comparisonMismatches([experiment(),experiment({dataset_id:'vk_lsvd'})]).includes('数据源不同'))
  assert.ok(comparisonMismatches([experiment(),experiment({config:{dataset_version:'old',top_k:10,protocol_fingerprint:'shared-protocol'}})]).includes('数据版本不同'))
  assert.ok(comparisonMismatches([experiment(),experiment({config:{dataset_version:'current',top_k:20,protocol_fingerprint:'shared-protocol'}})]).includes('Top-K不同'))
})

test('rare rates remain visible and missing intervals never become zero confidence', () => {
  assert.equal(rankingPercent(0.00024), '0.024%')
  assert.equal(intervalText(null), '未保存')
  assert.equal(intervalText([null,0.1]), '未保存')
  assert.equal(intervalText([0,0]), '0.000% – 0.000%')
})

test('report preview reads the saved config, including zero seeds and historical versions',()=>{
  const row=experiment({algorithm:'bpr',config:{dataset_version:'old',seed:0,ablation_variant:'multi',top_k:10},metrics:{ndcg:0.01234}})
  assert.deepEqual(experimentPreview(row),['BPR-MF · 加入多行为',0,'old','1.234% @10'])
  assert.deepEqual(experimentPreview({algorithm:'itemknn'}),['ItemKNN','—','未记录','—'])
})
