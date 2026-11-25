import assert from 'node:assert/strict'
import test from 'node:test'
import { readWorkspaceRoute, workspaceHref } from '../src/workspace-route.js'

test('workspace links keep the page and data source together', () => {
  for (const dataset of ['shortvideo', 'vk_lsvd', 'kuairand_pure']) {
    for (const page of ['overview', 'data', 'behaviors', 'users', 'experiments', 'bias', 'reports']) {
      assert.deepEqual(readWorkspaceRoute(workspaceHref(page, dataset)), { page, dataset })
    }
  }
})

test('existing bare links still open ShortVideo', () => {
  assert.equal(workspaceHref('reports', 'shortvideo'), '#reports')
  assert.deepEqual(readWorkspaceRoute('#reports'), { page: 'reports', dataset: 'shortvideo' })
  assert.deepEqual(readWorkspaceRoute(''), { page: 'overview', dataset: 'shortvideo' })
})

test('unsupported workspace routes fall back without forwarding an unknown source', () => {
  assert.deepEqual(readWorkspaceRoute('#reports?dataset=unknown'), { page: 'reports', dataset: 'shortvideo' })
  assert.deepEqual(readWorkspaceRoute('#missing?dataset=kuairand_pure'), { page: 'overview', dataset: 'kuairand_pure' })
})
