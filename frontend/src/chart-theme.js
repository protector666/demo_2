// Resolve presentation only. Data, labels and formatter callbacks retain their meaning.
export function chartPalette(style) {
  const token = name => style.getPropertyValue(name).trim()
  return {
    primary: token('--chart-1'), secondary: token('--chart-2'),
    third: token('--chart-3'), fourth: token('--chart-4'),
    text: token('--text'), muted: token('--muted'), border: token('--border'),
    volume: token('--chart-volume'), surface: token('--surface'), subtle: token('--subtle'),
    area: token('--chart-area'), secondaryArea: token('--chart-secondary-area'),
  }
}

export function themeChartOption(option, palette) {
  const colors = new Map([
    ['var(--chart-volume)',palette.volume],
    ...['#6860ef','#8983f4','#8179ef','#7569ed','#7564e9','#9c98df'].map(c => [c,palette.primary]),
    ...['#21a995','#29b6a0'].map(c => [c,palette.secondary]),
    ...['#e4a545','#d29a45','#c89539'].map(c => [c,palette.third]),
    ['#69a8ec',palette.fourth],
    ...['#6e7b91','#b5c1d8','#7d879b','#aeb9d0','#aab4c6'].map(c => [c,palette.muted]),
    ...['#29334c','#eef1f6','#edf0f6','#e6eaf2','#e9edf5'].map(c => [c,palette.border]),
    ...['#f4f5fa','#252f48','#f6f8fc'].map(c => [c,palette.subtle]),
    ['#fff',palette.surface], ['#1c253d',palette.surface],
    ...['rgba(104,96,239,.06)','rgba(104,96,239,.08)','rgba(104,96,239,.18)'].map(c => [c,palette.area]),
    ['rgba(33,169,149,.08)',palette.secondaryArea],
  ])
  const colorKeys = new Set(['color','backgroundColor','borderColor','shadowColor'])
  function visit(value, key) {
    if (key === 'data' || key === 'dataset' || key === 'source') return value
    if (key === 'fontSize' && typeof value === 'number') return Math.max(12,value)
    if (colorKeys.has(key) && typeof value === 'string') return colors.get(value.toLowerCase()) || value
    if (Array.isArray(value)) return value.map(entry => visit(entry,key))
    if (value && Object.getPrototypeOf(value) === Object.prototype) {
      return Object.fromEntries(Object.entries(value).map(([name,entry]) => [name,visit(entry,name)]))
    }
    return value
  }
  const result = visit(option,'')
  // Merge partial options without losing the tooltip trigger or formatter.
  const tooltip = result.tooltip || {}
  result.tooltip = {
    trigger:'axis', backgroundColor:palette.surface, borderColor:palette.border,
    ...tooltip, renderMode:'richText', textStyle:{color:palette.text,...tooltip.textStyle},
  }
  for (const legend of [result.legend].flat()) {
    if (legend) legend.textStyle = {color:palette.text,...legend.textStyle}
  }
  // ECharts defaults axis labels to gray even with an explicit textStyle.
  for (const key of ['xAxis','yAxis']) {
    for (const axis of [result[key]].flat()) {
      if (!axis || typeof axis !== 'object') continue
      for (const part of ['axisLine','axisTick','splitLine']) {
        const style = axis[part] ||= {}
        style.lineStyle = {color:palette.border,...style.lineStyle}
      }
      axis.axisLabel = {color:palette.muted,hideOverlap:true,...axis.axisLabel}
      axis.nameTextStyle = {color:palette.muted,...axis.nameTextStyle}
    }
  }
  return result
}
