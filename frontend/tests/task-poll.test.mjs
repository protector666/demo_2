import test from 'node:test'
import assert from 'node:assert/strict'
import { setTimeout as sleep } from 'node:timers/promises'
import { followTask } from '../src/task-poll.js'

function deferred() {
  let resolve
  const promise = new Promise(done => { resolve = done })
  return {promise, resolve}
}

test('progress ignores pending and recovers from a failed sample without overlapping reads', async () => {
  let active = 0, max = 0, count = 0
  const seen = []
  const done = deferred()
  const stop = followTask(async () => {
    max = Math.max(max, ++active)
    await sleep(1)
    active--
    count++
    if (count === 1) throw new Error('missed')
    return {stage: ['pending','writing','finished'][count - 2]}
  }, job => {
    seen.push(job.stage)
    if (job.stage === 'finished') done.resolve()
  }, 1)
  try {
    await done.promise
    await sleep(10)
    assert.deepEqual(seen, ['writing','finished'])
    assert.equal(count,4)
    assert.equal(max,1)
  } finally { stop() }
})

test('a late status cannot overwrite a new transfer after stop', async () => {
  const started = deferred()
  const pending = deferred()
  const seen = []
  const stop = followTask(signal => {
    started.resolve(signal)
    return pending.promise
  }, value => seen.push(value), 1)
  const signal = await started.promise
  stop()
  assert.equal(signal.aborted,true)
  pending.resolve({stage:'writing'})
  await sleep(5)
  assert.deepEqual(seen,[])
})
