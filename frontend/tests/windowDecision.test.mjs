import test from 'node:test'
import assert from 'node:assert/strict'
import { defaults, decisionFor, windowPlot } from '../src/windowDecision.js'

function fixture(){
  const dates=['d1','d2','d3'], seeds=[7,42,2026]
  const plan={dates,seeds,minimum_users_per_window:300,minimum_delta:.001,
    budget:{fit_ms:6000,rank_ms:1000,amortized_ms:1.2}}
  const costs=()=>({fit:{median_ms:6000},rank:{median_ms:1000},amortized_ms:1.2})
  const windows=dates.map(date=>({date,users:300,
    metrics:{ndcg:{delta:.002,interval:[-.001,.005],seeds:seeds.map(seed=>({seed,delta:.002}))}},
    timing:{summary:{multi:costs(),popularity:costs()}}}))
  return {plan,windows,pooled:{ndcg:{delta:.002,interval:[.001,.004]}}}
}

test('fixed result is independent of what-if edits with inclusive caps and exact lower bound',()=>{
  const report=fixture(), base=defaults(report.plan)
  assert.equal(base.gain,.1)
  const judge=values=>decisionFor(report,{...base,...values})
  assert.equal(judge({}).review,true)
  assert.equal(judge({gain:.10000001}).review,false)
  assert.equal(judge({rank_ms:999.99999}).within,6)
  assert.equal(judge({fit_ms:5999}).review,false)
  assert.equal(judge({amortized_ms:1.199}).review,false)
  assert.deepEqual(report,fixture())
  assert.equal(judge({}).review,true)
})

test('zero seed difference, insufficient users and missing intervals cannot pass',()=>{
  const report=fixture(), decide=()=>decisionFor(report,defaults(report.plan))
  report.windows[1].metrics.ndcg.seeds[0].delta=0
  assert.equal(decide().positive,8)
  assert.equal(decide().review,false)
  report.windows[2].users=299
  assert.equal(decide().adequate,false)
  report.windows[2].users=300
  report.pooled.ndcg.interval=null
  assert.equal(decide().adequate,false)
  assert.equal(decide().review,false)
})

test('invalid or empty limits do not produce a decision',()=>{
  const r=fixture()
  for(const change of [{gain:''},{gain:-.2},{gain:101},{fit_ms:NaN},{rank_ms:0},{amortized_ms:Infinity}])
    assert.equal(decisionFor(r,{...defaults(r.plan),...change}),null)
})

test('a shared scale includes all intervals, zero, threshold and pooled estimate',()=>{
  const r=fixture()
  r.windows[0].metrics.ndcg.interval=null
  const plot=windowPlot(r,.9)
  assert.equal(plot.rows.length,4)
  assert.equal(plot.rows[0].width,null)
  assert(plot.zero<plot.rows[1].x && plot.rows[1].x<plot.gate)
  assert(plot.gate<=100 && plot.rows[2].left>=0)
  assert.equal(plot.rows.at(-1).x,plot.rows[1].x)
})
