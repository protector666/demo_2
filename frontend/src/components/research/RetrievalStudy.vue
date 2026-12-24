<script setup>
import { computed, ref } from 'vue'
import { Download, ChevronRight } from 'lucide-vue-next'
import { state, selectedDataset, useQuery } from '../../store'
import { useStudyDownload } from '../../composables/useStudyDownload'
import { number } from '../../api'
import { points } from '../../diagnostics'
import { rankingPercent as pct } from '../../experiments'
import { seconds } from '../../cadence'
import { names, newTargets, missedShare, conclusion, status } from '../../retrieval'
import DataState from '../DataState.vue'
import './reliability.css'
import './retrieval.css'

const endpoint=()=>'/experiments/retrieval'
const params=()=>({dataset_id:state.dataset,expected_version:selectedDataset.value?.version})
const {data,loading,error,reload}=useQuery(endpoint,params,false)
const {download,exporting,downloadError}=useStudyDownload(endpoint,params,()=>'VK-retrieval')
const report=computed(()=>data.value?.report)
const original=ref(false), windowIndex=ref(-1), contrast=ref(0), route=ref('mixed')
const prior=computed(()=>report.value.prior)
const current=computed(()=>windowIndex.value<0?report.value.pooled:report.value.windows[windowIndex.value])
const pair=computed(()=>current.value.comparisons[contrast.value])
const flow=computed(()=>newTargets(report.value,windowIndex.value,route.value))
const metrics={recall200:'前 200 召回率',ndcg:'NDCG@10'}
const ratio=row=>missedShare(row)==null?'—':pct(missedShare(row))
</script>

<template>
  <div class="reliability">
    <DataState v-if="loading||error" :loading="loading" :error="error" @retry="reload"/>
    <section v-else-if="!report" class="panel review-empty" role="status">
      <h2>暂无匹配的多路召回研究</h2>
      <p>{{data?.reason}}</p><button class="btn" @click="reload">重新核验</button>
    </section>
    <section v-else class="panel retrieval-study">
      <header class="review-tools">
        <div class="review-switch" role="group" aria-label="研究样本">
          <button :aria-pressed="!original" @click="original=false">独立样本 · 召回对照</button>
          <button :aria-pressed="original" @click="original=true">原样本 · 目录诊断</button>
        </div>
        <button class="btn" :disabled="exporting" @click="download"><Download :size="15"/>{{exporting?'正在核验…':'下载召回报告'}}</button>
      </header>
      <p v-if="downloadError" role="alert">{{downloadError}}</p>
      <template v-if="original">
        <h2>原先缺失的目标，扩大目录后能找到多少？</h2>
        <p>上轮双侧未命中的 {{number(prior.users)}} 人，原目录外共 {{number(prior.expanded+prior.unseen)}} 个目标。扩展到训练子集全部用户后，{{ratio(prior)}} 已有历史记录。</p>
        <div class="table-scroll">
          <table class="prior-table" aria-label="原目录外目标的可见性">
            <thead><tr><th>窗口</th><th>人数</th><th>原目录内</th><th>扩大后可见</th><th>仍不可见</th><th>找回比例</th></tr></thead>
            <tbody><tr v-for="(r,i) in [prior,...prior.windows]" :key="i">
              <th scope="row">{{i?r.weeks.join('–')+' 周':'全期'}}</th><td>{{number(r.users)}}</td>
              <td>{{number(r.local)}}</td><td>{{number(r.expanded)}}</td><td>{{number(r.unseen)}}</td>
              <td><div class="prior-share"><i><b :style="{width:100*missedShare(r)+'%'}"/></i>{{ratio(r)}}</div></td>
            </tr></tbody>
          </table>
        </div>
        <p>按用户、目标视频和窗口各计一次，合并上轮 {{prior.seed_count}} 个种子的重复判断。全期人数去重。找回比例只以原目录外目标为分母。</p>
        <p>截止周前（含当周）没有观察到的视频仍可能已经发布。这里没有使用正式验证集和测试集反馈。</p>
      </template>
      <template v-else>
        <div class="review-head">
          <h2>扩大目录后，新增目标走到了哪一步？</h2>
          <label class="review-choices">评分窗口
            <select v-model="windowIndex" aria-label="召回窗口">
              <option :value="-1">全期</option>
              <option v-for="(w,i) in report.windows" :value="i" :key="i">{{w.weeks.join('–')}} 周</option>
            </select>
          </label>
        </div>
        <div class="retrieval-flow" aria-live="polite">
          <label class="review-choices">追踪策略
            <select v-model="route" aria-label="追踪策略">
              <option v-for="k in report.plan.policies.slice(2)" :value="k" :key="k">{{names[k]}}</option>
            </select>
          </label>
          <template v-for="(label,k) in {reachable:'新增可达',retrieved:'进入前 200',hits:'最终进前十'}" :key="k">
            <ChevronRight aria-hidden="true" :size="18"/><div><span>{{label}}</span><strong>{{number(flow[k])}}</strong></div>
          </template>
        </div>
        <p>上方按人、窗口累计新增可达目标。下表按 {{number(current.users)}} 人等权，保留目录外目标。底色标出下方选择的对照双方。</p>
        <div class="table-scroll">
          <table class="retrieval-grid" aria-label="召回与最终出榜">
            <thead><tr><th>策略</th><th>可达率</th><th>前 200 召回</th><th>前十召回</th><th>NDCG@10</th><th>三批累计</th><th>全期资格</th></tr></thead>
            <tbody><tr v-for="(r,k) in current.arms" :key="k" :class="{chosen:[pair.left,pair.right].includes(k)}">
              <th scope="row">{{names[k]}}</th><td>{{pct(r.reach)}}</td><td>{{pct(r.recall200)}}</td>
              <td>{{pct(r.recall)}}</td><td>{{pct(r.ndcg)}}</td><td>{{seconds(report.costs[k].median_ms)}} 秒</td>
              <td :class="{fail:!report.gates[k].eligible}">{{status(report.gates[k])}}</td>
            </tr></tbody>
          </table>
        </div>
        <div class="review-head">
          <label class="review-choices">基准 → 对照
            <select v-model="contrast" aria-label="召回策略对照">
              <option v-for="(p,i) in current.comparisons" :value="i" :key="i">{{names[p.left]}} → {{names[p.right]}}</option>
            </select>
          </label>
          <span>{{windowIndex<0&&!contrast?'全期主比较':'探索性对照'}} · 对照减基准，单位为百分点</span>
        </div>
        <div class="retrieval-pair" aria-live="polite">
          <div v-for="(label,m) in metrics" :key="m">
            <h3>{{label}} <strong>{{points(pair[m].delta)}}</strong></h3>
            <p>95% 区间 {{pair[m].interval?'['+pair[m].interval.map(points).join(', ')+']':'未估计（差值恒定或样本不足）'}}</p>
            <p>提高 {{pair[m].gained}} 人，下降 {{pair[m].lost}} 人，持平 {{number(pair[m].tied)}} 人</p>
          </div>
        </div>
        <h3>全期主比较 · {{conclusion(report.decision)}}</h3>
        <p>扩目录热度的最低覆盖率为 {{pct(report.gates.wide.worst.coverage)}}，三路联合为 {{pct(report.gates.mixed.worst.coverage)}}。两者的覆盖率门槛均为 0.5%。</p>
        <p>三路联合相比扩目录热度，须前 200 召回率差的区间下限大于零、NDCG 差的下限超过 {{points(report.plan.minimum_gain)}} 个百分点，且两者同时满足分布和预算要求，才支持整体推荐。</p>
        <details class="review-notes">
          <summary>复核候选来源、目录覆盖与计时</summary>
          <p>样本热度只用样本目录和行为。“仅换热度”保留样本目录，改用完整训练子集的近两周热度。“扩目录热度”沿用该热度，开放截止周及以前观察到的全部视频。</p>
          <p>作者路选取近期正反馈作者的其他视频，共现路根据近两周同一用户对不同视频的正反馈配对选片。每五位中的第 2 位优先作者，第 4 位优先共现，缺位由热度补齐。各策略均过滤已见并统一分配前十。</p>
          <div class="table-scroll">
            <table aria-label="累计成本与分布门槛">
              <thead><tr><th>策略</th><th>三轮累计秒数</th><th>覆盖 ≥0.5%</th><th>集中 ≤60%</th><th>榜间 ≥50%</th><th>作者 ≥95%</th></tr></thead>
              <tbody><tr v-for="({worst},k) in report.gates" :key="k">
                <th scope="row">{{names[k]}}</th><td>{{report.costs[k].passes_ms.map(seconds).join(' / ')}}</td>
                <td v-for="m in ['coverage','top_share','diversity','author_ratio']" :key="m">{{pct(worst[m])}}</td>
              </tr></tbody>
            </table>
          </div>
          <p>目录规模（样本 / 扩展）<span v-for="w in report.windows" :key="w.weeks[0]">　{{w.weeks.join('–')}} 周 {{number(w.local)}} / {{number(w.wide)}}</span></p>
          <p>覆盖率按各策略所在目录计算，取三窗最差值。全期按人合并有效窗后配对重抽 5,000 次。累计耗时取中位数，上限 9 秒，含索引、检索与分配，不含读盘和评分。</p>
          <p>报告 SHA-256 · {{data.sha256}}</p>
        </details>
      </template>
    </section>
  </div>
</template>
