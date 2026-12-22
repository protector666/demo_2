import { ref, watch } from 'vue'
import { request } from '../api.js'

// This POST is a read-only query. Discard late responses on every selection change.
export function useDiagnosis(body, path = '/experiments/diagnostics') {
  const data = ref(null), loading = ref(false), error = ref(''), retry = ref(0)
  watch([body, retry], async ([query], previous, cleanup) => {
    const controller = new AbortController()
    cleanup(() => controller.abort())
    data.value = null
    error.value = ''
    loading.value = !!query
    if (!query) return
    try {
      const response = await request(path, {
        method:'POST', headers:{'Content-Type':'application/json'}, signal:controller.signal,
        body:JSON.stringify(query), timeoutMs:45000,
      })
      if (!controller.signal.aborted) data.value = response
    } catch (e) {
      if (!controller.signal.aborted) error.value = e.message
    } finally {
      if (!controller.signal.aborted) loading.value = false
    }
  }, { immediate:true })
  return {data, loading, error, reload:() => retry.value++}
}
