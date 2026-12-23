<script setup>
import { computed, ref } from 'vue'
import { Download } from 'lucide-vue-next'
import { selectedDataset, state, useQuery } from '../../store'
import { useStudyDownload } from '../../composables/useStudyDownload'
import { number } from '../../api'
import { rankingPercent as pct } from '../../experiments'
import { points } from '../../diagnostics'
import { duration, policyNames, refreshView } from '../../refresh'
import DataState from '../DataState.vue'
import RefreshEvidence from './RefreshEvidence.vue'
import './reliability.css'
import './refresh.css'

const endpoint=()=>'/experiments/refresh'
const params=()=>({dataset_id:state.dataset,expected_version:selectedDataset.value?.version})
const {data,error,loading,reload}=useQuery(endpoint,params,false)
const {download,exporting,downloadError}=useStudyDownload(endpoint,params,()=>'VK-refresh')
const report=computed(()=>data.value?.report)
const period=ref(1), comparison=ref(0)
const current=computed(()=>report.value.windows[period.value])
const view=computed(()=>refreshView(current.value,comparison.value))
const test=computed(()=>view.value.contrast)
const interval=computed(()=>test.value.interval?.map(points).join(', '))
</script>

<template>
  <div class="reliability">
    <DataState v-if="loading||error" :loading="loading" :error="error" @retry="reload"/>
    <section v-else-if="!report" class="panel review-empty" role="status">
      <h2>暂无匹配的动态更新研究</h2>
      <p>{{data?.reason}}</p><button class="btn" @click="reload">重新核验</button>
    </section>
    <section v-else class="panel refresh-study">
      <header class="review-head">
        <div>
          <h2>更新目录和重训模型，各有多少收益？</h2>
          <p>固定第 00–12 周的模型作为起点，每四周复核一次。所有策略均过滤截至第 {{current.history_end}} 周的已见视频。</p>
        </div>
        <button class="btn" :disabled="exporting" @click="download"><Download :size="15"/>{{exporting?'正在核验…':'下载更新报告'}}</button>
      </header>
      <p v-if="downloadError" role="alert">{{downloadError}}</p>
      <div class="review-tools refresh-pick">
        <div class="review-switch" role="group" aria-label="评估周次">
          <button v-for="(w,i) in report.windows" :key="i" :aria-pressed="i===period" @click="period=i">第 {{w.weeks.join('–')}} 周</button>
        </div>
        <label class="review-choices">策略对照
          <select v-model="comparison" aria-label="策略对照">
            <option v-for="(c,i) in current.comparisons" :key="i" :value="i">{{policyNames[c.left]}} → {{policyNames[c.right]}}</option>
          </select>
        </label>
      </div>
      <div class="refresh-read" aria-live="polite">
        <div>
          <p>{{period===1&&comparison===0?'预设主比较':'探索性比较'}} · 对照减基准</p>
          <h3>{{view.reading}}</h3>
          <p>{{view.note}}</p>
          <p>同窗 {{number(view.pair[0].users)}} 人，{{number(current.flow.targets)}} 个目标，含目录外目标。</p>
        </div>
        <div>
          <p>NDCG@10 差值（百分点）</p>
          <strong>{{points(test.delta)}}</strong>
          <p>95% 区间 {{interval?'['+interval+']':'未估计'}}</p>
        </div>
        <div>
          <p>整批耗时差</p>
          <strong>{{duration(view.costDelta,true)}}</strong>
          <p>{{number(report.history.warm)}} 人 · 中位数之差</p>
        </div>
      </div>
      <div class="refresh-matrix" role="table" aria-label="四种更新策略的收益与成本">
        <div class="refresh-line" role="row">
          <span role="columnheader">出榜策略</span><span role="columnheader">目标可达率</span>
          <span role="columnheader">端到端 NDCG@10</span><span role="columnheader">Recall@10</span>
          <span role="columnheader">整批耗时</span>
        </div>
        <div v-for="row in view.rows" :key="row.id" class="refresh-line" role="row" :class="{paired:row.role}">
          <span role="cell"><b>{{row.name}}</b><small v-if="row.role">{{row.role}}</small></span>
          <span role="cell">{{pct(row.coverage)}}</span>
          <span role="cell" class="refresh-score"><i aria-hidden="true"><i :style="{width:row.width+'%'}"/></i>{{pct(row.ndcg)}}</span>
          <span role="cell">{{pct(row.recall)}}</span>
          <span role="cell">{{duration(row.cost.median_ms)}}</span>
        </div>
      </div>
      <p>可达率按相关目标计数。两项排序指标先按用户、再按三个种子等权平均。条形从零起，同窗共用刻度。</p>
      <RefreshEvidence :view="view" :current="current" :report="report" :digest="data.sha256"/>
    </section>
  </div>
</template>
