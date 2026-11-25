<script setup>
import { computed } from 'vue'
import Chart from './Chart.vue'
import DataState from './DataState.vue'
import { useQuery, selectedDataset } from '../store'
import { number, percent, queryString } from '../api'

const supported = computed(() => selectedDataset.value?.id === 'shortvideo' && selectedDataset.value?.capabilities?.category)
// Mounted only for supported sources; parent unmounts on source switch.
const { data, loading, error, reload } = useQuery('/analysis/categories')
const feedback = [{ key: 'liked', label: '点赞' }, { key: 'commented', label: '评论' }]
const weight = value => value == null ? '—' : Number(value).toLocaleString('zh-CN', { maximumFractionDigits: 3 })
const option = computed(() => {
  const rows = (data.value?.rows || []).slice(0, 10).toReversed()
  return {
    tooltip: { trigger: 'axis', renderMode: 'richText' }, legend: { bottom: 0 },
    grid: { left: 100, right: 25, top: 12, bottom: 40 },
    xAxis: { type: 'value', axisLabel: { hideOverlap: true, formatter: value => value >= 1000 ? `${value / 1000}k` : String(value) } }, yAxis: { type: 'category', data: rows.map(row => row.name), axisLabel: { width: 85, overflow: 'truncate' } },
    series: [
      { name: '涉及事件数', type: 'bar', data: rows.map(row => row.event_count), itemStyle: { color: '#8983f4' } },
      { name: '1/m 分摊贡献', type: 'bar', data: rows.map(row => row.contribution), itemStyle: { color: '#21a995' } },
    ],
  }
})
function exportUrl(format) {
  return `/api/analysis/categories/export?${queryString({ ...data.value.filters, expected_version: data.value.dataset.version, format })}`
}
</script>

<template>
  <section v-if="supported" class="panel multi-category-panel" aria-label="根分类多标签统计">
    <div class="panel-heading"><div><h2>多分类统计 <span class="pill quiet">根分类 · 每事件 1/m</span></h2><p>同一事件可涉及多个根分类，分摊贡献合计守恒。</p></div></div>
    <DataState v-if="loading || error || !data" :loading="loading" :error="error" :empty="!data" @retry="reload" />
    <template v-else>
      <div class="category-scope">
        <span>筛选事件 <strong>{{ number(data.summary.events) }}</strong></span>
        <span>分类覆盖合计 <strong>{{ number(data.summary.membership_count) }}</strong></span>
        <span>分摊贡献合计 <strong>{{ weight(data.summary.contribution_sum) }}</strong></span>
        <span>含未知分类 <strong>{{ number(data.summary.unresolved_events) }}</strong></span>
      </div>
      <p class="category-note">{{ data.definitions.filter_scope }}。只使用第 1 层根分类；未知 ID、非根 ID 与空分类保留在未知桶，不混入父子分类。</p>
      <div class="category-downloads"><a class="text-btn" :href="exportUrl('csv')">下载根分类 CSV</a><a class="text-btn" :href="exportUrl('xlsx')">下载根分类 Excel</a><small class="muted">版本 {{ data.dataset.version }}</small></div>
      <Chart v-if="data.rows.length" :option="option" :height="350" label="根分类涉及事件数与分摊贡献；按贡献显示前十项" />
      <p v-else class="inline-empty">当前筛选没有事件；导出仍保留版本、筛选与零事件分母。</p>
      <p class="category-note">图显示贡献最多的前 10 项，横轴 k 表示千；下表与导出包含全部 {{ data.rows.length }} 个桶。覆盖占比之和可能超过 100%，分摊占比之和为 100%（空结果除外）。</p>
      <div v-if="data.rows.length" class="category-table-scroll">
        <table class="category-table"><thead><tr><th>根分类 / ID</th><th>涉及事件数 / 占比</th><th>分摊贡献 / 占比</th><th v-for="action in feedback" :key="action.key">{{ action.label }}正例 / 已知事件 · 未知</th><th v-for="action in feedback" :key="action.key">{{ action.label }}分摊正例 / 已知权重 · 率</th></tr></thead>
          <tbody><tr v-for="row in data.rows" :key="row.category_id"><td>{{ row.name }}<small>{{ row.category_id }}</small></td><td>{{ number(row.event_count) }}<small>{{ percent(row.coverage_rate) }}</small></td><td>{{ weight(row.contribution) }}<small>{{ percent(row.contribution_share) }}</small></td><td v-for="action in feedback" :key="action.key">{{ number(row[`${action.key}_positive_events`]) }} / {{ number(row[`${action.key}_known_events`]) }}<small>未知 {{ number(row[`${action.key}_unknown_events`]) }} · {{ percent(row[`${action.key}_event_rate`]) }}</small></td><td v-for="action in feedback" :key="action.key">{{ weight(row[`${action.key}_positive_weight`]) }} / {{ weight(row[`${action.key}_known_weight`]) }}<small>{{ percent(row[`${action.key}_weighted_rate`]) }}</small></td></tr></tbody>
        </table>
      </div>
      <details class="category-note"><summary>统计口径与反馈分母</summary><p>{{ data.definitions.feedback }}。导出还包含转发、关注、收藏和负反馈的已知/未知计数与权重。空分母显示“—”，不当作 0%。</p><p>{{ data.definitions.unknown }}。完全未知事件 {{ number(data.summary.fully_unknown_events) }} 条。</p><p>{{ data.definitions.limits }}。</p><p class="category-hash">分类字典 SHA256：{{ data.taxonomy_sha256 }}</p></details>
    </template>
  </section>
</template>

<style scoped>
.multi-category-panel{margin-top:14px;min-width:0;padding:0 20px 16px}
.multi-category-panel .panel-heading{padding-left:0;padding-right:0;margin-bottom:18px;flex-wrap:wrap}
.category-scope,.category-downloads{display:flex;flex-wrap:wrap;gap:14px 24px;align-items:center}
.category-scope{font-size:13px;padding:4px 0 12px}.category-scope strong{margin-left:6px}
.category-note{font-size:12px;color:var(--muted,#7d879b);line-height:1.8;margin:12px 0;overflow-wrap:anywhere}
.category-downloads{margin:12px 0}.category-downloads a{text-decoration:none}
.category-table-scroll{overflow:auto;max-width:100%;max-height:460px}
.category-table{width:100%;min-width:900px;border-collapse:collapse;font-size:12px;text-align:left}
.category-table th,.category-table td{padding:12px 10px;border-bottom:1px solid var(--border,#e6eaf2);white-space:nowrap}
.category-table th{position:sticky;top:0;background:var(--surface,#fff);z-index:1}
.category-table small{display:block;color:var(--muted,#7d879b);margin-top:4px}
.category-hash{word-break:break-all}summary{cursor:pointer}
</style>
