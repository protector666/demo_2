<script setup>
import { computed, ref } from 'vue'
import { rankingPercent } from '../../experiments'
import { trainingVariantLabel } from '../../studies'

const props = defineProps({rows:Array})
defineEmits(['inspect'])
const chosen = ref(null), metric = ref('ndcg')
const bpr = computed(()=>props.rows.filter(row=>row.algorithm==='bpr' && row.config.seed!=null))
const seeds = computed(()=>Array.from(new Set(bpr.value.map(row=>row.config.seed))).sort((a,b)=>a-b))
const seed = computed({
  get:()=>seeds.value.includes(chosen.value) ? chosen.value : seeds.value.includes(42) ? 42 : seeds.value[0],
  set:value=>{chosen.value=value},
})
const variants = ['raw','multi','duration','matched_duration','combined','matched_combined']
const index = row => variants.indexOf(row.config.ablation_variant||'raw')
const shown = computed(()=>bpr.value.filter(row=>row.config.seed===seed.value)
  .sort((a,b)=>index(a)-index(b)))
const scale = computed(()=>Math.max(...shown.value.map(row=>row.metrics[metric.value]||0),1e-12))
const baseline = computed(()=>shown.value.find(row=>index(row)===0)?.metrics[metric.value])
function difference(row){
  const current = row.metrics[metric.value]
  if (!Number.isFinite(current)||!Number.isFinite(baseline.value)) return '—'
  if (index(row)===0) return '基线'
  const delta = (current-baseline.value)*100
  return (delta>0?'+':'')+delta.toFixed(3)
}
</script>

<template>
  <section v-if="bpr.length" class="panel variant-chart">
    <div class="panel-heading">
      <div>
        <h2>BPR-MF 训练标签对照</h2>
        <p>末列为相对观看基线的差值（百分点）。单次测量，点击查看区间与凭证。</p>
      </div>
      <div class="actions wrap">
        <label>种子 <select v-model="seed" aria-label="选择训练种子">
          <option v-for="value in seeds" :value="value" :key="value">{{value}}</option>
        </select></label>
        <div class="segmented">
          <button v-for="key in ['ndcg','recall']" :key="key" :aria-pressed="metric===key"
            :class="{active:metric===key}" @click="metric=key">
            {{key==='ndcg'?'NDCG':'Recall'}}@{{shown[0]?.config.top_k}}
          </button>
        </div>
      </div>
    </div>
    <div class="variant-plot">
      <button v-for="row in shown" :key="row.id" @click="$emit('inspect',row)" :title="row.id">
        <span>{{trainingVariantLabel(row)||row.config.ablation_variant||'观看基线'}}</span>
        <span class="variant-track"><i :class="{matched:row.config.matched_variant}"
          :style="{width:(row.metrics[metric]||0)/scale*100+'%'}"></i></span>
        <b>{{rankingPercent(row.metrics[metric])}}</b>
        <small :class="{gain:row.metrics[metric]>baseline,loss:row.metrics[metric]<baseline}">{{difference(row)}}</small>
      </button>
    </div>
  </section>
</template>

<style scoped>
.variant-chart label {font-size:13px;color:var(--muted)}
.variant-chart select {color:var(--text);border:1px solid var(--border);background:var(--surface);padding:7px;border-radius:7px}
.variant-plot {display:grid;gap:3px;padding:10px 18px 19px}
.variant-plot button {display:grid;grid-template-columns:140px minmax(25px,1fr) 65px 72px;gap:14px;align-items:center;text-align:left;background:transparent;color:var(--text);border:0;border-radius:7px;font-size:13px;padding:6px}
.variant-plot button:hover {background:var(--subtle)}
.variant-plot b {text-align:right}
.variant-track {border-radius:4px;background:var(--subtle);height:10px}
.variant-track i {display:block;background:var(--chart-1);height:100%;border-radius:4px}
.variant-track i.matched {background:var(--chart-2)}
.variant-plot small {text-align:right;font-size:13px;color:var(--muted)}
.variant-plot .gain {color:var(--teal)}
.variant-plot .loss {color:var(--rose)}
@media(max-width:650px) {
  .variant-plot button {grid-template-columns:1fr 58px 54px;gap:5px}
  .variant-track {grid-row:2;grid-column:1/-1;height:7px}
  .variant-plot {padding:8px 12px 15px}
}
</style>
