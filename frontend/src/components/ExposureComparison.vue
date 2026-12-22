<script setup>
import { computed, ref, watch } from 'vue'
import { CalendarRange } from 'lucide-vue-next'
import { number, percent } from '../api'
import { EXPOSURE_LABELS, exposureLabel, periodAxisLabel } from '../quality'
import Chart from './Chart.vue'

const props = defineProps({
  rows: { type:Array, required:true },
  daily: { type:Array, required:true },
  aligned: { type:Object, default:null },
  sharedWindow: { type:Object, default:null },
  threshold: { type:Number, required:true },
})
const metric = defineModel('metric', { type:String, required:true })
const emit = defineEmits(['align'])
const metrics = {
  avg_watch_time: { label:'平均观看', unit:'s' },
  completion_rate: { label:'近似完播率', unit:'%', rate:true },
  views: { label:'记录数', unit:'' },
}
const policies = Object.keys(EXPOSURE_LABELS)
const appearance = {
  standard:{color:'#6860ef',symbol:'circle',line:'solid'},
  random:{color:'#e4a545',symbol:'diamond',line:'dashed'},
}
const alignedOnly = ref(false)
watch(()=>props.aligned,()=>{alignedOnly.value=false})
const common = computed(()=>new Set(props.aligned?.periods))
const comparison = computed(()=>alignedOnly.value ? props.aligned.rows : props.rows)
const visibleDays = computed(()=>alignedOnly.value
  ? props.daily.filter(row=>row.period>=props.sharedWindow.start && row.period<=props.sharedWindow.end)
      .map(row=>common.value.has(row.period) ? row : {...row,views:0,excluded:true})
  : props.daily)
const byPolicy = computed(() => Object.fromEntries(
  policies.map(policy => [policy, visibleDays.value.filter(row => row.exposure_policy===policy)])
))
const canAlign = computed(() => props.sharedWindow && props.aligned?.excluded.length &&
  !props.aligned.excluded.some(day=>day>props.sharedWindow.start && day<props.sharedWindow.end) && props.rows.some(
  row => row.start!==props.sharedWindow.start || row.end!==props.sharedWindow.end
))

function dateRange({ start, end }) {
  if (!start) return '—'
  return start===end ? start : `${start} 至 ${end}`
}

function tooltip(params) {
  const index = params[0]?.dataIndex
  if (index==null) return ''
  const field = metrics[metric.value]
  const rows = policies.map(policy => {
    const row = byPolicy.value[policy][index]
    if (row.excluded) return EXPOSURE_LABELS[policy] + '  已排除'
    const value = row.views ? row[metric.value] : null
    const amount = field.rate ? percent(value) : number(value)
    const suffix = metric.value==='avg_watch_time' && value!=null ? ' s' : ''
    const count = field.rate ? `${number(row.completion_denominator)} 条时长已知` : `${number(row.views)} 条记录`
    return `${EXPOSURE_LABELS[policy]}  ${amount}${suffix}  ·  ${count}`
  })
  return [`${byPolicy.value.standard[index].period} (UTC+8)`, ...rows].join('\n')
}

const chartOption = computed(() => {
  const field = metrics[metric.value]
  return {
    grid:{left:54,right:24,top:46,bottom:30},
    legend:{top:6,data:Object.values(EXPOSURE_LABELS),textStyle:{color:'#6e7b91'}},
    tooltip:{trigger:'axis',renderMode:'richText',formatter:tooltip,
      backgroundColor:'#fff',borderColor:'#e6eaf2',textStyle:{color:'#6e7b91'}},
    xAxis:{type:'category',boundaryGap:false,data:byPolicy.value.standard.map(row=>row.period),
      axisTick:{show:false},axisLine:{lineStyle:{color:'#e6eaf2'}},
      axisLabel:{color:'#6e7b91',hideOverlap:true,formatter:day=>periodAxisLabel(day,'day')}},
    yAxis:{type:'value',min:0,splitLine:{lineStyle:{color:'#e6eaf2',type:'dashed'}},
      axisLabel:{color:'#6e7b91',formatter:field.unit?`{value} ${field.unit}`:'{value}'}},
    series:policies.map(policy=>({
      name:EXPOSURE_LABELS[policy],type:'line',symbol:appearance[policy].symbol,symbolSize:6,connectNulls:false,
      lineStyle:{color:appearance[policy].color,type:appearance[policy].line,width:2},
      itemStyle:{color:appearance[policy].color},
      data:byPolicy.value[policy].map(row=>{
        const value = row.views ? row[metric.value] : null
        return field.rate && value!=null ? value*100 : value
      }),
    })),
  }
})
</script>

<template>
  <section class="panel exposure-comparison" aria-label="曝光方式对比">
    <div class="panel-heading table-heading">
      <div>
        <h2>曝光方式对比</h2>
        <p v-if="sharedWindow">两组均有记录的日期共 {{ number(sharedWindow.shared_days) }} 天，范围为 {{ dateRange(sharedWindow) }}。</p>
        <p v-else>当前筛选范围内没有两组均有记录的日期。</p>
      </div>
      <button v-if="aligned?.excluded.length" type="button" class="btn" :aria-pressed="alignedOnly" @click="alignedOnly=!alignedOnly">
        <CalendarRange :size="15"/>{{ alignedOnly?'恢复全部日期':'对齐到共同日期' }}
      </button>
    </div>
    <div v-if="alignedOnly" class="alignment-note" role="status">
      <span>仅本图表按 {{ common.size }} 个共同日统计。排除 {{ aligned.excluded.length }} 个单侧日期，其他页面筛选不变。</span>
      <button v-if="canAlign" type="button" class="btn" @click="emit('align',sharedWindow)">将此日期范围应用到全局</button>
      <details><summary>查看排除日期</summary>{{ aligned.excluded.join('、') }}</details>
    </div>
    <div class="table-scroll">
      <table>
        <thead>
          <tr><th scope="col">曝光方式</th><th scope="col">观察日期 (UTC+8)</th><th scope="col" class="numeric">记录数</th><th scope="col" class="numeric">平均观看</th><th scope="col" class="numeric">近似完播率</th><th scope="col" class="numeric">点赞率</th></tr>
        </thead>
        <tbody>
          <tr v-for="row in comparison" :key="row.exposure_policy">
            <th scope="row">{{ exposureLabel(row) }}</th>
            <td class="date-text">{{ dateRange(row) }}</td>
            <td class="numeric">{{ number(row.views) }}</td>
            <td class="numeric">{{ row.avg_watch_time==null ? '—' : `${number(row.avg_watch_time)} s` }}</td>
            <td class="numeric">{{ percent(row.completion_rate) }}<small class="cell-subtitle">{{ number(row.completion_denominator) }} 条时长已知</small></td>
            <td class="numeric">{{ percent(row.like_rate) }}<small class="cell-subtitle">{{ number(row.like_denominator) }} 条标签已知</small></td>
          </tr>
        </tbody>
      </table>
    </div>
    <template v-if="daily.length">
      <div class="panel-heading exposure-trend-heading">
        <div><h3>逐日曝光趋势</h3><p>按同一日历轴观察两组变化，可悬停查看每日分母。</p></div>
        <div class="segmented" role="group" aria-label="曝光趋势指标">
          <button v-for="(field,key) in metrics" :key="key" type="button" :class="{active:metric===key}"
                  :aria-pressed="metric===key" @click="metric=key">{{ field.label }}</button>
        </div>
      </div>
      <Chart :option="chartOption" :height="250" :label="`常规推荐与随机曝光的逐日${metrics[metric].label}趋势`"/>
      <div class="panel-footnote">
        <span v-if="metric==='completion_rate'">完播阈值 {{ percent(threshold) }}。</span>
        <span>缺少观测或时长分母时，对应指标在图中留空。对齐日期后，两组仍按各自的观测记录计算。</span>
      </div>
    </template>
  </section>
</template>

<style scoped>
.alignment-note {display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin:0 var(--panel-pad) 14px;padding:12px 16px;border-left:3px solid var(--accent);background:color-mix(in srgb,var(--accent) 7%,transparent);font-size:13px;line-height:1.7}
.alignment-note summary {cursor:pointer;color:var(--accent)}
.exposure-comparison {margin-bottom:20px}
.exposure-comparison tbody th {color:var(--text);font-weight:600}
.exposure-trend-heading {align-items:center}
.exposure-trend-heading h3 {font-size:15px}
.exposure-trend-heading .segmented {flex-shrink:0}
@media (max-width:600px) {
  .exposure-trend-heading {flex-wrap:wrap}
  .exposure-comparison .table-heading {flex-wrap:wrap}
}
</style>
