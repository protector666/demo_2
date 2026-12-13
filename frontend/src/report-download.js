// Count delivered bytes only when the HTTP length describes the decoded stream.
export async function reportBlob(response, onProgress) {
  const length = Number(response.headers.get('content-length'))
  if (!response.body || !Number.isSafeInteger(length) || length < 1 ||
      response.headers.has('content-encoding') || typeof TransformStream === 'undefined') {
    return response.blob()
  }
  let received = 0
  let percent = -1
  const stream = response.body.pipeThrough(new TransformStream({
    transform(chunk, controller) {
      received += chunk.byteLength
      const next = Math.min(100, Math.floor(100 * received / length))
      if (next !== percent) {
        percent = next
        onProgress(percent)
      }
      controller.enqueue(chunk)
    },
    flush() {
      if (received !== length) throw new Error('报表传输不完整，请重新导出')
    },
  }))
  return new Response(stream, { headers: response.headers }).blob()
}
