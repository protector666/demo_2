<script setup>
import { computed } from 'vue'
import { ChevronRight, ArrowRight } from 'lucide-vue-next'
import { number, percent } from '../../api'
import { rankingPercent } from '../../experiments'
import { flowParts, flowPath, points } from '../../diagnostics'
const props = defineProps({data:Object})
defineEmits(['section','cases'])
const counts = computed(() => props.data.counts)
const warm = computed(() => counts.value.positive_events - counts.value.cold_user_events)
const inCatalog = computed(() => warm.value - counts.value.cold_item_events)
const parts = computed(() => flowParts(counts.value))
const total = computed(() => props.data.overall)
const metrics = computed(() => total.value.metrics)
const ndcg = computed(() => total.value.paired.ndcg)
const measures = computed(() => [
  ['hit_users','命中用户'],['hit_targets','命中目标'],['recall','Recall@'+props.data.top_k],
  ['ndcg','NDCG@'+props.data.top_k],['coverage','目录覆盖率']
])
const exclusions = [
  ['new_user_events','训练期未出现的用户'],['insufficient_history_events','相关历史不足两个视频'],
  ['seen_target_events','训练期已看过'],['duplicate_target_events','同一用户的重复目标']
]
</script>

<template>
  <div class="diagnostic-grid">
    <section class="panel flow-panel">
      <header class="dx-heading">
        <div><h2>测试目标去向</h2><p>按用户、目录和观看历史依次筛选</p></div>
        <span class="topk">Top {{data.top_k}}</span>
      </header>
      <div class="flow-map">
        <div class="flow-origin"><span>相关事件</span><strong>{{number(counts.positive_events)}}</strong>
          <small>共 {{number(counts.total_events)}} 条观测</small>
        </div>
        <svg viewBox="0 0 196 200" preserveAspectRatio="none" aria-hidden="true">
          <g v-for="(part,i) in parts" :key="part.key" :class="part.key">
            <path :d="flowPath(parts,i)" transform="translate(8 0)" fill="currentColor" fill-opacity=".22"/>
            <rect v-for="side in [0,1]" :key="side" :x="side*188" width="8" rx="2"
                  :y="parts.slice(0,i).reduce((sum,p)=>sum+p.share*132,0)+(side?i*34:34)"
                  :height="part.share*132" fill="currentColor"/>
          </g>
        </svg>
        <div class="flow-destinations">
          <div v-for="part in parts" :key="part.key" :class="part.key">
            <span><i/><em>{{part.label}}</em></span>
            <strong>{{number(part.count)}}</strong><small>{{ percent(part.share) }}</small>
          </div>
        </div>
      </div>
      <p v-if="warm" class="flow-coverage">通过用户门槛的 {{number(warm)}} 条事件中，<b>{{number(inCatalog)}} 条</b>位于训练目录内（{{percent(inCatalog/warm)}}）。</p>
      <details class="flow-audit">
        <summary>核对筛选明细和分母</summary>
        <p>相关事件为观看超过 3 秒或已知点赞。下列项目合计 {{number(parts[2].count)}} 条，训练目录外事件只统计通过用户门槛的记录。</p>
        <div v-for="[key,label] in exclusions" :key="key"><span>{{label}}</span><b>{{number(counts[key])}}</b></div>
        <p>每位用户的同一视频只保留第一次合格目标。合格目标涉及 {{number(counts.target_items)}} 个不同视频。以上三类占比均以相关事件为分母。</p>
      </details>
    </section>

    <section class="panel result-panel">
      <header class="dx-heading">
        <div><h2>榜单命中表现</h2><p>{{number(total.users)}} 位用户 · {{number(data.catalog)}} 个候选视频</p></div>
        <button class="text-btn" @click="$emit('cases')">看案例 <ChevronRight :size="14"/></button>
      </header>
      <div class="dx-score" role="table" aria-label="整体推荐效果">
        <div role="row"><span role="columnheader">测试指标</span>
          <span v-for="(_,i) in metrics" :key="i" role="columnheader"><b :class="['model-key',{'key-b':i}]">{{i?'B':'A'}}</b>{{i?'对比':'基准'}}</span>
        </div>
        <div v-for="[key,label] in measures" :key="key" role="row">
          <span role="rowheader">{{label}}</span>
          <strong v-for="(m,i) in metrics" :key="i" role="cell">
            {{key.startsWith('hit_')?number(m[key]):rankingPercent(m[key])}}
          </strong>
        </div>
      </div>
      <p class="score-note" v-if="ndcg">
        NDCG 差值（B − A）<b>{{points(ndcg.delta)}}</b> 个百分点
        <template v-if="ndcg.interval"> · 95% 区间 [{{points(ndcg.interval[0])}}, {{points(ndcg.interval[1])}}]{{ndcg.interval[0]<=0&&ndcg.interval[1]>=0?'，包含零':''}}</template>
        <template v-else> · 样本不足或差值恒定，未给出区间</template>
      </p>
      <p v-else class="score-note">可在上方选择同协议实验，查看配对差值。</p>
    </section>
  </div>

  <section class="panel opportunity">
    <header class="dx-heading">
      <div><h2>哪些目标没有命中？</h2><p>仅统计 {{number(total.targets)}} 个合格目标。被排除的事件不计入排名失误。</p></div>
      <button class="text-btn" @click="$emit('section','cohorts')">按群体查看 <ArrowRight :size="15"/></button>
    </header>
    <div v-for="(m,i) in metrics" :key="i" class="target-line">
      <b :class="['model-key',{'key-b':i}]">{{i?'B':'A'}}</b>
      <span>进入榜单 <b>{{number(m.hit_targets)}}</b></span>
      <span>未进入前 {{data.top_k}} 位 <b>{{number(total.targets-m.hit_targets)}}</b></span>
      <span>目标命中占比 <b>{{rankingPercent(total.targets?m.hit_targets/total.targets:null)}}</b></span>
    </div>
    <p>目标命中占比按目标计数。Recall 先算每位用户的目标命中比例，再对用户取平均。</p>
  </section>
</template>
