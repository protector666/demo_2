import test from 'node:test'
import assert from 'node:assert/strict'
import { intervalScale, intervalPosition, selectCell, composition, points, intervalVerdict } from '../src/exploration.js'

test('seed and feedback budget must match in the selected window',()=>{
  const cells=[{seed:7,budget:100},{seed:42,budget:100},{seed:42,budget:50}]
  assert.equal(selectCell({cells},50,42),cells[2])
  assert.equal(selectCell({cells},50,7),undefined)
})

test('slot mix uses the actual returned slots, with a distinct no-data state',()=>{
  const row={slots:5,bands:{fresh:{slots:1},head:{slots:4},tail:{slots:0}}}
  assert.deepEqual(composition(row,'slots').map(b=>b.share),[.8,0,.2])
  assert.deepEqual(composition({...row,slots:0},'slots').map(b=>b.share),[null,null,null])
})

test('percentage point deltas and intervals preserve sign, ties and missing values',()=>{
  assert.equal(points(.001),'+0.100')
  assert.equal(points(-.001),'−0.100')
  assert.equal(points(null),'—')
  assert.equal(intervalVerdict([-.005,0]),'区间包含零')
  assert.equal(intervalVerdict([0,.002]),'区间包含零')
  assert.equal(intervalVerdict([-.01,-.002]),'区间低于零')
  assert.equal(intervalVerdict(null),'样本不足')
})

test('paired interval glyphs have a shared symmetric axis and handle empty or tied rows',()=>{
  const scale = intervalScale({a:{ci95:[-.1,.3]},b:{ci95:null},c:{ci95:[-.4,0]}})
  assert.equal(scale,.4)
  assert.equal(intervalPosition(-.4,scale),'0%')
  assert.equal(intervalPosition(0,scale),'50%')
  assert.equal(intervalPosition(.4,scale),'100%')
  assert.equal(intervalPosition(0,intervalScale({a:{ci95:[0,0]}})),'50%')
})
