<script setup>
import { computed, ref } from 'vue'
import { status, value } from './format'
const props = defineProps({data:{type:Object,required:true}})
defineEmits(['drill'])
const hover = ref(null)
const current = computed(() => hover.value || props.data.trend.at(-1))
const stats = computed(() => {
  const {trend, source, length, start} = props.data
  const index = period => source.weekly ? +period.slice(5) : Date.parse(period)/86400000
  const values = trend.map(p=>p.value).filter(n=>n!=null)
  if (!values.length) return null
  const min = Math.min(...values), max = Math.max(...values)
  let last = null
  const points = trend.filter(p=>p.value!=null).map(p=>{
    const tick = index(p.period)
    const x = length===1 ? 50 : 100*(tick-index(start))/(length-1)
    const y = min===max ? 50 : 100*(max-p.value)/(max-min)
    const cmd = tick === last+1 && last !== null ? 'L' : 'M'
    last = tick
    return {p,x,y,cmd}
  })
  return {min,max, points, line:points.map(d=>d.cmd+d.x+' '+d.y).join(' ')}
})
</script>
<template>
  <div class="plot">
    <div class="plot-caption">
      <span>{{ current.period }} · {{ status(current) }}</span>
      <strong>{{ value(current.value,data.metric) }}</strong>
    </div>
    <div v-if="stats" class="plot-area">
      <span class="high">{{ value(stats.max,data.metric) }}</span>
      <span v-if="stats.min!==stats.max" class="low">{{ value(stats.min,data.metric) }}</span>
      <svg aria-hidden="true" viewBox="0 0 100 100" preserveAspectRatio="none">
        <path :d="stats.line" vector-effect="non-scaling-stroke" fill="none" stroke="var(--chart-1)" stroke-width="2.3"/>
      </svg>
      <button v-for="{p,x,y} in stats.points" :key="p.period" :class="{flag:p.flag}"
        :style="{left:x+'%',top:y+'%'}" :aria-label="p.period+' '+value(p.value,data.metric)+' '+status(p)+'，查看明细'"
        @focus="hover=p" @blur="hover=null" @mouseenter="hover=p" @mouseleave="hover=null" @click="$emit('drill',p)"></button>
    </div>
    <p v-else>当前没有可计算的观测期。</p>
    <div class="axis"><span>{{ data.start }}</span><span v-if="data.end!==data.start">{{ data.end }}</span></div>
  </div>
</template>
<style scoped>
.plot{font-variant-numeric:tabular-nums;min-width:0;color:var(--muted);font-size:12px;align-self:center}
.plot-caption,.axis{display:flex;align-items:baseline;justify-content:space-between;gap:10px}
.plot-caption{font-size:13px}
.plot-caption strong{color:var(--text);font-size:18px}
.axis{margin:15px 0 0 72px}
.plot-area{position:relative;height:96px;margin:24px 11px 0 72px;border-block:1px dashed var(--border)}
.plot-area:before{content:'';position:absolute;inset:50% 0 auto;border-top:1px dashed var(--border)}
.plot-area svg{position:absolute;inset:0;width:100%;height:100%;overflow:visible}
.plot-area span{position:absolute;right:calc(100% + 10px);white-space:nowrap}
.high{top:-9px}.low{bottom:-9px}
.plot-area button{position:absolute;transform:translate(-50%,-50%);width:16px;height:22px;padding:0;display:grid;place-items:center;background:transparent;border:none}
.plot-area button:after{content:'';width:6px;height:6px;border:1.5px solid var(--chart-1);background:var(--surface);border-radius:50%}
.plot-area .flag:after{width:9px;height:9px;border-color:var(--chart-3);background:var(--chart-3)}
.plot-area button:is(:hover,:focus-visible):after{transform:scale(1.45);background:var(--chart-1)}
</style>
