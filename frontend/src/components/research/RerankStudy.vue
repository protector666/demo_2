<script setup>
import { computed, ref } from 'vue'
import { Download } from 'lucide-vue-next'
import { state, selectedDataset, useQuery } from '../../store'
import { useStudyDownload } from '../../composables/useStudyDownload'
import { number } from '../../api'
import { points } from '../../diagnostics'
import { rankingPercent as pct } from '../../experiments'
import { seconds, signed } from '../../cadence'
import { names, intervals, changes } from '../../rerank'
import DataState from '../DataState.vue'
import './reliability.css'
import './rerank.css'

const endpoint=()=>'/experiments/rerank'
const params=()=>({dataset_id:state.dataset,expected_version:selectedDataset.value?.version})
const {data,loading,error,reload}=useQuery(endpoint,params,false)
const {download,exporting,downloadError}=useStudyDownload(endpoint,params,()=>'VK-rerank')
const report=computed(()=>data.value?.report)
const mode=ref(0), period=ref(0), contrast=ref(0)
const rows=computed(()=>intervals(report.value,contrast.value))
const current=computed(()=>rows.value[period.value])
const pair=computed(()=>current.value.pair)
const balance=computed(()=>changes(report.value,contrast.value,period.value))
const moves=computed(()=>balance.value.moves)
const policies=computed(()=>[pair.value.left,pair.value.right])
const phases={common:'公共准备与索引',retrieve:'检索融合',rerank:'前移',allocate:'分配'}
</script>

<template>
  <div class="reliability">
    <DataState v-if="loading||error" :loading="loading" :error="error" @retry="reload"/>
    <section v-else-if="!report" class="panel review-empty" role="status">
      <h2>暂无匹配的个性化重排研究</h2>
      <p>{{data?.reason}}</p><button class="btn" @click="reload">重新核验</button>
    </section>
    <section v-else class="panel rerank-study">
      <header class="review-tools">
        <div class="review-switch" role="group" aria-label="重排研究">
          <button v-for="(label,i) in ['收益与退化','新增与挤出','预算与分布']" :key="i"
            :aria-pressed="mode===i" @click="mode=i">{{label}}</button>
        </div>
        <button class="btn" :disabled="exporting" @click="download"><Download :size="15"/>{{exporting?'正在核验…':'下载重排报告'}}</button>
      </header>
      <p v-if="downloadError" role="alert">{{downloadError}}</p>
      <template v-if="mode!==2">
        <div class="review-head">
          <h2>{{mode?'多命中的视频，挤出了多少原有命中？':'换到首位，前十的排序有改善吗？'}}</h2>
          <label class="review-choices">策略对照
            <select v-model="contrast" aria-label="重排策略对照">
              <option v-for="(p,i) in report.pooled.comparisons" :key="i" :value="i">{{names[p.left]}} → {{names[p.right]}}</option>
            </select>
          </label>
        </div>
        <p v-if="contrast===0">预设主比较 · 共现名额保持 20%，每五个位置中的共现优先位由第四移到第一。全期收益{{report.decision.supported?'达标':'未达标'}}，{{report.decision.stable?'三窗均通过退化检查':'跨窗稳定性证据不足'}}。</p>
        <p v-else-if="moves">探索性对照 · 固定前 200 候选。从第 11–50 位选一个新增目录视频移至第三位，优先熟悉作者，再按原名次选择。</p>
        <p v-else>探索性对照 · {{contrast===3?'首位不变，共现优先名额从 20% 增至 40%。':'两项设置同时变化，无法单独归因。'}}不据此更换默认策略。</p>
        <div class="rerank-plot" role="group" aria-label="选择评分窗口">
          <div class="rerank-line rerank-label"><span>窗口</span><span>评分人数</span><span>基准</span><span>对照</span><span>差值</span><span>下降　←　0　→　提高</span><span>95% 区间</span></div>
          <button v-for="(r,i) in rows" :key="i" class="rerank-line" :class="{down:r.pair.ndcg.delta<0}"
            :aria-pressed="period===i" @click="period=i">
            <b>{{r.name}}</b><span>{{number(r.users)}}</span>
            <span v-for="k in policies" :key="k">{{pct(r.arms[k].ndcg)}}</span>
            <strong>{{points(r.pair.ndcg.delta)}}</strong>
            <span class="review-track" aria-hidden="true">
              <i v-if="r.width!==null" :style="{left:r.start+'%',width:r.width+'%'}"/><b :style="{left:r.mid+'%'}"/>
            </span>
            <span>{{r.pair.ndcg.interval?'['+r.pair.ndcg.interval.map(points).join(', ')+']':'未估计'}}</span>
          </button>
        </div>
        <p>选择一行查看明细。NDCG@10 差值为对照减基准，单位为百分点。各行共用同一刻度。</p>
        <section class="rerank-detail" aria-live="polite">
          <template v-if="!mode">
            <h3>{{current.name}} · 提高 {{pair.ndcg.gained}} 人，持平 {{number(pair.ndcg.tied)}} 人，下降 {{pair.ndcg.lost}} 人</h3>
            <div class="rerank-metrics">
              <div v-for="(label,m) in {recall200:'前 200 召回率',recall:'前十召回率'}" :key="m">
                <span>{{label}}</span>
                <b>{{pct(current.arms[pair.left][m])}} → {{pct(current.arms[pair.right][m])}}</b>
              </div>
              <div><span>下降用户的命中次数</span>
                <b>减少 {{pair.regressions.fewer}} · 不变 {{pair.regressions.same}} · 增加 {{pair.regressions.more}}</b>
              </div>
            </div>
            <p>次数相同也可能因命中位置靠后而失分。全期按每人有效窗口平均后等权比较，命中次数按人跨窗加总。</p>
          </template>
          <template v-else>
            <h3>{{current.name}} · 前十净变化 {{signed(balance.net)}} 次</h3>
            <div class="rerank-ledger">
              <div><span>目标来源</span><span>共同命中</span><span>仅基准</span><span>仅对照</span><span>净变化</span></div>
              <div v-for="r in balance.parts" :key="r.label"><b>{{r.label}}</b><span>{{r.kept}}</span><span>{{r.lost}}</span><span>{{r.gained}}</span><strong :class="{down:r.net<0}">{{signed(r.net)}}</strong></div>
            </div>
            <p v-if="moves" class="rerank-moves">共前移 {{number(moves.moved)}} 次。原第 11–50 位有 {{moves.available}} 个新增目标，选中 {{moves.selected}} 个，最终命中 {{moves.delivered}} 个，其中 {{moves.already}} 个原本也会命中。</p>
            <p>新增目录指训练子集历史可见、抽样人群历史未见的视频。按用户、窗口和视频计次。仅基准命中记为损失，包含全局曝光分配的连带变化。</p>
          </template>
        </section>
        <p>按用户配对重抽 5,000 次。主比较要求双方通过预算与分布，全期区间下限超过 +0.10 个百分点。稳定性另查各窗下限是否均高于 −0.10。缺少区间时不判通过。</p>
      </template>
      <template v-else>
        <h2>三批累计能否控制在 {{report.plan.limits.budget_ms/1000}} 秒内？</h2>
        <p>每窗 {{number(report.sample.warm)}} 人出榜。单线程预热后轮转三轮，以三批累计用时的中位数判断预算。单位为秒。</p>
        <div class="table-scroll">
          <table aria-label="重排预算"><thead><tr><th>策略</th><th>全期 NDCG</th><th>第一轮</th><th>第二轮</th><th>第三轮</th><th>中位数</th><th>综合门槛</th></tr></thead>
            <tbody><tr v-for="(c,k) in report.costs" :key="k"><th>{{names[k]}}</th><td>{{pct(report.pooled.arms[k].ndcg)}}</td>
              <td v-for="(v,i) in c.passes_ms" :key="i">{{seconds(v)}}</td><td><b>{{seconds(c.median_ms)}}</b></td><td>{{report.gates[k].eligible?'通过':'未通过'}}</td></tr></tbody>
          </table>
        </div>
        <h3>各策略的最差窗口</h3>
        <div class="table-scroll">
          <table aria-label="重排分布"><thead><tr><th>策略</th><th>覆盖 ≥0.5%</th><th>集中 ≤60%</th><th>榜间差异 ≥50%</th><th>作者 ≥95%</th></tr></thead>
            <tbody><tr v-for="(g,k) in report.gates" :key="k"><th>{{names[k]}}</th>
              <td v-for="m in ['coverage','top_share','diversity','author_ratio']" :key="m">{{pct(g.worst[m])}}</td></tr></tbody>
          </table>
        </div>
        <details class="review-notes">
          <summary>核对计时范围与报告凭证</summary>
          <p>各策略全额计入{{Object.values(phases).join('、')}}等实际经过的步骤。排除磁盘读取、静态作者载入、摘要和评分。下载含各轮分项毫秒。</p>
          <p>报告 SHA-256 · {{data.sha256}}</p>
        </details>
      </template>
    </section>
  </div>
</template>
