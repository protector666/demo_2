import test from 'node:test'
import assert from 'node:assert/strict'
import { request } from '../src/api.js'

test('a transient read retries once, a mutation never repeats',async t=>{
  const fetch=t.mock.method(globalThis,'fetch',async()=>new Response('{}',{status:503}))
  fetch.mock.mockImplementationOnce(async()=>new Response('{}',{status:503}))
  fetch.mock.mockImplementationOnce(async()=>new Response('{"ok":true}'),1)
  assert.deepEqual(await request('/datasets'),{ok:true})
  assert.equal(fetch.mock.callCount(),2)
  await assert.rejects(request('/import/drafts',{method:'POST'}),/503/)
  await assert.rejects(request('/reports/export?kind=overview'),/503/)
  assert.equal(fetch.mock.callCount(),4)
})
test('timeout, trace IDs and cancellation are distinct',async t=>{
  const fetch=t.mock.method(globalThis,'fetch',async(_,options)=>new Promise((resolve,reject)=>{
    options.signal.addEventListener('abort',()=>reject(options.signal.reason))
  }))
  await assert.rejects(request('/jobs',{method:'POST',timeoutMs:5}),/超时/)
  const controller=new AbortController()
  const task=request('/users',{signal:controller.signal})
  controller.abort()
  await assert.rejects(task,{name:'AbortError'})
  assert.equal(fetch.mock.callCount(),2)
  fetch.mock.mockImplementation(async()=>new Response('{"detail":"暂不可用"}',{status:500,headers:{'X-Request-ID':'abc'}}))
  await assert.rejects(request('/users'),/暂不可用.*abc/)
  assert.equal(fetch.mock.callCount(),3)
})
