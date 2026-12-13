// Verified evidence defines the comparison boundary. Older rows stay discoverable.
export function groupExperiments(rows, index) {
  const checked = new Map(index?.experiments?.map(e => [e.id, e.fingerprint]))
  const groups = new Map()
  const history = []
  for (const row of rows) {
    const fingerprint = checked.get(row.id)
    const config = row.config
    if (!fingerprint || fingerprint !== config?.protocol_fingerprint ||
        index.version !== config.dataset_version || index.snapshot !== config.snapshot_sha256) {
      history.push(row)
      continue
    }
    if (!groups.has(fingerprint)) groups.set(fingerprint, [])
    groups.get(fingerprint).push(row)
  }
  const result = Array.from(groups, ([id, records]) => ({
    id, label:groups.size > 1 ? '协议 ' + id.slice(0,8) : '同协议实验', rows:records,
  }))
  if (history.length) result.push({id:'history', label:'历史与待核验', rows:history})
  return result
}
