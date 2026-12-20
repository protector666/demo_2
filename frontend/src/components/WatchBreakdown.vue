<script setup>
import { computed } from 'vue'
import { ChevronRight } from 'lucide-vue-next'
import { number, percent } from '../api'

const props = defineProps({kpis:Array, events:Array, total:Number})
defineEmits(['inspect'])
const rates = computed(()=>['effective_rate','completion_rate']
  .map(key=>props.kpis.find(metric=>metric.key===key)).filter(Boolean))
const eventColors = ['var(--muted)','var(--chart-1)','var(--chart-2)','var(--chart-4)']
</script>

<template>
  <div class="rates">
    <svg viewBox="0 0 110 110" aria-hidden="true">
      <g v-for="(rate,i) in rates" :key="rate.key" transform="rotate(-90 55 55)" fill="none" stroke-width="9">
        <circle cx="55" cy="55" :r="48-i*14" stroke="var(--border)"/>
        <circle v-if="rate.value>0" cx="55" cy="55" :r="48-i*14" pathLength="100"
          :stroke="eventColors[i+1]" :stroke-dasharray="[rate.value*100,100].join(' ')"/>
      </g>
    </svg>
    <div>
      <button v-for="(rate,i) in rates" :key="rate.key" type="button" @click="$emit('inspect',rate)">
        <i :style="{background:eventColors[i+1]}"/>{{rate.label}}
        <strong>{{percent(rate.value)}}</strong><ChevronRight :size="14"/>
        <small>{{number(rate.denominator)}} 条可计算</small>
      </button>
    </div>
  </div>
  <div class="observations">
    <div v-for="(item,i) in events" :key="item.name">
      <span>{{item.name}}</span><strong>{{number(item.value)}}</strong>
      <small>{{percent(item.value==null?null:item.value/total)}}</small>
      <div aria-hidden="true"><i :style="{width:item.value/total*100+'%',background:eventColors[i]}"/></div>
    </div>
  </div>
</template>

<style scoped>
.rates {display:grid;grid-template-columns:minmax(82px,32%) 1fr;align-items:center;gap:5%;margin:16px var(--panel-pad) 3px}
.rates svg {width:100%;max-width:126px;justify-self:center}
.rates button,.observations>div {display:grid;grid-template-columns:1fr auto 54px;align-items:center;gap:5px 8px;font-size:13px}
.rates button {width:100%;background:none;color:var(--text);text-align:left;border:none;grid-template-columns:8px 1fr auto 14px;padding:7px 0;gap:1px 6px}
.rates button:hover {color:var(--accent)}
.rates button i {width:8px;height:8px;border-radius:50%}
.rates strong {font-size:18px}
.rates small {grid-column:2/-1}
small {font-size:12px;color:var(--muted)}
.observations {padding:14px var(--panel-pad) 18px;display:grid;gap:12px}
.observations small {text-align:right}
.observations>div>div,.observations i {height:4px;border-radius:4px;background:var(--subtle);grid-column:1/-1;display:block}
@media(max-width:1150px) and (min-width:660px) {
  .rates {margin-right:0}
}
</style>
