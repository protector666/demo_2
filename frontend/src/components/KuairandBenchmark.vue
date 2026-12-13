<script setup>
import ResearchTabs from './research/ResearchTabs.vue'
import RecallEvidence from './research/RecallEvidence.vue'
import { computed, ref } from 'vue'
import { Download, FileChartColumn, FlaskConical } from 'lucide-vue-next'
import { number } from '../api'
import { rankingPercent } from '../experiments'
import { useQuery } from '../store'
import { KUAIRAND_DATASET } from '../quality'
import { workspaceHref } from '../workspace-route'
import DataState from './DataState.vue'
import KuairandHistory from './KuairandHistory.vue'
import KuairandUserRankings from './KuairandUserRankings.vue'
import KuairandNdcgCutoffs from './KuairandNdcgCutoffs.vue'
import KuairandProfileShuffle from './KuairandProfileShuffle.vue'

const { data, loading, error, reload } = useQuery('/research/kuairand',()=>({}),false)
const result = computed(()=>data.value?.summary)
const section=ref('result')
const sections=[['result','总体效果'],['recall','命中与召回'],['rankings','用户榜单'],['cutoffs','名次贡献'],['history','分组诊断'],['shuffle','打乱对照']]
const metricLabels = {recall:'Recall@10', ndcg:'NDCG@10'}
function points(value) {
  return `${value>0?'+':''}${(value*100).toFixed(2)}`
}
</script>

<template>
  <ResearchTabs v-if="result" v-model="section" :items="sections" label="快手研究分区"/>
  <section v-if="!result||section==='result'" class="panel kuairand-benchmark" aria-label="快手随机曝光候选基线">
    <div class="panel-heading table-heading">
      <div>
        <h2><FlaskConical :size="18"/>快手随机曝光候选基线</h2>
        <p>用早期常规推荐训练，在用户后来随机曝光的候选中比较 Top 10 排序。</p>
      </div>
      <div v-if="result" class="actions wrap">
        <a class="btn" :href="workspaceHref('reports',KUAIRAND_DATASET)"><FileChartColumn :size="15"/>查看研究报告</a>
        <a class="btn" :href="`/api/research/kuairand/${result.version}/bundle`"><Download :size="15"/>下载证据 ZIP</a>
      </div>
    </div>
    <DataState v-if="loading||error" :loading="loading" :error="error" @retry="reload"/>
    <div v-else-if="!result" class="inline-empty">{{ data?.reason }}</div>
    <template v-else>
      <dl class="benchmark-counts">
        <div><dt>训练观测</dt><dd>{{ number(result.counts.train_rows) }}</dd></div>
        <div><dt>参与评估的用户</dt><dd>{{ number(result.counts.evaluated_users) }}</dd></div>
        <div><dt>用户–视频候选</dt><dd>{{ number(result.counts.candidates) }}</dd></div>
        <div><dt>有效观看目标</dt><dd>{{ number(result.counts.targets) }}</dd></div>
      </dl>
      <button class="recall-link" @click="section='recall'">如何解释命中数与平均召回率的差异？ <span>查看分解 →</span></button>
      <div class="table-scroll">
        <table>
          <thead><tr><th scope="col">基线</th><th scope="col" class="numeric">Recall@10</th><th scope="col" class="numeric">NDCG@10</th><th scope="col" class="numeric">候选覆盖率</th></tr></thead>
          <tbody>
            <tr v-for="model in result.models" :key="model.id">
              <th scope="row">{{ model.name }}</th><td class="numeric">{{ rankingPercent(model.recall) }}</td>
              <td class="numeric">{{ rankingPercent(model.ndcg) }}</td><td class="numeric">{{ rankingPercent(model.coverage) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="benchmark-details">
        <h3>分类偏好加权相对视频基线</h3>
        <p v-for="(label,key) in metricLabels" :key="key">{{ label }} {{ points(result.paired.metrics[key].difference) }} 个百分点，95% 配对区间为 {{ points(result.paired.metrics[key].ci_lower) }} 至 {{ points(result.paired.metrics[key].ci_upper) }} 个百分点。</p>
        <p v-if="Object.values(result.paired.metrics).every(metric=>!metric.interval_excludes_zero)" class="muted">两项区间均包含零，现有样本不足以确认稳定提升。</p>
        <details>
          <summary>查看时间划分、候选规则与版本</summary>
          <dl class="definition-list">
            <div><dt>切点</dt><dd>{{ result.recipe.cutoff_day }} 00:00 (UTC+8)</dd></div>
            <div><dt>候选</dt><dd>{{ result.recipe.candidates }}</dd></div>
            <div><dt>随机测试原始范围</dt><dd>{{ number(result.counts.random_test_rows) }} 条观测，{{ number(result.counts.random_test_users) }} 位用户</dd></div>
            <div><dt>纳入用户</dt><dd>{{ result.recipe.eligible }}</dd></div>
            <div><dt>排除用户</dt><dd>历史不足 {{ number(result.counts.excluded_history_users) }} 人，候选太少 {{ number(result.counts.excluded_small_pool_users) }} 人，标签单一 {{ number(result.counts.excluded_single_label_users) }} 人</dd></div>
            <div><dt>有效观看标签</dt><dd>{{ result.recipe.relevance }}</dd></div>
            <div><dt>覆盖率分母</dt><dd>评估候选并集的 {{ number(result.counts.candidate_items) }} 个视频</dd></div>
            <div><dt>数据版本</dt><dd><code>{{ result.dataset_version }}</code></dd></div>
            <div><dt>证据版本</dt><dd><code>{{ result.version }}</code></dd></div>
          </dl>
        </details>
      </div>
      <div class="panel-footnote">评估范围为实际随机曝光的候选。线上收益需要独立验证。</div>
    </template>
  </section>
  <RecallEvidence v-if="result&&section==='recall'" :key="result.version" :version="result.version"/>
  <KuairandProfileShuffle v-if="result&&section==='shuffle'" :key="`shuffle-${result.version}`" :version="result.version"/>
  <KuairandNdcgCutoffs v-if="result&&section==='cutoffs'" :key="`cutoffs-${result.version}`" :version="result.version"/>
  <KuairandHistory v-if="result&&section==='history'" :key="result.version" :version="result.version"/>
  <KuairandUserRankings v-if="result&&section==='rankings'" :key="`rankings-${result.version}`" :version="result.version"/>
</template>

<style scoped>
.benchmark-counts {display:grid;grid-template-columns:repeat(4,minmax(0,1fr));margin:0;padding:0 22px 20px;gap:12px}
.benchmark-counts>div {background:var(--subtle);padding:12px;border-radius:7px}
.benchmark-counts dt {color:var(--muted);font-size:12px}
.benchmark-counts dd {margin:3px 0 0;font-size:22px;font-weight:600}
.benchmark-details {padding:18px 22px 0}
.benchmark-details h3 {font-size:15px;margin-bottom:6px}
.benchmark-details p {margin:4px 0}
.benchmark-details details {margin-top:13px}
.benchmark-details .definition-list>div {gap:12px}
.benchmark-details dt {flex-shrink:0}
.benchmark-details dd {text-align:right;overflow-wrap:anywhere}
.kuairand-benchmark tbody th {color:var(--text);font-weight:600}
@media(max-width:600px) {
  .kuairand-benchmark .table-heading {flex-wrap:wrap}
  .benchmark-counts {grid-template-columns:repeat(2,minmax(0,1fr));padding-inline:17px}
  .benchmark-details {padding-inline:17px}
}
</style>
