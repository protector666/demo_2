<script setup>
import { computed, ref } from 'vue'
import { Download } from 'lucide-vue-next'
import { number } from '../api'
import { percentagePoints, rankingPercent } from '../experiments'
import { useQuery } from '../store'
import DataState from './DataState.vue'

const props = defineProps({version:{type:String,required:true}})
const path = computed(()=>`/research/kuairand/${props.version}/history`)
const {data,loading,error,reload} = useQuery(()=>path.value,()=>({}),false)
const metrics = {ndcg:'NDCG@10',recall:'Recall@10'}
const metric = ref('ndcg')
const rows = computed(()=>(data.value?.groups || []).map(group=>({...group, value:group.metrics[metric.value]})))
const extent = computed(()=>Math.max(0.001, ...rows.value.filter(row=>row.value).flatMap(({value})=>
  [Math.abs(value.ci_lower),Math.abs(value.ci_upper),Math.abs(value.difference)]))*1.08)
function position(value){return 50+50*value/extent.value}
const changeMetrics = {mean_difference:'组内均差', positive_contribution:'正贡献', negative_contribution:'负贡献', net_contribution:'净贡献'}
const points = new Intl.NumberFormat('zh-CN', {signDisplay:'always', minimumFractionDigits:3, maximumFractionDigits:3})
const contrast = computed(() => data.value?.entry_components?.paired_contrast)
</script>

<template>
  <section class="panel history-panel diagnostic-table" aria-label="快手训练历史分组诊断">
    <div class="panel-heading table-heading">
      <div>
        <h2>训练历史分组诊断</h2>
        <p>按切点前常规推荐中曝光过的不同视频数分组，比较两条基线。</p>
      </div>
      <a v-if="data" class="btn" :href="`/api${path}.csv`"><Download :size="15"/>导出逐用户 CSV</a>
    </div>
    <DataState v-if="loading||error" :loading="loading" :error="error" @retry="reload"/>
    <template v-else-if="data">
      <div class="history-controls">
        <span>{{ number(data.users) }} 位配对用户</span>
        <div class="segmented" role="group" aria-label="分组诊断指标">
          <button v-for="(label,key) in metrics" :key="key" type="button" :class="{active:metric===key}"
                  :aria-pressed="metric===key" @click="metric=key">{{ label }}</button>
        </div>
      </div>
      <div class="table-scroll">
        <table role="table" :aria-label="`${metrics[metric]} 训练历史分组结果`">
          <thead role="rowgroup"><tr role="row"><th scope="col">训练期不同视频</th><th scope="col" class="numeric">用户</th><th scope="col" class="numeric">候选</th><th scope="col" class="numeric">目标</th><th scope="col" class="numeric">视频基线</th><th scope="col" class="numeric">分类偏好</th><th scope="col" class="numeric">差值与 95% 配对区间</th></tr></thead>
          <tbody role="rowgroup">
            <tr v-for="row in rows" :key="row.id" role="row">
              <th scope="row" role="rowheader">{{ row.label }}</th>
              <td class="numeric" role="cell"><small class="mobile-label" aria-hidden="true">用户</small>{{ number(row.users) }}</td>
              <td class="numeric" role="cell"><small class="mobile-label" aria-hidden="true">候选</small>{{ number(row.candidates) }}</td>
              <td class="numeric" role="cell"><small class="mobile-label" aria-hidden="true">目标</small>{{ number(row.targets) }}</td>
              <td class="numeric" role="cell"><small class="mobile-label" aria-hidden="true">视频基线</small>{{ rankingPercent(row.value?.item_rate) }}</td>
              <td class="numeric" role="cell"><small class="mobile-label" aria-hidden="true">分类偏好</small>{{ rankingPercent(row.value?.category_affinity) }}</td>
              <td v-if="row.value" class="numeric history-ci" role="cell">
                <small class="mobile-label" aria-hidden="true">差值与 95% 配对区间</small>
                <strong>{{ percentagePoints(row.value.difference) }}</strong>
                <div class="interval-track" aria-hidden="true">
                  <i class="interval-line" :style="{left:position(row.value.ci_lower)+'%',width:position(row.value.ci_upper)-position(row.value.ci_lower)+'%'}"/>
                  <i class="interval-marker" :style="{left:position(row.value.difference)+'%'}"/>
                </div>
                <small class="cell-subtitle">{{ percentagePoints(row.value.ci_lower) }} 至 {{ percentagePoints(row.value.ci_upper) }}</small>
              </td>
              <td v-else class="numeric history-ci" role="cell"><small class="mobile-label" aria-hidden="true">差值与 95% 配对区间</small>—</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="panel-footnote">差值为分类偏好分数减视频基线分数，竖线表示零。各组区间按用户配对重采样，用于探索分组差异。</div>
    </template>
  </section>
  <section v-if="!loading && !error && data?.ranking_changes" class="panel ranking-changes diagnostic-table" aria-label="Top 10 榜单变化与收益">
    <div class="panel-heading"><div>
      <h2>Top 10 榜单变化与收益</h2>
      <p>逐用户比较视频基线与本人分类偏好模型的前十视频及顺序。有新视频进入的一组也可能伴随名次变化。</p>
    </div></div>
    <div class="table-scroll">
      <table role="table" aria-label="三类榜单变化及其对总体 NDCG@10 的贡献">
        <thead role="rowgroup"><tr role="row"><th scope="col">榜单变化</th><th scope="col" class="numeric">用户数</th>
          <th scope="col" class="numeric">提高 / 下降 / 持平</th>
          <th v-for="(label,key) in changeMetrics" :key="key" scope="col" class="numeric">{{ label }}</th>
        </tr></thead>
        <tbody role="rowgroup"><tr v-for="row in data.ranking_changes" :key="row.change_type" role="row" :class="{'change-total':row.change_type === 'total'}">
          <th scope="row" role="rowheader">{{ row.label }}</th>
          <td class="numeric" role="cell"><small class="mobile-label" aria-hidden="true">用户数</small>{{ row.users }}</td>
          <td class="numeric directions" role="cell"><small class="mobile-label" aria-hidden="true">提高 / 下降 / 持平</small>{{ row.improved }} / {{ row.declined }} / {{ row.tied }}</td>
          <td v-for="(label,key) in changeMetrics" :key="key" class="numeric" role="cell">
            <small class="mobile-label" aria-hidden="true">{{ label }}</small>{{ row[key] == null ? '—' : points.format(row[key] * 100) }}
          </td>
        </tr></tbody>
      </table>
    </div>
    <div class="panel-footnote">差值与贡献均为百分点。组内均差按该组人数计算。正、负贡献分别为组内正、负差值之和除以全体 {{ number(data.users) }} 人。三组净贡献相加还原总体差值。</div>
  </section>
  <section v-if="!loading && !error && data?.entry_components" class="panel diagnostic-table entry-components" aria-label="新视频入榜后的得分变化">
    <div class="panel-heading"><div>
      <h2>新视频入榜后的得分变化</h2>
      <p>{{ number(data.entry_components.group_users) }} 位用户的前十名有新视频进入。每人按自己的理想前十得分归一化，新入榜命中按新名次计入，移出命中按原名次扣除，保留命中计入新旧名次得分之差。</p>
    </div></div>
    <div class="table-scroll">
      <table role="table" aria-label="新视频入榜用户的 NDCG@10 差值分解">
        <thead role="rowgroup"><tr role="row"><th scope="col">贡献来源</th><th scope="col" class="numeric">组内人均（百分点）</th><th scope="col" class="numeric">对全体的贡献（百分点）</th></tr></thead>
        <tbody role="rowgroup"><tr v-for="row in data.entry_components.rows" :key="row.component" role="row" :class="{'change-total':row.component === 'total'}">
          <th scope="row" role="rowheader">{{ row.label }}</th>
          <td class="numeric" role="cell"><small class="mobile-label" aria-hidden="true">组内人均</small>{{ row.group_mean == null ? '—' : points.format(100 * row.group_mean) }}</td>
          <td class="numeric" role="cell"><small class="mobile-label" aria-hidden="true">对全体的贡献</small>{{ points.format(100 * row.cohort_contribution) }}</td>
        </tr></tbody>
      </table>
    </div>
    <div class="panel-footnote">组内人均按该组人数计算，对全体的贡献按全部 {{ number(data.users) }} 人计算。合计对应上一表「有新视频进入」一行。单位为百分点。</div>
    <div v-if="contrast" class="panel-footnote entry-contrast">
      <h3>保留视频的名次贡献与换入换出净贡献相比</h3>
      <p>保留名次贡献减去换入换出净贡献，组内人均差为 {{ percentagePoints(contrast.difference) }}，95% 配对区间为
        <template v-if="contrast.ci_lower != null">{{ points.format(contrast.ci_lower * 100) }} 至 {{ points.format(contrast.ci_upper * 100) }} 个百分点。</template>
        <template v-else>—。</template>
        <template v-if="contrast.ci_lower != null && contrast.ci_lower <= 0 && contrast.ci_upper >= 0">区间包含零，当前样本不足以确认哪种贡献更大。</template>
      </p>
      <p>以用户为单位有放回抽样，每次同时保留其三项得分。重采样 {{ number(contrast.bootstrap_samples) }} 次，种子 {{ contrast.seed }}。少于两人时区间留空。</p>
    </div>
  </section>
</template>

<style scoped>
.diagnostic-table {margin-top:20px}
.diagnostic-table tbody th {color:var(--text);font-weight:600;white-space:nowrap}
.change-total {font-weight:650}
.entry-contrast h3 {font-size:1rem;color:var(--text);margin:0 0 6px}
.entry-contrast p {margin:4px 0}
.history-controls {display:flex;justify-content:space-between;align-items:center;color:var(--muted);padding:0 22px 14px;gap:8px}
.history-ci {min-width:190px}
.interval-track {position:relative;width:100%;height:14px;margin:4px 0}
.interval-track::before {content:"";position:absolute;left:50%;top:0;bottom:0;border-left:1px dashed var(--muted)}
.interval-line,.interval-marker {position:absolute;background:var(--accent);top:50%;border-radius:4px}
.interval-line {height:2px;transform:translateY(-50%)}
.interval-marker {width:7px;height:7px;transform:translate(-50%,-50%)}
.mobile-label {display:none}
@media(max-width:600px) {
  .history-panel .table-heading {flex-wrap:wrap}
  .history-controls {padding-inline:17px}
  .diagnostic-table .table-scroll {overflow:visible}
  .diagnostic-table table,.diagnostic-table tbody {display:block;width:100%}
  .diagnostic-table thead {position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
  .diagnostic-table tbody tr {display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;padding:14px 17px;border-top:1px solid var(--border)}
  .diagnostic-table tbody :is(td,th) {height:auto;padding:0;border:0;background:transparent;text-align:left}
  .diagnostic-table tbody th,.history-ci {grid-column:1/-1}
  .ranking-changes .directions {grid-column:span 2}
  .mobile-label {display:block;color:var(--muted);font-size:12px}
}
</style>
