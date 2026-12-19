// A status read must never restart a mutation or outlive its progress panel.
export function followTask(read, accept, interval = 650) {
  const controller = new AbortController()
  let timer
  async function tick() {
    let job
    try {
      job = await read(controller.signal)
    } catch {
      // The original transfer owns its errors. A missed sample is recoverable.
    }
    if (controller.signal.aborted) return
    if (job && job.stage !== 'pending') accept(job)
    if (job?.stage !== 'finished') timer = setTimeout(tick, interval)
  }
  timer = setTimeout(tick, interval)
  return () => {
    clearTimeout(timer)
    controller.abort()
  }
}
