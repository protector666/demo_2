import { onScopeDispose, ref, toRef, watch } from 'vue'
import { state, useQuery } from '../store'

export function useSearch(path, extra = () => ({})) {
  const page = toRef(state, 'pageNumber')
  const query = toRef(state, 'query')
  const q = ref(query.value)
  let timer
  watch(q, value => {
    clearTimeout(timer)
    if (value !== query.value) timer = setTimeout(() => { query.value = value }, 300)
  }, {flush:'sync'})
  watch(query, value => { clearTimeout(timer); q.value = value }, {flush:'sync'})
  onScopeDispose(() => clearTimeout(timer))
  const result = useQuery(path, () => ({page:page.value, page_size:20, q:query.value,...extra()}))
  return {page, q, query, ...result}
}
