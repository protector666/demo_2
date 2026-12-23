<script setup>
import { computed, ref } from 'vue'
import { Download, ChevronRight } from 'lucide-vue-next'
import { selectedDataset, state, useQuery } from '../../store'
import { useStudyDownload } from '../../composables/useStudyDownload'
import { number } from '../../api'
import { rankingPercent } from '../../experiments'
import { points } from '../../diagnostics'
import { bandName, explain, timeline } from '../../weekly'
import DataState from '../DataState.vue'
import './reliability.css'
import './weekly.css'

const endpoint=()=>'/experiments/weekly'
const params=()=>({dataset_id:state.dataset,expected_version:selectedDataset.value?.version})
const {data,error,loading,reload}=useQuery(endpoint,params,false)
const {download,exporting,downloadError}=useStudyDownload(endpoint,params,()=>'VK-weekly')
const report=computed(()=>data.value?.report)
const cohort=ref('panel'), selected=ref(2)
const scope=computed(()=>timeline(report.value,cohort.value))
const row=computed(()=>scope.value.rows[selected.value])
const ci=r=>r.interval?'['+r.interval.map(points).join(', ')+']':'未估计'
const first=computed(()=>scope.value.rows[0])
const last=computed(()=>scope.value.rows.at(-1))
</script>

<template>
  <div class="reliability">
    <DataState v-if="loading||error" :loading="loading" :error="error" @retry="reload"/>
    <section v-else-if="!report" class="panel review-empty" role="status">
      <h2>当前样本暂无跨周研究</h2>
      <p>{{data?.reason}}</p><button class="btn" @click="reload">重新核验</button>
    </section>
    <section v-else class="panel week-study">
      <header class="review-head">
        <div>
          <h2>同一份推荐，过几周还有效吗？</h2>
          <p>用 VK 第 00–12 周训练，固定 Top 10 榜单。之后每四周复核一次，不更新模型和已见记录。</p>
        </div>
        <button class="btn" :disabled="exporting" @click="download"><Download :size="15"/>{{exporting?'正在核验…':'下载跨周报告'}}</button>
      </header>
      <p v-if="downloadError" role="alert">{{downloadError}}</p>
      <div class="week-picker">
        <div class="review-switch" role="group" aria-label="评估人群">
          <button :aria-pressed="cohort!=='eligible'" @click="cohort='panel'">三窗共同用户</button>
          <button :aria-pressed="cohort==='eligible'" @click="cohort='eligible'">各窗全部合格用户</button>
        </div>
        <label v-if="cohort!=='eligible'">训练期相关视频数
          <select v-model="cohort" aria-label="训练期相关视频数">
            <option value="panel">全部 · {{number(report.panel.users)}} 人</option>
            <option v-for="(band,i) in report.bands" :value="String(i)" :key="i">{{bandName(band)}} · {{number(band.users)}} 人</option>
          </select>
        </label>
        <p v-else>各窗独立选人，分母会变动。</p>
      </div>

      <section class="week-reading" aria-live="polite">
        <div v-if="scope.change">
          <p>末窗减首窗 · BPR 相对热门的差值变化</p>
          <strong>{{points(scope.change.delta)}}</strong> 个百分点
          <p>95% 配对区间 {{ci(scope.change)}}</p>
        </div>
        <div v-else>
          <p>首窗至末窗 · 合格用户</p>
          <strong>{{number(first.users)}} → {{number(last.users)}}</strong> 人
        </div>
        <div>
          <h3>{{explain(scope)}}</h3>
          <p v-if="scope.change">同一批 {{number(scope.users)}} 人，热门从 {{rankingPercent(first.base)}} 到 {{rankingPercent(last.base)}}，BPR 从 {{rankingPercent(first.trial)}} 到 {{rankingPercent(last.trial)}}。</p>
          <p v-else>各窗要求有训练历史且至少有一个合格目标。用户更替与目录变化都可能影响结果。</p>
          <p>{{cohort==='panel'?'此处为预设主比较。':'此处为探索性对照。'}}当前研究不能证明换模或更新频率带来的线上收益。</p>
        </div>
      </section>

      <div class="review-scope">
        <h3>逐窗 NDCG@10 <span>· 点击周次核对目标与命中</span></h3>
        <p class="week-key"><i/>热门 <i/>多行为 BPR（三种子均值）</p>
      </div>
      <div class="week-chart" role="group" aria-label="冻结榜单在三个窗口的表现">
        <div class="week-line week-label">
          <span>周次</span><span>用户</span><span>两种模型的绝对得分</span><span>热门</span><span>BPR</span><span>差值</span><span>95% 配对区间</span>
        </div>
        <button v-for="(w,i) in scope.rows" :key="w.label" class="week-line" :aria-pressed="selected===i" @click="selected=i">
          <b><ChevronRight :size="13"/>{{w.label}}</b><span>{{number(w.users)}}</span>
          <span v-if="w.users&&w.neither===w.users" class="week-no-hits">均未命中</span>
          <span v-else class="week-bars" aria-hidden="true"><i :style="{width:w.baseWidth+'%'}"/><i :style="{width:w.trialWidth+'%'}"/></span>
          <span>{{rankingPercent(w.base)}}</span><span>{{rankingPercent(w.trial)}}</span>
          <strong :class="{negative:w.delta<0}">{{points(w.delta)}}</strong><span>{{ci(w)}}</span>
        </button>
      </div>
      <p>条形从零起，在当前三窗内共用刻度。差值为 BPR 减热门，差值与区间单位均为百分点。人数不足 30 或差值恒定时不估计区间。</p>

      <section class="week-evidence" :key="row.label" aria-live="polite">
        <h3>第 {{row.label}} 周 <span>· 所选人群共 {{number(row.targets)}} 个目标</span></h3>
        <div class="week-breakdown">
          <div>
            <p v-if="row.users"><b>{{number(row.neither)}} / {{number(row.users)}} 人</b>的热门榜单和三份 BPR 榜单都未命中。</p>
            <p v-else>所选人群没有合格目标。</p>
            <div class="week-share" v-if="row.users" aria-hidden="true">
              <i :style="{width:100*row.gained/row.users+'%'}"/><i :style="{width:100*row.lost/row.users+'%'}"/>
            </div>
            <p>提高 {{number(row.gained)}} 人　下降 {{number(row.lost)}} 人　持平 {{number(row.tied)}} 人</p>
          </div>
          <div>
            <p>三个训练种子的 NDCG 差值（百分点）</p>
            <div class="week-seeds"><span v-for="(seed,i) in report.plan.seeds" :key="seed">{{seed}} <b>{{points(row.seeds[i])}}</b></span></div>
            <p>Recall@10 平均差值 {{points(row.recall)}} 个百分点</p>
          </div>
        </div>
        <details class="review-notes">
          <summary>复查第 {{row.label}} 周全部样本的目标排除过程和指纹</summary>
          <p>此处是分组前的 {{number(row.flow.rows)}} 条观测。{{number(row.flow.positive)}} 条相关事件中，依次排除历史不足 {{number(row.flow.cold_user)}} 条、训练目录外 {{number(row.flow.cold_item)}} 条、训练已见 {{number(row.flow.seen)}} 条和重复目标 {{number(row.flow.duplicate)}} 条，剩余 {{number(row.flow.targets)}} 个用户视频目标。</p>
          <p>上述排除数量按全部样本统计。训练目录外事件占全部相关事件的 {{rankingPercent(row.flow.positive?row.flow.cold_item/row.flow.positive:null)}}，不计入排序指标。</p>
          <p>候选目录 {{report.history.catalog_sha256}}</p>
          <p>该窗目标 {{row.targets_sha256}}</p><p>窗口指纹 {{row.fingerprint}}</p>
          <p>报告指纹 {{data.sha256}}</p>
        </details>
      </section>
      <div class="review-method">
        <div>
          <h3>为何只看共同用户？</h3>
          <p>排除工作台原样本后，从训练前缀抽取 {{number(report.history.selected)}} 人，{{number(report.history.warm)}} 人有至少两个不同相关视频。仅 {{number(report.panel.users)}} 人在三窗均有合格目标。要求持续出现会筛掉中途离开的人，结论不能代表全体。</p>
          <p>对每人先平均三个种子，再将末窗差值减去首窗差值，按人重采样 {{number(report.plan.interval.samples)}} 次。区间不含未来时间和训练随机性。</p>
        </div>
        <div>
          <h3>哪些信息被冻结？</h3>
          <p>候选限前缀曝光的 {{number(report.history.candidates)}} 个视频，排除个人前缀已见。相关为观看超过 3 秒或点赞。多行为训练另用分享与收藏。视频热度按不同相关用户计数。</p>
          <p>这是官方训练周内的独立研究，未用第 25、26 周反馈。用户与清华数据分开，两个来源的标签、曝光和时长不同，不能直接比较得分。</p>
        </div>
      </div>
    </section>
  </div>
</template>
