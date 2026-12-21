<script setup>
import { computed, ref } from 'vue'
import { ArrowDownToLine, CircleCheck, Circle, Info } from 'lucide-vue-next'
import { selectedDataset, useQuery } from '../../store'
import { number, percent } from '../../api'
import { rankingPercent } from '../../experiments'
import { policyNames, bands, selectCell, composition, points, intervalVerdict } from '../../exploration'
import DataState from '../DataState.vue'
import ExplorationEvidence from './ExplorationEvidence.vue'

const {data, loading, error, reload} = useQuery('/exploration-study',()=>({
  dataset_id:'shortvideo', expected_version:selectedDataset.value?.version,
}),false)
const index = ref(2)
const budget = ref(100)
const seed = ref(42)
const policy = ref('balanced')
const period = computed(()=>data.value?.windows?.[index.value])
const cell = computed(()=>period.value && selectCell(period.value,budget.value,seed.value))
const selected = computed(()=>cell.value?.models[policy.value])
const difference = computed(()=>selected.value?.paired.ndcg)
function save() {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data.value,null,2)],{type:'application/json'}))
  const link = document.createElement('a')
  link.href = url
  link.download = 'PulseLens-exploration-'+data.value.fingerprint.slice(0,12)+'.json'
  link.click()
  setTimeout(()=>URL.revokeObjectURL(url),1000)
}
function mixTitle(row) {
  return composition(row,'slots').map(b=>b.label+' '+number(b.count)+' 位次，'+percent(b.share)).join('。')
}
</script>

<template>
  <DataState v-if="loading||error||!data" :loading="loading" :error="error" @retry="reload"/>
  <section v-else-if="!data.available" class="panel empty-state" role="status">
    <Info :size="24"/><h3>当前样本暂不能进行滚动评估</h3><p>{{data.reason}}</p>
  </section>
  <div v-else-if="cell" class="exploration">
    <section class="panel distribution" aria-label="探索策略对照">
      <header>
        <div><h2>推荐位置如何分配？</h2>
          <p>每天零点冻结候选目录，比较五种 Top 10 策略。选择方案查看与热门基线的差异。</p>
        </div>
        <button class="btn" @click="save" title="下载所有窗口、样本规模、种子与协议"><ArrowDownToLine :size="16"/>导出全部结果</button>
      </header>
      <div class="conditions">
        <div role="group" aria-label="测试日期" class="segmented">
          <button v-for="(day,i) in data.windows" :key="day.date" :class="{active:i===index}" :aria-pressed="i===index"
            :title="day.date" @click="index=i">{{day.date.slice(5)}}</button>
        </div>
        <label>训练反馈样本
          <select v-model.number="budget" aria-label="训练反馈样本">
            <option v-for="n in data.rules.budgets" :key="n" :value="n">{{n}}%</option>
          </select>
        </label>
        <label>种子
          <select v-model.number="seed" aria-label="实验种子">
            <option v-for="n in data.rules.seeds" :key="n" :value="n">{{n}}</option>
          </select>
        </label>
        <span role="status">{{period.date}} · {{number(period.users)}} 位评估用户 · {{number(period.flow.eligible)}} 个目标</span>
      </div>
      <p v-if="!period.users" class="inline-empty" role="status">这一天没有可评估目标。请切换日期，或在下方核对目标排除原因。</p>
      <template v-else>
        <div class="table-scroll" tabindex="0" role="region" aria-label="推荐位置和效果指标">
          <table class="outcome-table">
            <thead><tr>
              <th>排序方案</th>
              <th><div class="legend"><span v-for="(label,key) in bands" :key="key"><i :class="key"/>{{label}}</span></div></th>
              <th class="numeric">NDCG@10</th><th class="numeric">Recall@10</th>
              <th class="numeric">目录覆盖率</th><th class="numeric">类别多样性</th><th class="numeric" title="榜单视频的平均训练曝光次数">平均热度</th>
            </tr></thead>
            <tbody><tr v-for="(name,key) in policyNames" :key="key" :class="{picked:policy===key}">
              <td>
                <button v-if="key!=='popular'" class="choice" :aria-pressed="policy===key" @click="policy=key">
                  <CircleCheck v-if="policy===key" :size="16"/><Circle v-else :size="16"/>{{name}}
                </button>
                <b v-else class="base-label">{{name}}</b>
              </td>
              <td>
                <div class="stack" role="img" :aria-label="mixTitle(cell.models[key])" :title="mixTitle(cell.models[key])">
                  <i v-for="b in composition(cell.models[key],'slots')" :key="b.key" :class="b.key" :style="{width:b.share*100+'%'}"/>
                </div>
                <small>{{composition(cell.models[key],'slots').map(b=>percent(b.share)).join(' / ')}}</small>
              </td>
              <td v-for="metric in ['ndcg','recall','coverage','diversity']" :key="metric" class="numeric">
                {{rankingPercent(cell.models[key][metric])}}
              </td>
              <td class="numeric">{{number(cell.models[key].mean_exposures)}}</td>
            </tr></tbody>
          </table>
        </div>
        <div class="contrast" aria-live="polite">
          <span>{{policyNames[policy]}} 相对热门基线</span>
          <span>NDCG@10 <b>{{points(difference.delta)}}</b> 个百分点</span>
          <span v-if="difference.ci95">95% 配对区间 [{{difference.ci95.map(points).join(', ')}}]</span>
          <strong>{{intervalVerdict(difference.ci95)}}</strong>
        </div>
      </template>
    </section>
    <ExplorationEvidence :report="data" :period="period" :cell="cell" :policy="policy"
      @choose="budget=$event.budget;seed=$event.seed"/>
  </div>
</template>

<style scoped>
.exploration {--head:var(--chart-1);--tail:var(--chart-2);--fresh:var(--chart-3);font-variant-numeric:tabular-nums}
.distribution {overflow:hidden}
header,.conditions,.legend,.legend span,.choice,.contrast,label {display:flex;align-items:center;gap:8px}
header,.conditions,.contrast {padding:16px var(--panel-pad);flex-wrap:wrap;gap:12px 20px}
header {justify-content:space-between;padding-top:var(--panel-pad)}
h2 {font-size:19px}
p {color:var(--muted);margin:4px 0 0;font-size:13px}
.conditions {padding-top:0;font-size:13px;color:var(--muted)}
.conditions>span {margin-left:auto}
select {color:var(--text);background:var(--surface);padding:7px 9px;border:1px solid var(--border);border-radius:var(--field-radius)}
.outcome-table {min-width:725px;white-space:nowrap}
.exploration .outcome-table :is(th,td) {padding:10px clamp(8px,1vw,16px);height:46px}
.exploration .outcome-table :is(th,td):first-child {padding-left:var(--panel-pad);width:17%}
.exploration .outcome-table :is(th,td):last-child {padding-right:var(--panel-pad)}
.outcome-table td:nth-child(2) {width:26%}
.base-label {padding-left:24px}
.choice {border:none;background:none;padding:4px 0;min-height:33px;color:var(--text);font-size:13px}
.choice svg {color:var(--muted)}
.exploration .outcome-table tr.picked,.choice:hover,.choice[aria-pressed=true],.choice[aria-pressed=true] svg {color:var(--accent);font-weight:600}
.exploration .outcome-table tr.picked {background:var(--accent-soft);box-shadow:inset 3px 0 var(--accent)}
.head {background:var(--head)}
.tail {background:var(--tail)}
.fresh {background:var(--fresh)}
.legend {gap:14px}
.legend span {gap:6px}
.legend i {width:9px;height:9px;border-radius:2px}
.stack {display:flex;border-radius:3px;overflow:hidden;height:10px}
.stack i+i {box-shadow:inset 2px 0 var(--surface)}
.stack+small {display:block;font-size:12px;color:var(--muted);margin-top:3px}
.contrast {font-size:13px;color:var(--muted)}
.contrast span:first-child {color:var(--text);font-weight:600}
.contrast b {font-size:16px;color:var(--text)}
.contrast strong {color:var(--text);margin-left:auto}
@media(max-width:1250px){.conditions>span {margin-left:0}.conditions {gap:10px 14px}}
@media(max-width:1100px) {
  .exploration .outcome-table :is(th,td) {padding-inline:6px}
  .exploration .outcome-table :is(th,td):first-child {padding-left:11px}
  .exploration .outcome-table :is(th,td):last-child {padding-right:11px}
  .outcome-table td:nth-child(2) {width:22%}
  .choice {font-size:12px;gap:5px}
  .stack+small {font-size:11.5px}
}
</style>
