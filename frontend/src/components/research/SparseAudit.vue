<script setup>
import { computed, ref } from 'vue'
import { selectedDataset, state, useQuery } from '../../store'
import { number } from '../../api'
import { points } from '../../diagnostics'
import DataState from '../DataState.vue'

const props=defineProps({day:Object})
const open=ref(false)
const {data,error,loading,reload}=useQuery('/experiments/sparsity',
  ()=>({dataset_id:state.dataset,expected_version:selectedDataset.value?.version}),false)
const record=computed(()=>data.value?.report?.windows.find(w=>w.date===props.day.date))
const totals=computed(()=>data.value?.report?.counts)
</script>

<template>
  <details class="review-notes sparse-audit" @toggle="open=$event.target.open">
    <summary>为什么多数人得分持平？</summary>
    <template v-if="open">
      <DataState v-if="loading||error" :loading="loading" :error="error" @retry="reload"/>
      <p v-else-if="!record">{{data?.reason||'缺少对应日期的持平凭证。'}}</p>
      <template v-else>
        <p>三天共有 {{number(totals.neither+totals.tied_with_hit)}} 人持平，其中 <b>{{number(totals.neither)}} 人在热门和三个 BPR 榜单里都没有命中</b>，另 {{totals.tied_with_hit}} 人命中后同分。得分相同无法说明用户满意。</p>
        <div class="table-scroll">
          <table aria-label="热门榜单和任一 BPR 榜单是否命中">
            <thead><tr><th>范围</th><th>均未命中</th><th>仅热门</th><th>仅 BPR</th><th>均有命中</th><th>得分有变化</th></tr></thead>
            <tbody><tr v-for="[scope,r] in [[day.date,record.counts],['三日合计',totals]]" :key="scope">
              <th>{{scope}}</th><td>{{number(r.neither)}}</td><td>{{r.baseline_only}}</td>
              <td>{{r.trial_only}}</td><td>{{r.both}}</td><td>{{r.changed}}</td>
            </tr></tbody>
          </table>
        </div>
        <p>前四类互斥，BPR 任一种子命中即计入。最后一列另按三种子平均 NDCG 与热门的差值统计，不能与前四类相加。</p>
        <p>若排除 {{day.date}}，另两日等权差值为 {{points(record.without_day)}} 个百分点。这项事后检查只说明结果对日期的敏感程度，不改变原判定。</p>
      </template>
    </template>
  </details>
</template>

<style scoped>
.sparse-audit {margin-top:14px}
.sparse-audit b {color:var(--text)}
</style>
