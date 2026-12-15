export const required = ['user_id', 'video_id', 'watch_time', 'duration']

export function validateMapping(fields, source) {
  const values = Object.values(fields).filter(Boolean)
  if (new Set(values).size !== values.length) return '同一列只能用于一个字段。'
  if (required.some(k => !fields[k])) return '请补齐用户、视频、观看秒数和视频秒数。'
  if (source === 'vk_lsvd' && (!fields.period || fields.event_time)) return 'VK 需要周次 0–26，请取消时间戳映射。'
  if (!fields.period && !fields.event_time) return '请选择日期或时间戳。'
  return ''
}
