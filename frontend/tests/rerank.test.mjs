import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {intervals,changes} from '../src/rerank.js'

const report=JSON.parse(readFileSync(new URL('../../docs/rerank-results.json',import.meta.url)))

test('gains minus displacement conserve both sets of hits in every contrast',()=>{
  for(const [i,[a,b]] of report.plan.contrasts.entries()){
    for(let j=0;j<4;j++){
      const windows=j?[report.windows[j-1]]:report.windows
      const d=changes(report,i,j)
      assert.equal(d.net,windows.reduce((n,w)=>n+w.counts[b].hits-w.counts[a].hits,0))
      assert.equal(d.parts[0].net,windows.reduce((n,w)=>n+w.counts[b].new_hits-w.counts[a].new_hits,0))
    }
  }
  assert.equal(changes(report,0,0).moves,null)
  assert.equal(changes(report,5,0).moves,null)
  assert.equal(changes(report,2,0).moves.already,2)
  assert.equal(changes(report,1,0).net,-10)
})

test('all periods share one centred scale and a missing interval has no whisker',()=>{
  const r=structuredClone(report)
  r.windows[1].comparisons[0].ndcg.interval=null
  const rows=intervals(r,0)
  assert.equal(rows[2].width,null)
  assert(rows.every(v=>v.mid>50&&v.mid<100))
  assert(intervals(report,1)[0].mid<50)
})
