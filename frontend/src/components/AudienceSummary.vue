<script setup>
import { computed } from 'vue'
import { Plus, UsersRound } from 'lucide-vue-next'
import { number, percent } from '../api'
import { segmentStyle } from '../cohorts'

const props = defineProps({segments:Array,total:Number,search:String,loading:Boolean})
defineEmits(['segment'])
const groups = computed(()=>props.segments.map(row=>({...row,...segmentStyle(row.name)}))
  .sort((a,b)=>a.order-b.order))
</script>

<template>
  <section class="panel audience" aria-label="活跃度分群" :aria-busy="loading">
    <div class="audience-total">
      <h2><UsersRound :size="17"/> {{search?'搜索匹配用户':'匿名用户总数'}}</h2>
      <strong>{{loading?'…':number(total)}}</strong> 人
    </div>
    <div v-if="loading || !total" class="inline-empty" role="status">{{loading?'正在匹配用户…':'没有匹配的用户'}}</div>
    <div v-else>
      <div class="population" aria-hidden="true">
        <i v-for="item in groups" :key="item.name" :style="{flex:item.value,background:item.color}"/>
      </div>
      <div class="segment-legend">
        <button v-for="item in groups" :key="item.name" :style="{'--group':item.color}"
          :aria-label="'创建群体 '+item.name" :aria-description="number(item.value)+' 人，占 '+percent(item.value/total)"
          @click="$emit('segment',item.name)">
          <i/>{{item.name}}<Plus :size="14"/>
          <span><b>{{number(item.value)}}</b> 人 · {{percent(item.value/total)}}</span>
        </button>
      </div>
    </div>
    <p>分群依据当前样本的观看深度与频次。选择分群可新建用户群体。<strong v-if="search">群体规则不包含 ID 搜索条件。</strong></p>
  </section>
</template>

<style scoped>
.audience {display:grid;align-items:center;grid-template-columns:21% 1fr;padding:var(--panel-pad);gap:12px 3%;margin-bottom:var(--gap)}
.audience-total {border-right:1px solid var(--border);font-size:14px;color:var(--muted)}
.audience-total h2 {display:flex;align-items:center;gap:8px;font-size:14px}
.audience-total h2 svg {color:var(--accent)}
.audience-total strong {display:inline-block;line-height:1.25;margin-top:6px;color:var(--text);font-size:clamp(27px,2.25vw,38px);letter-spacing:-.6px}
.population {display:flex;height:14px;border-radius:5px;overflow:hidden}
.population i+i {box-shadow:inset 2px 0 var(--surface)}
.audience .segment-legend {display:flex;flex-direction:row;gap:10px;margin:10px 0 0;flex-wrap:wrap;padding:0}
.segment-legend button {flex:1 1 145px;display:grid;grid-template-columns:9px auto 1fr;gap:2px 8px;align-items:center;text-align:left;font-size:13px;border:0;background:none;color:var(--text);padding:4px 6px;border-radius:6px}
.segment-legend button:hover,.segment-legend button:focus-visible {background:var(--subtle)}
.segment-legend button i {background:var(--group);border-radius:50%;width:9px;height:9px}
.segment-legend button span {grid-column:2/-1;color:var(--muted)}
.segment-legend b {font-size:18px;font-weight:650;color:var(--text);margin-right:2px}
.segment-legend svg {color:var(--accent)}
.audience p {grid-column:1/-1;color:var(--muted);font-size:12px;margin:0}
@media(max-width:800px){.audience {grid-template-columns:1fr}.audience-total {border:0}}
</style>
