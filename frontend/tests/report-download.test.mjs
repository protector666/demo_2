import test from 'node:test'
import assert from 'node:assert/strict'
import { reportBlob } from '../src/report-download.js'

test('reports received bytes and preserves the original file', async () => {
  const body = new ReadableStream({
    start(controller) {
      controller.enqueue(new Uint8Array([97]))
      controller.enqueue(new Uint8Array([98, 99, 100]))
      controller.close()
    },
  })
  const progress = []
  const response = new Response(body, {headers: {'content-length': '4', 'content-type': 'text/csv'}})
  const blob = await reportBlob(response, n => progress.push(n))
  assert.deepEqual(progress, [25, 100])
  assert.equal(await blob.text(), 'abcd')
  assert.equal(blob.type, 'text/csv')
})

test('unavailable or compressed lengths do not produce made-up percentages', async () => {
  for (const headers of [{}, {'content-encoding': 'gzip', 'content-length': '4'}]) {
    const blob = await reportBlob(new Response('abc', {headers}), assert.fail)
    assert.equal(await blob.text(), 'abc')
  }
})

test('truncated reports never trigger a successful download', async () => {
  const response = new Response('a', {headers: {'content-length': '5'}})
  await assert.rejects(reportBlob(response, () => {}), /传输不完整/)
})
