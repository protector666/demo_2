<script setup>
import { computed, ref } from 'vue'
import { Download } from 'lucide-vue-next'
import { state, selectedDataset, useQuery } from '../../store'
import { useStudyDownload } from '../../composables/useStudyDownload'
import { number } from '../../api'
import { points } from '../../diagnostics'
import { rankingPercent as pct } from '../../experiments'
import { seconds } from '../../cadence'
import { names, outcome, costScale } from '../../budget'
import DataState from '../DataState.vue'
import MissAttribution from './MissAttribution.vue'
import './reliability.css'
import './budget.css'

const endpoint=()=>'/experiments/budget'
const params=()=>({dataset_id:state.dataset,expected_version:selectedDataset.value?.version})
const {data,loading,error,reload}=useQuery(endpoint,params,false)
const {download,exporting,downloadError}=useStudyDownload(endpoint,params,()=>'VK-budget')
const report=computed(()=>data.value?.report)
const audit=ref(true), contrast=ref(0), scope=ref(0)
const scale=computed(()=>costScale(report.value))
const samples=computed(()=>[
  ['全期',report.value.pooled],
  ...report.value.windows.map(w=>[w.weeks.join('–')+' 周',w]),
  ...report.value.bands.map(b=>[b.minimum+(b.maximum?'–'+b.maximum:' 及以上')+' 条',b])
])
const current=computed(()=>samples.value[scope.value][1])
const pair=computed(()=>current.value.comparisons?.[contrast.value])
const costDelta=computed(()=>report.value.costs[pair.value.right].median_ms-report.value.costs[pair.value.left].median_ms)
const main=computed(()=>report.value.pooled.comparisons[0])
const interval=p=>p.interval?'['+p.interval.map(points).join(', ')+']':'未估计'
</script>

<template>
  <div class="reliability">
    <DataState v-if="loading||error" :loading="loading" :error="error" @retry="reload"/>
    <section v-else-if="!report" class="panel review-empty" role="status">
      <h2>暂无匹配的未命中与预算研究</h2>
      <p>{{data?.reason}}</p><button class="btn" @click="reload">重新核验</button>
    </section>
    <section v-else class="panel budget-study">
      <header class="review-tools">
        <div class="review-switch" role="group" aria-label="研究样本">
          <button :aria-pressed="audit" @click="audit=true">原样本 · 未命中归因</button>
          <button :aria-pressed="!audit" @click="audit=false">独立样本 · 预算验证</button>
        </div>
        <button class="btn" :disabled="exporting" @click="download"><Download :size="15"/>{{exporting?'正在核验…':'下载预算报告'}}</button>
      </header>
      <p v-if="downloadError" role="alert">{{downloadError}}</p>
      <MissAttribution v-if="audit" :audit="report.attribution"/>
      <template v-else>
        <h2>{{outcome(report.decision)}}</h2>
        <p>全期 {{number(report.pooled.users)}} 人。相比约束热度，按需调用、只训练一次的 NDCG@10 变化为 {{points(main.delta)}} 个百分点。<br>95% 区间 {{interval(main)}}，预设要求下限超过 {{points(report.plan.minimum_gain)}} 个百分点。</p>
        <div class="budget-list" role="table" aria-label="独立样本全期策略及预算">
          <div role="row" class="budget-row budget-label">
            <span v-for="label in ['调用 · 训练','BPR 调用','三批累计 · 上限 '+report.plan.limits.budget_ms/1000+' 秒','耗时','NDCG@10','Recall@10','资格']" :key="label" role="columnheader">{{label}}</span>
          </div>
          <div v-for="(c,k) in report.costs" :key="k" class="budget-row" role="row"
            :class="{chosen:pair&&[pair.left,pair.right].includes(k),over:!report.gates[k].checks.budget}">
            <b role="rowheader">{{names[k]}}</b><span role="cell">{{number(c.calls)}}</span>
            <div class="budget-meter" role="cell" :aria-label="report.gates[k].checks.budget?'预算内':'超过预算'"><i :style="{width:scale.width(c.median_ms)}"/><b :style="{left:scale.marker}"/></div>
            <span role="cell">{{seconds(c.median_ms)}} 秒</span>
            <span role="cell">{{pct(report.pooled.arms[k].ndcg)}}</span>
            <span role="cell">{{pct(report.pooled.arms[k].recall)}}</span>
            <strong role="cell">{{report.gates[k].eligible?'通过':report.gates[k].checks.budget?'分布未过':'超预算'}}</strong>
          </div>
        </div>
        <p>每批 {{number(report.sample.warm)}} 人。按需仅对初始正反馈视频至少 {{report.plan.minimum_history}} 条的人调用 BPR，其余走热度。各策略共用分配规则，其他人的选择也会影响剩余名额。</p>
        <div class="review-head">
          <label class="review-choices">基准 → 对照
            <select v-model="contrast" aria-label="预算策略对照">
              <option v-for="(p,i) in report.pooled.comparisons" :key="i" :value="i">{{names[p.left]}} → {{names[p.right]}}</option>
            </select>
          </label>
          <label class="review-choices">全期、周次或历史正反馈数
            <select v-model="scope" aria-label="评分范围">
              <option v-for="([label],i) in samples" :key="i" :value="i">{{label}}</option>
            </select>
          </label>
        </div>
        <div v-if="pair" class="budget-reading" aria-live="polite">
          <div>
            <h3>{{!scope&&!contrast?'预设主比较':'探索性比较'}} · {{number(current.users)}} 人</h3>
            <p>三批累计{{costDelta>0?'多用':'节省'}} {{seconds(Math.abs(costDelta))}} 秒。切换评分范围不改变耗时。</p>
            <p>提高 {{pair.gained}} 人，下降 {{pair.lost}} 人，持平 {{number(pair.tied)}} 人。其中 {{number(pair.both_missed)}} 人均未命中。</p>
          </div>
          <div><strong>{{points(pair.delta)}}</strong> 个百分点<p>NDCG@10 对照减基准 · 95% 区间 {{interval(pair)}}</p></div>
        </div>
        <p v-else role="status">此组没有评分用户。</p>
        <details class="review-notes">
          <summary>核对三轮计时、分布下限与旧模型的可用范围</summary>
          <div class="table-scroll">
            <table aria-label="计时与出榜约束复核">
              <thead><tr><th>策略</th><th>三轮累计（秒）</th><th>集中度 ≤60%</th><th>覆盖 ≥0.5%</th><th>榜间 ≥50%</th><th>作者 ≥95%</th></tr></thead>
              <tbody>
                <tr v-for="({worst},k) in report.gates" :key="k">
                  <th scope="row">{{names[k]}}</th><td>{{report.costs[k].passes_ms.map(seconds).join(' / ')}}</td>
                  <td v-for="m in ['top_share','coverage','diversity','author_ratio']" :key="m">{{pct(worst[m])}}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <p>集中度为出现最多的十条视频占全部推荐位的比例。覆盖按当前目录去重，榜间差异按两人榜单平均重叠比例的补数计算，作者多样性按每榜不同作者占比计算。逐项取三窗三种子最差值。</p>
          <p>热度每窗更新。仅首窗训练的 BPR 只能给首窗目录打分，每次过滤最新已见视频。计时固定种子 42、单线程，含全样本拟合和实际调用，不含读盘和评分。取三轮中位数。</p>
          <p>按用户合并有效窗和种子，保留目录外目标，配对重抽 5,000 次。样本与前期用户无重叠，周次曾使用。未改变线上或默认策略。</p>
          <p>报告 SHA-256 · {{data.sha256}}</p>
        </details>
      </template>
    </section>
  </div>
</template>
