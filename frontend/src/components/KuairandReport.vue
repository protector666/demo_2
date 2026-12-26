<script setup>
import { computed } from 'vue'
import { Download, ExternalLink, FileChartColumn, FlaskConical } from 'lucide-vue-next'
import { number } from '../api'
import { state, useQuery } from '../store'
import { KUAIRAND_DATASET } from '../quality'
import { workspaceHref } from '../workspace-route'
import DataState from './DataState.vue'

const {data,loading,error,reload} = useQuery('/research/kuairand',()=>({}),false)
const report = computed(()=>data.value?.summary)
const reportUrl = computed(()=>report.value ? `/api/research/kuairand/${report.value.version}/report` : '')
</script>

<template>
  <section class="panel kuairand-report" aria-label="快手随机曝光研究报告">
    <div class="panel-heading table-heading">
      <div>
        <h2><FileChartColumn :size="18"/>快手随机曝光研究报告</h2>
        <p>查看两条基线在不同列表长度下的得分、各名次贡献，以及按候选规模和训练历史分组的结果。</p>
      </div>
      <a v-if="report" class="btn" :href="workspaceHref('experiments',KUAIRAND_DATASET,state)"><FlaskConical :size="15"/>查看实验结果</a>
    </div>
    <DataState v-if="loading||error" :loading="loading" :error="error" @retry="reload"/>
    <div v-else-if="!report" class="inline-empty">{{ data?.reason }}</div>
    <template v-else>
      <dl class="report-counts">
        <div><dt>评估用户</dt><dd>{{ number(report.counts.evaluated_users) }}</dd></div>
        <div><dt>用户–视频候选</dt><dd>{{ number(report.counts.candidates) }}</dd></div>
        <div><dt>有效观看目标</dt><dd>{{ number(report.counts.targets) }}</dd></div>
      </dl>
      <div class="report-actions">
        <p>固定实验 <code>{{ report.version }}</code></p>
        <div class="actions wrap">
          <a class="btn" :href="reportUrl" target="_blank" rel="noopener"><ExternalLink :size="15"/>预览报告</a>
          <a class="btn" :href="`${reportUrl}?download=true`"><Download :size="15"/>下载 HTML</a>
          <a class="btn primary" :href="`${reportUrl}.zip`"><Download :size="15"/>下载报告包 ZIP</a>
        </div>
      </div>
      <p class="panel-footnote">ZIP 内含离线 HTML、总体与分组 CSV、名次贡献、榜单变化与收益、入榜和名次变化的得分分解、原始实验凭证和 SHA256 校验表。有偏好打乱对照的版本还包含供体得分矩阵与逐用户对照 CSV。</p>
    </template>
  </section>
</template>

<style scoped>
.report-counts {display:grid;grid-template-columns:repeat(3,minmax(0,1fr));margin:0;padding:0 22px 18px;gap:12px}
.report-counts>div {background:var(--subtle);border-radius:6px;padding:12px}
.report-counts dt {color:var(--muted);font-size:12px}
.report-counts dd {margin:3px 0 0;font-size:21px;font-weight:600}
.report-actions {padding:0 22px;display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px}
.report-actions p {overflow-wrap:anywhere}
@media(max-width:600px) {
  .kuairand-report .table-heading {flex-wrap:wrap}
  .report-counts,.report-actions {padding-inline:17px}
  .report-counts {gap:7px}
  .report-counts>div {padding:9px}
  .report-counts dd {font-size:17px}
}
</style>
