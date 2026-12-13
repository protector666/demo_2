import { onScopeDispose, ref, watch } from 'vue'
import { state, useQuery } from '../store'

export function useSearch(path, extra = () => ({})) {
  const page = ref(1), q = ref(''), query = ref('')
  let timer
  watch(q, value => {
    clearTimeout(timer)
    timer = setTimeout(() => {
      query.value = value
      page.value = 1
    }, 300)
  }, {flush:'sync'})
  onScopeDispose(() => clearTimeout(timer))
  watch(() => state.dataset, () => {
    q.value = query.value = ''
    clearTimeout(timer)
  }, {flush:'sync'})
  watch(() => [state.dataset, state.start, state.end, state.week, state.category, state.exposurePolicy, state.revision, JSON.stringify(extra())],
    () => { page.value = 1 })
  const result = useQuery(path, () => ({page:page.value, page_size:20, q:query.value,...extra()}))
  return {page, q, query, ...result}
}
