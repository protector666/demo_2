<script setup>
import { computed, ref } from 'vue'
import { number } from '../api'
import { rankingPercent } from '../experiments'
import { useQuery } from '../store'
import DataState from './DataState.vue'

const props = defineProps({ version: { type: String, required: true } })
const { data, loading, error, reload } = useQuery(
  () => `/research/kuairand/${props.version}/ndcg-cutoffs`, () => ({}), false
)
const showBands = ref(false)
const rows = computed(() => (showBands.value ? data.value?.segments : data.value?.rows) ?? [])
const total = computed(() => data.value?.rows.find(row => row.k === 10))
const poolPoints = new Intl.NumberFormat('zh-CN', {
  minimumFractionDigits: 3, maximumFractionDigits: 3, signDisplay: 'exceptZero'
})
const extent = computed(() => Math.max(0.00001, ...rows.value.flatMap(row =>
  [Math.abs(row.ci_lower), Math.abs(row.ci_upper), Math.abs(row.difference)])))
const allIncludeZero = computed(() => rows.value.length > 0 &&
  rows.value.every(row => row.ci_lower <= 0 && row.ci_upper >= 0))
const points = computed(() => {
  const digits = showBands.value ? 4 : 3
  return new Intl.NumberFormat('zh-CN', {
    minimumFractionDigits: digits, maximumFractionDigits: digits, signDisplay: 'exceptZero'
  })
})
function position(value) { return 50 + 47 * value / extent.value }
const contrasts = computed(() => data.value?.candidate_contrasts)
const contrastsIncludeZero = computed(() => contrasts.value?.bootstrap_samples > 0 &&
  contrasts.value.rows.every(row => row.ci_lower <= 0 && row.ci_upper >= 0))
function gainPoints(value) { return value == null ? '—' : poolPoints.format(value * 100) }
</script>

<template>
  <section class="panel ndcg-cutoffs ndcg-table-panel" aria-label="不同列表长度的 NDCG">
    <div class="panel-heading"><div>
      <h2>不同列表长度的 NDCG</h2>
      <p v-if="data && showBands">对同一批 {{ number(data.users) }} 位用户，按实际名次给命中视频加权。每人三段共用其理想前十得分作分母，再对用户等权平均。</p>
      <p v-else-if="data">同一批 {{ number(data.users) }} 位用户，分别读取冻结榜单的前 3、5、10 位。命中的有效观看视频排得越靠前，得分越高。</p>
    </div></div>
    <DataState v-if="loading || error" :loading="loading" :error="error" @retry="reload"/>
    <template v-else-if="data">
      <div class="segmented cutoff-view" role="group" aria-label="NDCG 分析视图">
        <button type="button" :class="{active: !showBands}" :aria-pressed="!showBands" @click="showBands = false">列表长度</button>
        <button type="button" :class="{active: showBands}" :aria-pressed="showBands" @click="showBands = true">名次贡献</button>
      </div>
      <table :key="showBands" :aria-label="showBands ? '各名次区段对 NDCG@10 的贡献及配对区间' : '各列表长度的模型得分、差值和配对区间'">
        <thead><tr>
          <th scope="col">{{ showBands ? '名次区段' : '指标' }}</th><th scope="col">视频有效观看率基线</th><th scope="col">分类偏好加权</th>
          <th scope="col">差值（百分点）</th><th scope="col">95% 配对区间（百分点）</th>
        </tr></thead>
        <tbody><tr v-for="row in rows" :key="row.last_rank ?? row.k">
          <th scope="row">{{ showBands ? `第 ${row.first_rank}–${row.last_rank} 名` : `NDCG@${row.k}` }}</th>
          <td><small>视频基线</small>{{ rankingPercent(row.item_rate) }}</td>
          <td><small>分类偏好</small>{{ rankingPercent(row.category_affinity) }}</td>
          <td class="estimate"><small>差值（百分点）</small>{{ points.format(row.difference * 100) }}</td>
          <td class="interval"><small>95% 配对区间（百分点）</small>
            <span>{{ points.format(row.ci_lower * 100) }} 至 {{ points.format(row.ci_upper * 100) }}</span>
            <div class="plot" aria-hidden="true">
              <i class="range" :style="{left: position(row.ci_lower) + '%', right: (100 - position(row.ci_upper)) + '%'}"></i>
              <i class="dot" :style="{left: position(row.difference) + '%'}"></i>
            </div>
          </td>
        </tr></tbody>
      </table>
      <p v-if="showBands && total" class="band-total"><strong>NDCG@10 合计差值 {{ points.format(total.difference * 100) }} 个百分点</strong>
        <span>95% 配对区间为 {{ points.format(total.ci_lower * 100) }} 至 {{ points.format(total.ci_upper * 100) }} 个百分点。</span>
      </p>
      <div class="panel-footnote"><span>差值为分类偏好加权减去视频基线。按用户配对重采样 {{ number(data.bootstrap_samples) }} 次，虚线为零。<template v-if="allIncludeZero">三个区间均包含零。</template><template v-if="showBands">三段的未舍入差值可相加。合计区间按逐用户总差值计算。</template></span></div>
    </template>
  </section>
  <section v-if="!loading && !error && data?.candidate_groups" class="panel ndcg-table-panel candidate-pools" aria-label="按候选规模比较 NDCG@10">
    <div class="panel-heading"><div>
      <h2>按候选规模比较 NDCG@10</h2>
      <p>按每位用户在测试期实际随机曝光的去重、训练未见视频数分组。{{ number(data.users) }} 位用户各计一次。</p>
    </div></div>
    <table aria-label="候选规模分组结果">
      <thead><tr><th scope="col">每人候选数</th><th scope="col">用户数</th><th scope="col">视频基线</th><th scope="col">分类偏好加权</th>
        <th scope="col">差值（百分点）</th><th scope="col">95% 配对区间（百分点）</th></tr></thead>
      <tbody><tr v-for="group in data.candidate_groups" :key="group.min_candidates">
        <th scope="row">{{ group.label }}</th>
        <td><small>用户数</small>{{ number(group.users) }}</td>
        <td><small>视频基线</small>{{ rankingPercent(group.ndcg?.item_rate) }}</td>
        <td><small>分类偏好加权</small>{{ rankingPercent(group.ndcg?.category_affinity) }}</td>
        <td class="estimate"><small>差值（百分点）</small>{{ group.ndcg ? poolPoints.format(group.ndcg.difference * 100) : '—' }}</td>
        <td class="interval"><small>95% 配对区间（百分点）</small>
          {{ group.ndcg ? poolPoints.format(group.ndcg.ci_lower * 100) + ' 至 ' + poolPoints.format(group.ndcg.ci_upper * 100) : '—' }}
        </td>
      </tr></tbody>
    </table>
    <div class="panel-footnote">差值为分类偏好加权减去视频基线。组内用户等权，配对重采样 {{ number(data.bootstrap_samples) }} 次。此表区间描述各组内部的模型差值，未作多重比较校正。</div>
  </section>
  <section v-if="!loading && !error && contrasts" class="panel ndcg-table-panel candidate-contrasts" aria-label="候选规模组间收益差">
    <div class="panel-heading"><div>
      <h2>候选规模组间收益差</h2>
      <p>每行用候选数较多组的平均 NDCG@10 收益减去较少组的平均收益。正值表示分类偏好加权相对视频基线在较多组提升更大。</p>
    </div></div>
    <table aria-label="候选规模两两比较与同时区间">
      <thead><tr><th scope="col">比较（每人候选数）</th><th scope="col">人数（较多组 / 较少组）</th>
        <th scope="col">收益差（百分点）</th><th scope="col">95% 同时区间（百分点）</th></tr></thead>
      <tbody><tr v-for="row in contrasts.rows" :key="row.larger_group + '/' + row.smaller_group">
        <th scope="row">{{ row.larger_group }} 减 {{ row.smaller_group }}</th>
        <td><small>人数（较多组 / 较少组）</small>{{ row.larger_users }} / {{ row.smaller_users }}</td>
        <td class="estimate"><small>收益差（百分点）</small>{{ gainPoints(row.difference) }}</td>
        <td class="interval"><small>95% 同时区间（百分点）</small>{{ row.ci_lower == null ? '—' : gainPoints(row.ci_lower) + ' 至 ' + gainPoints(row.ci_upper) }}</td>
      </tr></tbody>
    </table>
    <div class="panel-footnote"><template v-if="contrasts.bootstrap_samples">按组内用户重采样 {{ number(contrasts.bootstrap_samples) }} 次，用三项比较的最大绝对估计误差确定共同区间半宽。
      <template v-if="contrastsIncludeZero">三项同时区间均包含零，当前样本不足以确认哪一组的模型收益更高。</template>
    </template><template v-else>至少一组少于两人，无法估计整组比较的同时区间。</template></div>
  </section>
</template>

<style scoped>
.ndcg-table-panel {margin-top:20px}
.cutoff-view {display:inline-flex;margin:12px 16px 0}
.band-total {display:flex;flex-wrap:wrap;gap:4px 16px;margin:0;padding:12px 16px;color:var(--muted);font-size:13px}
.band-total strong {color:var(--text)}
.ndcg-table-panel table {width:100%;margin-top:15px;font-variant-numeric:tabular-nums}
.ndcg-table-panel :is(th,td) {text-align:left;white-space:normal}
.ndcg-table-panel small {display:none}
.ndcg-table-panel .estimate {font-weight:650}
.plot {position:relative;height:13px;width:100%;max-width:230px}
.plot::before {content:"";position:absolute;left:50%;height:100%;border-left:1px dashed var(--muted)}
.plot i {position:absolute;top:50%;background:var(--accent)}
.range {height:2px;transform:translateY(-50%)}
.dot {height:7px;width:7px;border-radius:50%;transform:translate(-50%,-50%)}
@media (max-width:700px) {
  .ndcg-table-panel table,.ndcg-table-panel tbody {display:block;min-width:0}
  .ndcg-table-panel thead {position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
  .ndcg-table-panel tbody tr {display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;padding:12px 16px;border-top:1px solid var(--border)}
  .ndcg-table-panel tbody :is(td,th) {padding:0;height:auto;background:transparent;border:0}
  .ndcg-table-panel tbody th,.ndcg-table-panel .interval {grid-column:1/-1}
  .ndcg-table-panel small {display:block;color:var(--muted);font-weight:400;font-size:12px}
}
</style>
