import { KUAIRAND_DATASET } from './quality.js'

const pages = ['overview', 'data', 'behaviors', 'users', 'experiments', 'bias', 'reports']
const defaultDataset = 'shortvideo'
const datasets = [defaultDataset, 'vk_lsvd', KUAIRAND_DATASET]

export function readWorkspaceRoute(hash) {
  const separator = hash.indexOf('?')
  const page = hash.slice(1, separator < 0 ? undefined : separator)
  const search = new URLSearchParams(separator < 0 ? '' : hash.slice(separator + 1))
  const dataset = search.get('dataset')
  return {
    page: pages.includes(page) ? page : 'overview',
    dataset: datasets.includes(dataset) ? dataset : defaultDataset,
  }
}

export function workspaceHref(page, dataset) {
  return `#${page}${dataset === defaultDataset ? '' : `?dataset=${dataset}`}`
}
