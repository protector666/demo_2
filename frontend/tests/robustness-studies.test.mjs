import test from 'node:test'
import assert from 'node:assert/strict'
import { robustnessAxes,robustnessStudyIssues,groupRun,intervalRows,intervalDomain,intervalPosition,groupSupport } from '../src/robustness-studies.js'

function group(id,users,targets){
  const empty=users===0
  const baseline=empty?null:.1,reranked=empty?null:.12,difference=empty?null:.02
  const metric=()=>({difference,ci_lower:empty?null:-.01,ci_upper:empty?null:.05,interval_excludes_zero:empty?null:false})
  const aggregate=mean=>({mean,std:empty?null:0})
  return {id,label:id,n_users:users,n_targets:targets,target_user_sha256:`hash-${id}`,low_support:users<30,
    runs:[42,7,2026].map(seed=>({seed,protocol_fingerprint:'fixed',baseline:{recall:baseline,ndcg:baseline},reranked:{recall:reranked,ndcg:reranked},hit_counts:{baseline:empty?0:1,reranked:empty?0:Math.min(2,targets)},paired:{direction:'reranked minus baseline',protocol_fingerprint:'fixed',paired_users:users,training_seed:seed,bootstrap_seed:1729,bootstrap_samples:2000,metrics:{recall:metric(),ndcg:metric()}}})),
    aggregate:{baseline:{recall:aggregate(baseline),ndcg:aggregate(baseline)},reranked:{recall:aggregate(reranked),ndcg:aggregate(reranked)},difference:{recall:aggregate(difference),ndcg:aggregate(difference)}}}
}
function study(){
  const sizes={activity:[[2,4],[2,16],[0,0],[0,0]],target_count:[[2,2],[1,4],[1,14]],duration:[[3,8],[3,8],[1,4],[0,0],[0,0]]}
  return {schema:'subgroup-robustness-v1',status:'completed',id:'report',dataset_id:'shortvideo',dataset_version:'v2',snapshot_sha256:'snapshot',protocol_fingerprint:'fixed',recipe_fingerprint:'groups',top_k:10,seeds:[42,7,2026],source_study:{id:'source',manifest_sha256:'source-sha',recipe_fingerprint:'original-recipe'},recipe:{low_support_users:30,bootstrap_samples:2000,bootstrap_seed:1729,test_used_for_selection:false,diagnostic_only:true},counts:{test_users:4,target_events:20,candidate_items:100},dimensions:robustnessAxes.map(spec=>({id:spec.id,label:spec.label,fit_partition:spec.fit,unit:spec.unit,user_overlap:spec.overlap,target_pairs_partition:true,diagnostic:true,groups:spec.groupIds.map((id,index)=>group(id,...sizes[spec.id][index]))}))}
}

test('complete grouped evidence accepts fixed source and overlapping duration cohorts',()=>{
  const value=study()
  assert.equal(value.dimensions[2].groups.reduce((sum,row)=>sum+row.n_users,0),7)
  assert.deepEqual(robustnessStudyIssues(value),[])
})

test('duration groups must remain target subsets with overlapping users',()=>{
  const overlap=study();overlap.dimensions[2].user_overlap=false
  assert.ok(robustnessStudyIssues(overlap).includes('目标视频时长的分母、拟合范围或探索性标记不一致'))
  const denominator=study();denominator.dimensions[2].unit='user_cohort'
  assert.ok(robustnessStudyIssues(denominator).includes('目标视频时长的分母、拟合范围或探索性标记不一致'))
})

test('activity and target-count users partition the unchanged evaluation cohort',()=>{
  const value=study();value.dimensions[0].groups[0].n_users=1
  assert.ok(robustnessStudyIssues(value).includes('训练活跃度的互斥用户分组总数不一致'))
  const targets=study();targets.dimensions[2].groups[0].n_targets=9
  assert.ok(robustnessStudyIssues(targets).includes('目标视频时长的目标对分组总数不一致'))
  const impossible=study();impossible.dimensions[1].groups[0].n_targets=1
  assert.ok(robustnessStudyIssues(impossible).includes('目标数量的样本量或小样本标记不一致'))
})

test('train-fitted axes and outcome-derived diagnostic target count are distinguished',()=>{
  const value=study();value.dimensions[0].fit_partition='test_targets'
  assert.ok(robustnessStudyIssues(value).includes('训练活跃度的分母、拟合范围或探索性标记不一致'))
  const diagnostic=study();diagnostic.dimensions[1].fit_partition='train';diagnostic.dimensions[1].diagnostic=false
  assert.ok(robustnessStudyIssues(diagnostic).includes('目标数量的分母、拟合范围或探索性标记不一致'))
})

test('empty bins preserve undefined accuracy and intervals instead of inventing zero',()=>{
  const value=study(),empty=value.dimensions[0].groups[2]
  assert.deepEqual(robustnessStudyIssues(value),[])
  assert.equal(intervalRows(value.dimensions[0],42,'recall')[2].baseline,null)
  empty.runs[0].baseline.recall=0
  assert.ok(robustnessStudyIssues(value).includes('训练活跃度的准确性指标或配对区间缺失'))
})

test('small cohorts are marked consistently at the predefined threshold',()=>{
  assert.deepEqual(groupSupport({n_users:0}),{label:'空组',tone:'quiet'})
  assert.deepEqual(groupSupport({n_users:29}),{label:'样本较少',tone:'amber'})
  assert.deepEqual(groupSupport({n_users:30}),{label:'固定用户组',tone:'quiet'})
  assert.deepEqual(groupSupport({n_users:30},'target_subset'),{label:'目标子集',tone:'quiet'})
  assert.deepEqual(groupSupport({n_users:29},'target_subset'),{label:'样本较少',tone:'amber'})
  assert.deepEqual(groupSupport({n_users:0},'target_subset'),{label:'空组',tone:'quiet'})
  const value=study();value.dimensions[0].groups[0].low_support=false
  assert.ok(robustnessStudyIssues(value).includes('训练活跃度的样本量或小样本标记不一致'))
})

test('comparison protocols and seed identity cannot be mixed with bootstrap identity',()=>{
  const value=study();value.dimensions[1].groups[0].runs[0].paired.training_seed=1729
  assert.ok(robustnessStudyIssues(value).includes('目标数量的配对队列、方向或种子凭证不一致'))
  const protocol=study();protocol.dimensions[0].groups[0].runs[1].protocol_fingerprint='different'
  assert.ok(robustnessStudyIssues(protocol).includes('训练活跃度的配对队列、方向或种子凭证不一致'))
})

test('sparse-hit degeneracy remains numeric evidence without an absence-of-effect claim',()=>{
  const value=study(),row=value.dimensions[0].groups[0]
  row.runs.forEach(run=>{run.hit_counts={baseline:0,reranked:0};run.baseline={recall:0,ndcg:0};run.reranked={recall:0,ndcg:0};for(const metric of ['recall','ndcg'])run.paired.metrics[metric]={difference:0,ci_lower:0,ci_upper:0,interval_excludes_zero:false}})
  for(const role of ['baseline','reranked','difference'])for(const metric of ['recall','ndcg'])row.aggregate[role][metric]={mean:0,std:0}
  assert.deepEqual(robustnessStudyIssues(value),[])
  const projected=intervalRows(value.dimensions[0],42,'recall')[0]
  assert.equal(projected.empty,false)
  assert.equal(projected.noHits,true)
  assert.equal(projected.degenerate,true)
  assert.equal(projected.interval.difference,0)
})

test('missing hit support or reversed/missing intervals block complete-evidence presentation',()=>{
  const support=study();delete support.dimensions[2].groups[0].runs[0].hit_counts
  assert.ok(robustnessStudyIssues(support).includes('目标视频时长的命中支持量缺失'))
  const reversed=study();reversed.dimensions[0].groups[0].runs[0].paired.metrics.recall.ci_lower=.2
  assert.ok(robustnessStudyIssues(reversed).includes('训练活跃度的准确性指标或配对区间缺失'))
  const missing=study();missing.dimensions[0].groups[0].runs[0].paired.metrics.ndcg.ci_upper=null
  assert.ok(robustnessStudyIssues(missing).includes('训练活跃度的准确性指标或配对区间缺失'))
})

test('three-model summary is checked against runs instead of pooling users across seeds',()=>{
  const value=study();value.dimensions[1].groups[0].aggregate.reranked.recall.mean=.8
  assert.ok(robustnessStudyIssues(value).includes('目标数量的汇总与逐种子指标不一致'))
  const cohort=study();cohort.dimensions[0].groups[0].runs[0].paired.paired_users=6
  assert.ok(robustnessStudyIssues(cohort).includes('训练活跃度的配对队列、方向或种子凭证不一致'))
})

test('forest rows read one saved seed and metric without using selected test parameters',()=>{
  const value=study(),dimension=value.dimensions[1],run=dimension.groups[0].runs[1]
  run.baseline.ndcg=.4;run.reranked.ndcg=.3;run.paired.metrics.ndcg={difference:-.1,ci_lower:-.2,ci_upper:.01,interval_excludes_zero:false}
  const rows=intervalRows(dimension,7,'ndcg')
  assert.equal(rows[0].baseline,.4)
  assert.equal(rows[0].interval.difference,-.1)
  assert.equal(groupRun(dimension.groups[0],'7').seed,7)
  assert.equal(groupRun(dimension.groups[0],999),null)
})

test('forest axes center zero and include all observed bounds without converting empty bins',()=>{
  const rows=[{empty:false,interval:{difference:-.02,ci_lower:-.04,ci_upper:.01}},{empty:true,interval:{difference:null,ci_lower:null,ci_upper:null}}]
  const domain=intervalDomain(rows)
  assert.equal(domain.min,-domain.max)
  assert.ok(domain.min<-.04)
  assert.ok(Math.abs(intervalPosition(0,domain)-50)<1e-12)
  assert.ok(intervalPosition(-.04,domain)>5)
  assert.equal(intervalPosition(null,domain),null)
  assert.ok(Number.isFinite(intervalDomain([]).max))
})

test('truncated bins and wrong source or selection recipe cannot be exported as complete',()=>{
  const truncated=study();truncated.dimensions[2].groups.pop()
  assert.ok(robustnessStudyIssues(truncated).includes('目标视频时长的固定分组不完整或重复'))
  const source=study();delete source.source_study.manifest_sha256
  assert.ok(robustnessStudyIssues(source).includes('原重排研究的来源凭证缺失'))
  const tuned=study();tuned.recipe.test_used_for_selection=true
  assert.ok(robustnessStudyIssues(tuned).includes('探索性分组或重采样配方不一致'))
})
