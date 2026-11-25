<script setup>
import { computed } from 'vue'
import { percentagePoints, rankingPercent } from '../experiments'
import { useQuery } from '../store'
import DataState from './DataState.vue'

const props = defineProps({ path: { type: String, required: true }, userId: { type: String, required: true } })
const { data, loading, error, reload } = useQuery(
  () => `${props.path}/${encodeURIComponent(props.userId)}`, () => ({}), false
)

const positions = computed(() => {
  if (!data.value) return []
  const baseline = data.value.item_rate.ranking
  const weighted = data.value.category_affinity.ranking
  const hits = new Set(data.value.hit_ids)
  return weighted.map((video, index) => {
    const previous = baseline.indexOf(video)
    let movement = '新入榜'
    if (previous === index) movement = '名次相同'
    else if (previous >= 0) movement = `原第 ${previous + 1} 名`
    return { rank: index + 1, before: baseline[index], beforeHit: hits.has(baseline[index]),
      dropped: !weighted.includes(baseline[index]), after: video, afterHit: hits.has(video), movement }
  })
})
</script>

<template>
  <DataState v-if="loading || error" :loading="loading" :error="error" @retry="reload"/>
  <template v-else-if="data && data.user_id === userId">
    <p class="pair-summary" aria-live="polite">
      用户 {{ userId }} · {{ data.candidate_count }} 个候选 · {{ data.target_count }} 个有效观看目标 · {{ data.ranking_change_label }}
      <strong>NDCG@10 差值 {{ percentagePoints(data.category_affinity.ndcg - data.item_rate.ndcg) }}</strong>
    </p>
    <p v-if="data.entry_components" class="pair-summary entry-detail">
      <span>新入榜命中 {{ percentagePoints(data.entry_components.entered_ndcg) }}</span>
      <span>移出命中 {{ percentagePoints(data.entry_components.exited_ndcg) }}</span>
      <span>保留命中名次变化 {{ percentagePoints(data.entry_components.retained_ndcg) }}</span>
    </p>
    <table class="pair-table" :aria-label="`匿名用户 ${userId} 的 Top 10 对照`">
      <thead><tr>
        <th scope="col">名次</th>
        <th scope="col">平滑视频有效观看率<small>NDCG@10 {{ rankingPercent(data.item_rate.ndcg) }}</small></th>
        <th scope="col">分类偏好加权<small>NDCG@10 {{ rankingPercent(data.category_affinity.ndcg) }}</small></th>
      </tr></thead>
      <tbody>
        <tr v-for="row in positions" :key="row.rank">
          <th scope="row">{{ row.rank }}</th>
          <td>
            <span>视频 {{ row.before }}</span>
            <small><b :class="{hit:row.beforeHit}">{{ row.beforeHit ? '命中' : '未命中' }}</b><template v-if="row.dropped"> · 移出前十</template></small>
          </td>
          <td>
            <span>视频 {{ row.after }}</span>
            <small><b :class="{hit:row.afterHit}">{{ row.afterHit ? '命中' : '未命中' }}</b> · {{ row.movement }}</small>
          </td>
        </tr>
      </tbody>
    </table>
  </template>
</template>

<style scoped>
.pair-summary {display:flex;flex-wrap:wrap;gap:4px 18px;margin:0;padding:0 22px 16px;color:var(--muted);font-size:13px}
.pair-summary strong {color:var(--text);font-weight:600}
.pair-table {width:100%;min-width:0;table-layout:fixed;font-variant-numeric:tabular-nums}
.pair-table :is(th,td) {text-align:left;white-space:normal;overflow-wrap:anywhere;padding:9px 16px}
.pair-table th:first-child {width:64px;text-align:center}
.pair-table tbody th {color:var(--muted)}
.pair-table small {display:block;color:var(--muted);font-size:12px;line-height:1.6;font-weight:400}
.pair-table b {font-weight:400}
.pair-table .hit {color:var(--accent);font-weight:650}
@media (max-width:600px) {
  .pair-summary {padding-inline:16px}
  .pair-table :is(th,td) {padding:8px 6px}
  .pair-table th:first-child {width:38px}
}
</style>
