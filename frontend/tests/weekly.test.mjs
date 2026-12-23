import test from 'node:test'
import assert from 'node:assert/strict'
import { timeline, explain, bandName } from '../src/weekly.js'

const windows=[{base:.02,trial:.01},{base:.01,trial:.009},{base:.001,trial:.002}]
const report={
  windows:[{},{},{}], plan:{windows:[[13,16],[17,20],[21,24]]},
  panel:{users:30,change:{delta:.011,interval:[.001,.02]},windows},
  bands:[{minimum:2,maximum:9,users:0,windows:windows.map(()=>({base:null,trial:null})),
    change:{delta:null,interval:null}}], eligible:windows
}

test('relative improvement is separate from absolute declines, all periods share the same scale',()=>{
  const s=timeline(report,'panel')
  assert.equal(s.rows[0].baseWidth,100)
  assert.equal(s.rows[2].trialWidth,10)
  assert.equal(s.rows[2].label,'21–24')
  assert.match(explain(s),/热门下降更多/)
})

test('changing populations cannot display the fixed panel effect',()=>{
  const s=timeline(report,'eligible')
  assert.equal(s.change,undefined)
  assert.match(explain(s),/不计算/)
})

test('empty bands stay empty and do not borrow a panel interval',()=>{
  const s=timeline(report,'0')
  assert.equal(s.users,0)
  assert.match(explain(s),/无法估计/)
  assert.equal(s.rows[1].trialWidth,0)
  assert.equal(s.rows[1].trial,null)
  assert.equal(bandName(report.bands[0]),'2–9 个')
  assert.equal(bandName({minimum:30,maximum:null}),'30 个及以上')
})
