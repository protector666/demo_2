import test from 'node:test'
import assert from 'node:assert/strict'
import { diversityGrid,diversityStudyIssues,meanDifference,selectedValidation,validationDomains,validationPoints } from '../src/diversity-studies.js'

const metrics=(ndcg=.02)=>({recall:.03,ndcg,coverage:.04})
const diversity=(value=.5)=>({category_ild:value,category_ild_known:value,category_pair_coverage:1,category_known_slot_ratio:1,category_entropy_known:.8,author_unique_ratio:value,author_unique_known_ratio:value,author_known_slot_ratio:1,author_hhi_known:.3,objective:value,evaluated_users:10})
const ranking=()=>[{video_id:'v1',root_ids:['r1'],author_id:'a1',author_status:'known',relevant:false}]
const study=()=>({schema:'diversity-reranking-v1',id:'study',status:'completed',direction:'reranked minus baseline',dataset_version:'v2',snapshot_sha256:'snapshot',protocol_fingerprint:'fixed',recipe_fingerprint:'recipe',top_k:10,seeds:[42,7,2026],counts:{test_users:10,target_events:20},recipe:{candidate_pool_size:100,lambda_grid:[0,.1,.2,.3,.5],validation_ndcg_retention:.95},metadata:{summary:{fit_partition:'train',metadata_sha256:'metadata'}},aggregate:Object.fromEntries(['baseline','reranked'].map(role=>[role,Object.fromEntries(['recall','ndcg','coverage','category_ild','author_unique_ratio','objective','category_known_slot_ratio','author_known_slot_ratio'].map(key=>[key,{mean:.1,std:.02}]))])),runs:[42,7,2026].map(seed=>({seed,base_experiment_id:`base${seed}`,base_artifact_sha256:`sha${seed}`,protocol_fingerprint:'fixed',recipe_fingerprint:'recipe',selected_lambda:.2,selection:{partition:'valid',test_used_for_selection:false,baseline_ndcg:.02,minimum_ndcg:.019,retention_ratio:.95,selected_lambda:.2,validation_users:10,grid:[0,.1,.2,.3,.5]},validation_curve:diversityGrid.map((lambda,index)=>({lambda,metrics:metrics([.02,.0195,.019,.018,.017][index]),diversity:diversity(.25+index*.1),feasible:index<=2,selected:lambda===.2})),baseline_test:{metrics:metrics(),diversity:diversity(.4)},reranked_test:{metrics:metrics(.017),diversity:diversity(.6)},paired:{direction:'right minus left',protocol_fingerprint:'fixed',seed,training_seed:seed,bootstrap_seed:1729,metrics:{recall:{difference:0,ci_lower:-.01,ci_upper:.01},ndcg:{difference:-.003,ci_lower:-.01,ci_upper:.01}}},examples:[{user_id:'user',target_ids:['v2'],baseline:ranking(),reranked:ranking()}]}))})

test('complete reranking evidence uses validation choice and preserves original models',()=>{
  assert.deepEqual(diversityStudyIssues(study()),[])
})

test('validation selection constraint is not silently applied as a test guarantee',()=>{
  const value=study()
  assert.ok(value.runs[0].reranked_test.metrics.ndcg<value.runs[0].baseline_test.metrics.ndcg*.95)
  assert.deepEqual(diversityStudyIssues(value),[])
})

test('test-driven parameter selection is rejected even when saved metrics are valid',()=>{
  const value=study();value.runs[1].selection.partition='test'
  assert.ok(diversityStudyIssues(value).includes('重排强度未确认仅由验证段选择'))
  value.runs[1].selection.partition='valid';value.runs[1].selection.test_used_for_selection=true
  assert.ok(diversityStudyIssues(value).includes('重排强度未确认仅由验证段选择'))
})

test('truncated or duplicate validation grids cannot be displayed as a complete sweep',()=>{
  const truncated=study();truncated.runs[0].validation_curve.pop()
  assert.ok(diversityStudyIssues(truncated).includes('验证曲线、可行条件或选中点凭证不一致'))
  const duplicate=study();duplicate.runs[0].validation_curve[4].lambda=.3
  assert.ok(diversityStudyIssues(duplicate).includes('验证曲线、可行条件或选中点凭证不一致'))
})

test('infeasible or inconsistent chosen strengths do not appear as validation selected',()=>{
  const infeasible=study();infeasible.runs[0].selected_lambda=.5;infeasible.runs[0].selection.selected_lambda=.5;infeasible.runs[0].validation_curve.forEach(point=>{point.selected=point.lambda===.5})
  assert.ok(diversityStudyIssues(infeasible).includes('验证曲线、可行条件或选中点凭证不一致'))
  const mismatch=study();mismatch.runs[0].selected_lambda=.1
  assert.ok(diversityStudyIssues(mismatch).includes('重排强度未确认仅由验证段选择'))
})

test('selection feasibility respects the frozen one-e-minus-fifteen tolerance',()=>{
  const value=study();const point=value.runs[0].validation_curve[3]
  point.metrics.ndcg=value.runs[0].selection.minimum_ndcg-5e-13;point.feasible=false
  assert.deepEqual(diversityStudyIssues(value),[])
  point.feasible=true
  assert.ok(diversityStudyIssues(value).includes('验证曲线、可行条件或选中点凭证不一致'))
})

test('a feasible point cannot replace the best validation objective or its lower-strength tie break',()=>{
  const worse=study();const run=worse.runs[0];run.selected_lambda=.1;run.selection.selected_lambda=.1;run.validation_curve.forEach(point=>{point.selected=point.lambda===.1})
  assert.ok(diversityStudyIssues(worse).includes('验证曲线、可行条件或选中点凭证不一致'))
  const tied=study();const row=tied.runs[0];row.validation_curve[1].diversity=diversity(row.validation_curve[2].diversity.objective)
  assert.ok(diversityStudyIssues(tied).includes('验证曲线、可行条件或选中点凭证不一致'))
  row.selected_lambda=.1;row.selection.selected_lambda=.1;row.validation_curve.forEach(point=>{point.selected=point.lambda===.1})
  assert.deepEqual(diversityStudyIssues(tied),[])
})

test('zero-strength validation point must reproduce the saved baseline metric',()=>{
  const value=study();value.runs[0].validation_curve[0].metrics.ndcg=.021
  assert.ok(diversityStudyIssues(value).includes('验证曲线、可行条件或选中点凭证不一致'))
})

test('different metadata partition, candidate pool or evaluation targets are rejected',()=>{
  const metadata=study();metadata.metadata.summary.fit_partition='full'
  assert.ok(diversityStudyIssues(metadata).includes('训练段元数据凭证缺失'))
  const pool=study();pool.recipe.candidate_pool_size=1000
  assert.ok(diversityStudyIssues(pool).includes('固定候选池、Top-K或验证选择配方不一致'))
  const protocol=study();protocol.runs[2].protocol_fingerprint='other'
  assert.ok(diversityStudyIssues(protocol).includes('存在不同评价协议或重排配方'))
})

test('training seed and bootstrap identity stay separate and complete',()=>{
  const seed=study();seed.runs[0].paired.training_seed=1729
  assert.ok(diversityStudyIssues(seed).includes('配对差值方向、训练种子或重采样种子不一致'))
  const missing=study();missing.runs.pop()
  assert.ok(diversityStudyIssues(missing).includes('重排运行的种子不一致'))
})

test('paired direction and finite ordered intervals must match the comparison',()=>{
  const direction=study();direction.direction='baseline minus reranked'
  assert.ok(diversityStudyIssues(direction).includes('重排差值方向凭证不一致'))
  const interval=study();interval.runs[2].paired.metrics.ndcg.ci_upper=null
  assert.ok(diversityStudyIssues(interval).includes('配对差值区间缺失或无效'))
})

test('missing observations and missing metadata are not converted to zero or diversity gains',()=>{
  const missing=study();missing.runs[0].reranked_test.metrics.ndcg=null
  assert.ok(diversityStudyIssues(missing).includes('固定测试指标或多样性分母凭证缺失'))
  const unknown=study();unknown.runs[0].reranked_test.diversity={...diversity(0),category_ild_known:null,category_pair_coverage:0,category_known_slot_ratio:0,category_entropy_known:null,author_unique_known_ratio:null,author_known_slot_ratio:0,author_hhi_known:null}
  assert.deepEqual(diversityStudyIssues(unknown),[])
})

test('validation chart projection never reads selected test metrics',()=>{
  const value=study(),run=value.runs[0],points=validationPoints(run)
  assert.equal(points[2].ndcg,.019)
  assert.notEqual(points[2].ndcg,run.reranked_test.metrics.ndcg)
  assert.equal(selectedValidation(run).lambda,.2)
  assert.equal(points.filter(point=>point.selected).length,1)
})

test('chart scales expose the validation tradeoff and never inherit test values',()=>{
  const run=study().runs[0]
  run.validation_curve.forEach((point,index)=>{point.diversity.objective=.95+index*.01})
  run.reranked_test.metrics.ndcg=1
  const domains=validationDomains(run)
  assert.ok(domains.x[0]>.9*100&&domains.x[1]>=99&&domains.x[1]<=100)
  assert.ok(domains.y[0]<=1.7&&domains.y[1]>=2&&domains.y[1]<10)
  assert.deepEqual(validationDomains(null),{x:[0,100],y:[0,100]})
})

test('means and examples require real saved observations',()=>{
  const value=study();value.aggregate.reranked.recall.mean=.12
  assert.ok(Math.abs(meanDifference(value,'recall')-.02)<1e-12)
  delete value.aggregate.reranked.recall.mean
  assert.equal(meanDifference(value,'recall'),null)
  assert.ok(diversityStudyIssues(value).includes('三种子汇总指标或样本标准差缺失'))
  const duplicate=study();duplicate.runs[0].examples[0].baseline.push(ranking()[0])
  assert.ok(diversityStudyIssues(duplicate).includes('固定用户列表样例凭证不完整'))
})
