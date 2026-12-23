<script setup>
import { computed, ref } from 'vue'
import { Download } from 'lucide-vue-next'
import { state, selectedDataset, useQuery } from '../../store'
import { useStudyDownload } from '../../composables/useStudyDownload'
import { number } from '../../api'
import { points } from '../../diagnostics'
import { rankingPercent as pct } from '../../experiments'
import { seconds } from '../../cadence'
import { policies, headline, breakdown, criteria } from '../../fusion'
import DataState from '../DataState.vue'
import './reliability.css'
import './fusion.css'

const endpoint=()=>'/experiments/fusion'
const params=()=>({dataset_id:state.dataset,expected_version:selectedDataset.value?.version})
const {data,loading,error,reload}=useQuery(endpoint,params,false)
const {download,exporting,downloadError}=useStudyDownload(endpoint,params,()=>'VK-fusion')
const report=computed(()=>data.value?.report)
const windows=ref(false), contrast=ref(0), batch=ref(0), seed=ref(42)
const chart=computed(()=>breakdown(report.value,windows.value,contrast.value))
const primary=computed(()=>report.value.pooled.comparisons[0])
const pair=computed(()=>report.value.pooled.comparisons[contrast.value])
const current=computed(()=>report.value.windows[batch.value])
const exposure=computed(()=>current.value.exposure[seed.value])
const metrics=computed(()=>criteria(report.value.plan.limits))
const share=n=>(n*100).toFixed(2)+'%'
const cost=k=>seconds(report.value.costs[k].median_ms)+' 秒'
</script>

<template>
  <div class="reliability">
    <DataState v-if="loading||error" :loading="loading" :error="error" @retry="reload"/>
    <section v-else-if="!report" class="panel review-empty" role="status">
      <h2>暂无匹配的热度融合研究</h2>
      <p>{{data?.reason}}</p><button class="btn" @click="reload">重新核验</button>
    </section>
    <section v-else class="panel fusion-study">
      <header class="review-head">
        <h2>限制热门视频曝光后，个性化还有收益吗？</h2>
        <button class="btn" :disabled="exporting" @click="download"><Download :size="15"/>{{exporting?'正在核验…':'下载融合报告'}}</button>
      </header>
      <p v-if="downloadError" role="alert">{{downloadError}}</p>
      <div class="review-verdict">
        <div class="review-delta"><strong>{{points(primary.delta)}}</strong> 个百分点<p>NDCG@10 · 主比较</p></div>
        <div class="review-reading">
          <h3>{{headline(report.decision)}}</h3>
          <p>约束融合减约束热度 · {{number(report.pooled.users)}} 人配对</p>
          <p>95% 区间 {{primary.interval?'['+primary.interval.map(points).join(', ')+']':'未估计'}} · 仅作离线判断</p>
        </div>
        <div class="review-rule">
          <b>同一预算 · 三批累计</b>
          <p>约束热度 {{cost('safe_heat')}}<br>约束融合 {{cost('safe_blend')}}</p>
        </div>
      </div>
      <div class="review-head">
        <div class="review-switch" role="group" aria-label="拆分收益">
          <button :aria-pressed="!windows" @click="windows=false">按历史兴趣量</button>
          <button :aria-pressed="windows" @click="windows=true">按预测周次</button>
        </div>
        <label class="review-choices">基准 → 对照
          <select v-model="contrast" aria-label="融合策略对照">
            <option v-for="(p,i) in report.pooled.comparisons" :value="i" :key="i">{{policies[p.left]}} → {{policies[p.right]}}</option>
          </select>
        </label>
      </div>
      <div class="review-forest fusion-plot" aria-live="polite">
        <div class="review-row fusion-row fusion-label">
          <span>{{windows?'预测窗口':'正反馈视频'}}</span><span>评分 / 出榜</span>
          <div class="review-scale"><span>−{{(chart.bound*100).toFixed(1)}}</span><span>0</span><span>+{{(chart.bound*100).toFixed(1)}}</span></div>
          <span>差值</span><span>95% 区间</span><span>提高 / 下降 / 持平</span>
        </div>
        <div v-for="(r,i) in chart.rows" :key="r.label" class="review-row fusion-row" :class="{pooled:!i,negative:r.pair?.delta<0,uncertain:r.uncertain}">
          <b>{{r.label}}</b><span>{{number(r.users)}} / {{number(r.warm)}}</span>
          <template v-if="r.pair">
            <div class="review-track" aria-hidden="true"><i v-if="r.line" :style="r.line"/><b :style="{left:r.dot}"/></div>
            <strong>{{points(r.pair.delta)}}</strong>
            <span>{{r.pair.interval?r.pair.interval.map(points).join(' ~ '):'未估计'}}</span>
            <span>{{r.pair.gained}} / {{r.pair.lost}} / {{number(r.pair.tied)}}<small>均未命中 {{number(r.pair.both_missed)}}</small></span>
          </template>
          <span v-else>无评分用户</span>
        </div>
      </div>
      <p>{{contrast?'探索性对照':'仅全期为主比较'}} · 对照减基准，单位为 NDCG@10 百分点。灰线表示区间含零。持平中另列两边所有榜单均未命中的人数（事后复核）。{{windows?'同一人可进入多窗。':'按第 00–12 周不同正反馈视频数分组，组间差异未经检验。'}}</p>

      <h3 class="fusion-title">哪些策略同时满足约束？</h3>
      <div class="table-scroll">
        <table class="fusion-grid" aria-label="全期得分和固定门槛">
          <thead><tr><th>全期策略</th><th>NDCG@10</th><th>Recall@10</th>
            <th v-for="[m,label,limit] in metrics" :key="m">{{label}}<small>{{limit}}</small></th>
          </tr></thead>
          <tbody>
            <tr v-for="(g,k) in report.gates" :key="k" :class="{chosen:[pair.left,pair.right].includes(k)}">
              <th scope="row">{{policies[k]}} <small v-if="g.eligible">通过</small></th>
              <td>{{pct(report.pooled.arms[k].ndcg)}}</td><td>{{pct(report.pooled.arms[k].recall)}}</td>
              <td v-for="[m] in metrics" :key="m" :class="{fail:!g.checks[m]}"><span v-if="!g.checks[m]" aria-label="未通过">× </span>{{m==='budget'?cost(k):share(g.worst[m])}}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p>底色标出当前对照双方，× 表示未通过。每窗为 {{number(report.sample.warm)}} 人各排 10 条，四项分布指标分别取三窗、三种子的最差值。耗时为单线程三轮累计值的中位数。</p>
      <details class="review-notes">
        <summary>复核单窗出榜、各轮成本与计算口径</summary>
        <div class="review-choices">
          <select v-model="batch" aria-label="出榜窗口"><option v-for="(w,i) in report.windows" :key="i" :value="i">{{w.weeks.join('–')}} 周</option></select>
          <select v-model="seed" aria-label="出榜种子"><option v-for="s in report.plan.seeds" :key="s" :value="s">种子 {{s}}</option></select>
          <span>候选目录 {{number(current.candidates)}} 条 · 评分目标 {{number(current.flow.targets)}} 条</span>
        </div>
        <div class="table-scroll">
          <table aria-label="单窗出榜复核">
            <thead><tr><th>策略</th><th>不同视频</th><th v-for="m in metrics.slice(0,-1)" :key="m[0]">{{m[1]}}</th><th>三轮全期耗时（秒）</th></tr></thead>
            <tbody><tr v-for="(r,k) in exposure" :key="k">
              <th scope="row">{{policies[k]}}</th><td>{{number(r.distinct)}}</td>
              <td v-for="[m] in metrics.slice(0,-1)" :key="m">{{share(r[m])}}</td>
              <td>{{report.costs[k].passes_ms.map(seconds).join(' / ')}}</td>
            </tr></tbody>
          </table>
        </div>
        <p>集中度为最常推荐的十条视频占全部位置的比例。覆盖率按当窗目录去重。榜间差异为 1 减任意两人榜单的平均重叠比例。作者多样性为每榜不同作者占比的均值。</p>
        <p>两路各取未看过的前 200 条，按近期两周热度 60% 和 BPR 40% 加权倒数名次，分母为 20 加名次。约束版每条视频最多推荐给 45% 的人，同榜作者去重，末位按用户散列轮转。</p>
        <p>先按人合并有未看正反馈的窗口，含目录外目标，再对用户等权平均。区间按用户配对重抽 5,000 次。计时固定种子 42，含所需训练和出榜，不含读盘和评分。未设最小有意义收益，不据此替换默认模型。</p>
        <p>报告 SHA-256 · {{data.sha256}}</p>
      </details>
    </section>
  </div>
</template>
