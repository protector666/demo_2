<script setup>
import { computed } from 'vue'
import { selectedDataset, state } from '../../store'
import { KUAIRAND_DATASET } from '../../quality'
import { metrics, dimensions, modes } from './format'
const groups = computed(() => Object.keys(dimensions).filter(key =>
  key === 'duration' || (key === 'category' ? selectedDataset.value?.capabilities?.category : state.dataset === KUAIRAND_DATASET)))
</script>

<template>
  <div class="change-fields">
    <label>指标<select v-model="state.changeMetric" aria-label="分析指标">
      <option v-for="(label,id) in metrics" :value="id" :key="id" :disabled="id==='like_rate' && !selectedDataset?.capabilities?.like">{{ label }}</option>
    </select></label>
    <label>区间<select v-model="state.changeMode" aria-label="对比区间">
      <option v-for="(label,id) in modes" :value="id" :key="id">{{ label }}</option>
    </select></label>
    <label>分组<select v-model="state.changeGroup" aria-label="贡献分组">
      <option v-for="id in groups" :value="id" :key="id">{{ dimensions[id] }}</option>
    </select></label>
    <slot/>
  </div>
</template>

<style>
.app :is(.change-fields,.report-tools) :is(select,input){
  font:inherit;font-size:13px;color:var(--text);border:1px solid var(--border);border-radius:var(--field-radius);
  background-color:var(--surface);height:36px;padding:0 11px;min-width:100px
}
.app :is(.change-fields,.report-tools) select{cursor:pointer;padding-right:8px}
.app :is(.change-fields,.report-tools) :is(select,input):hover{border-color:var(--accent)}
.app :is(.change-fields,.report-tools) input::placeholder{color:var(--muted)}
</style>
<style scoped>
.change-fields,.change-fields label,.change-fields :slotted(label){display:flex;align-items:center;gap:9px;flex-wrap:wrap}
.change-fields{gap:12px 22px;padding:16px var(--panel-pad);border-bottom:1px solid var(--border)}
.change-fields label,.change-fields :slotted(label){font-size:13px;color:var(--muted)}

.change-fields :slotted(button){margin-left:auto}
</style>
