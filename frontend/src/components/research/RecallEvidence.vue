<script setup>
import { computed, ref } from 'vue'
import { number } from '../../api'
import { useQuery } from '../../store'
import DataState from '../DataState.vue'

const props = defineProps({version:String})
const {data,loading,error,reload} = useQuery(() => '/research/kuairand/'+props.version+'/recall',()=>({}),false)
const mode = ref('macro')
const scale = computed(() => Math.max(...data.value.groups.map(g=>Math.abs(g[mode.value])),1e-12))
function points(value) { return (value>0?'+':'')+(value*100).toFixed(3) }
</script>

<template>
  <DataState v-if="loading||error||!data" :loading="loading" :error="error" @retry="reload"/>
  <section v-else class="panel recall-analysis">
    <div class="panel-heading">
      <div><h2>同一批命中，两种召回率</h2>
        <p>分类偏好加权与视频基线相比，前十命中总数由 {{number(data.before)}} 变为 {{number(data.after)}}。</p>
      </div>
      <div class="segmented" aria-label="召回率分母">
        <button v-for="(name,id) in {macro:'每人等权',micro:'每个目标等权'}" :key="id"
          :aria-pressed="mode===id" :class="{active:mode===id}" @click="mode=id">{{name}}</button>
      </div>
    </div>
    <div class="recall-result" aria-live="polite">
      <strong>{{points(data[mode])}} <small>个百分点</small></strong>
      <p v-if="mode==='macro'">主指标 Recall@10。先计算每位用户的命中比例，再对 {{number(data.users)}} 位用户取平均。</p>
      <p v-else>补充指标。用全部命中数除以 {{number(data.targets)}} 个有效观看目标，目标多的用户权重更大。</p>
    </div>
    <div class="contributions">
      <div v-for="row in data.groups" :key="row.label">
        <span><b>{{row.label}}</b><small>{{number(row.users)}} 人 · 命中 {{number(row.before)}} → {{number(row.after)}}</small></span>
        <div class="delta-axis" aria-hidden="true">
          <i :class="{loss:row[mode]<0}" :style="{width:Math.abs(row[mode])/scale*48+'%'}"></i>
        </div>
        <strong>{{points(row[mode])}}</strong>
      </div>
    </div>
    <p class="panel-footnote">条形表示各组对总体差值的贡献，单位为百分点。按有效观看目标数事后分组，仅解释权重变化。稳定性请结合总体配对区间判断。</p>
  </section>
</template>
