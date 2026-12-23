<script setup>
import { computed, ref } from 'vue'
import { Download } from 'lucide-vue-next'
import { state, selectedDataset, useQuery } from '../../store'
import { useStudyDownload } from '../../composables/useStudyDownload'
import { number } from '../../api'
import { points } from '../../diagnostics'
import { rankingPercent as pct } from '../../experiments'
import { names, schedule, reading, seconds } from '../../cadence'
import DataState from '../DataState.vue'
import VideoCompetition from './VideoCompetition.vue'
import './reliability.css'
import './cadence.css'

const endpoint=()=>'/experiments/cadence'
const params=()=>({dataset_id:state.dataset,expected_version:selectedDataset.value?.version})
const {data,loading,error,reload}=useQuery(endpoint,params,false)
const {download,exporting,downloadError}=useStudyDownload(endpoint,params,()=>'VK-cadence')
const report=computed(()=>data.value?.report)
const focus=ref(-1), budget=ref(''), contrast=ref(0), showCompetition=ref(false)
const table=computed(()=>schedule(report.value,focus.value,budget.value))
const pair=computed(()=>table.value.scope.comparisons[contrast.value])
const common=computed(()=>focus.value===-1)
const exposure=computed(()=>report.value.exploratory_concentration)
const hot=computed(()=>exposure.value[common.value?exposure.value.length-1:focus.value])
const costDiff=computed(()=>report.value.costs[pair.value.right].median_ms-report.value.costs[pair.value.left].median_ms)
</script>

<template>
  <div class="reliability">
    <DataState v-if="loading||error" :loading="loading" :error="error" @retry="reload"/>
    <section v-else-if="!report" class="panel review-empty" role="status">
      <h2>暂无匹配的重训间隔研究</h2>
      <p>{{data?.reason}}</p><button class="btn" @click="reload">重新核验</button>
    </section>
    <section v-else class="panel cadence-study">
      <header class="review-head">
        <div class="review-switch" role="group" aria-label="研究问题">
          <button :aria-pressed="!showCompetition" @click="showCompetition=false">多久重训一次？</button>
          <button :aria-pressed="showCompetition" @click="showCompetition=true">新视频挤掉了什么？</button>
        </div>
        <button class="btn" :disabled="exporting" @click="download"><Download :size="15"/>{{exporting?'正在核验…':'下载间隔报告'}}</button>
      </header>
      <p v-if="downloadError" role="alert">{{downloadError}}</p>
      <VideoCompetition v-if="showCompetition" :report="report"/>
      <template v-else>
        <div class="review-head cadence-title">
          <div>
            <h2>五次出榜，哪几次需要重训？</h2>
            <p>第 12 周为起点。第 4、9 位留给新视频，其他位置比较旧视频排序。</p>
          </div>
          <button class="btn" :aria-pressed="common" @click="focus=-1">全期结果</button>
        </div>

        <div class="cadence-grid" role="table" aria-label="重训日程和策略得分">
          <div class="cad-line cad-head" role="row">
            <span role="columnheader">排序策略</span>
            <span v-for="(w,i) in report.windows" :key="i" role="columnheader">
              <button :aria-pressed="focus===i" :aria-label="'第 '+w.weeks.join('–')+' 周'" @click="focus=i">{{w.weeks.join('–')}}</button>
            </span>
            <span role="columnheader">NDCG@10</span><span role="columnheader">Recall@10</span>
            <span role="columnheader">五次合计</span>
          </div>
          <div v-for="r in table.rows" :key="r.id" class="cad-line" role="row" :class="{chosen:[pair.left,pair.right].includes(r.id)}">
            <b role="cell">{{r.name}}<small v-if="r.id===pair.left">基准</small><small v-if="r.id===pair.right">对照</small></b>
            <span v-for="(cell,i) in r.cells" :key="i" role="cell" class="cad-node" :class="{active:focus===i}">
              <span :class="{due:cell.due,hot:!cell.trained}" :aria-label="cell.trained?'训练至第 '+cell.trained+' 周':'近两周热度'">{{cell.trained??'热'}}</span>
            </span>
            <strong role="cell">{{pct(r.ndcg)}}</strong><span role="cell">{{pct(r.recall)}}</span>
            <span role="cell" :class="{over:!r.within&&table.valid}">{{seconds(r.cost.median_ms)}} 秒<small v-if="!r.within&&table.valid">超预算</small></span>
          </div>
        </div>
        <p class="cad-key"><span><i/>本次重训</span><span><i/>沿用模型</span><span><i/>近期热度</span>点击表头周次查看该窗得分。圆点内为训练截止周。</p>
        <div class="cad-compare">
          <div>
            <label class="review-choices">{{common?'全期':'第 '+table.scope.weeks.join('–')+' 周'}} · {{number(table.scope.users)}} 人
              <select v-model="contrast" aria-label="重训策略对照">
                <option v-for="(p,i) in table.scope.comparisons" :value="i" :key="i">{{names[p.left]}} → {{names[p.right]}}</option>
              </select>
            </label>
            <h3>{{reading(pair.interval)}}</h3>
            <p>{{common&&contrast===0?'预设主比较':'探索性比较'}} · 提高 {{number(pair.gained)}} 人，下降 {{number(pair.lost)}} 人，持平 {{number(pair.tied)}} 人。</p>
          </div>
          <div aria-live="polite">
            <p>对照减基准 · NDCG 百分点</p><strong>{{points(pair.delta)}}</strong>
            <p>95% 区间 {{pair.interval?'['+pair.interval.map(points).join(', ')+']':'未估计'}}</p>
          </div>
          <div><p>全期累计耗时差</p><strong>{{costDiff>0?'+':''}}{{seconds(costDiff)}} 秒</strong><p>五次合计的中位数之差</p></div>
        </div>
        <div class="cad-budget">
          <label>全期预算（秒）<input type="number" v-model="budget" aria-label="全期预算（秒）" min="0" step="any" placeholder="不限"/></label>
          <button class="text-btn" @click="budget=''">清除预算</button>
          <span role="status">{{!table.valid?'请输入非负秒数':table.active?table.count+' 项在预算内':'输入上限可标出超预算的策略'}}</span>
        </div>
        <p>预算始终按五次累计耗时中位数的未舍入值试算，不改变报告。</p>
        <details class="review-notes cad-exposure">
          <summary>近期热度的推荐有多集中？第 {{hot.weeks.join('–')}} 周，前十个热门视频占 {{(hot.arms.recent.top_share*100).toFixed(2)}}% 的推荐位</summary>
          <p>事后诊断。每窗各策略都为 {{number(report.sample.warm)}} 人出榜。单元格为不同视频数和最常出现的十个视频占所有推荐位置的比例，先按种子计算再平均。该比例不代表真实播放量。</p>
          <div class="table-scroll">
            <table aria-label="出榜视频集中度">
              <thead><tr><th>评分周次</th><th v-for="(name,id) in names" :key="id">{{name}}</th></tr></thead>
              <tbody><tr v-for="r in exposure" :key="r.weeks[0]">
                <th>{{r.weeks.join('–')}}</th>
                <td v-for="(_,id) in names" :key="id">{{Number(r.arms[id].distinct.toFixed(1))}} 个 / {{(r.arms[id].top_share*100).toFixed(2)}}%</td>
              </tr></tbody>
            </table>
          </div>
        </details>
        <details class="review-notes">
          <summary>检查各次耗时与累计计算</summary>
          <p>每窗为 {{number(report.sample.warm)}} 人出榜。种子 42，单线程，预热一次后实测三轮。按轮累加五窗再取中位数。逐窗中位数之和可能不同。</p>
          <div class="table-scroll">
            <table aria-label="分窗更新成本">
              <thead><tr><th>策略</th><th>重训次数</th><th v-for="w in report.windows" :key="w.weeks[0]">{{w.weeks.join('–')}} 周</th><th>累计范围（秒）</th></tr></thead>
              <tbody><tr v-for="r in table.rows" :key="r.id">
                <th>{{r.name}}</th><td>{{r.count}}</td><td v-for="c in r.cells" :key="c.end">{{seconds(c.ms)}} 秒</td>
                <td>{{seconds(r.cost.min_ms)}} – {{seconds(r.cost.max_ms)}}</td>
              </tr></tbody>
            </table>
          </div>
          <p>包括每窗准备、到期重训和出榜。初始模型已存在，不计其训练、读盘、结果写入和评分。耗时为本机离线实测，不能推算线上延迟。</p>
        </details>
        <details class="review-notes">
          <summary>查看抽样、补位规则与复算凭证</summary>
          <p>排除工作台和前两批样本，从第 00–12 周另抽 {{number(report.sample.selected)}} 人。历史至少两个不同相关视频才出榜。按观看超过 3 秒或点赞认定相关，训练另用分享或收藏。各窗至少有一个未见相关目标才计分，包含目录外目标。</p>
          <p>新视频指第 12 周以后首次出现在样本目录中的视频。新视频位置与近期热度策略均按最近两周的不同相关用户数排序。模型按到期周的全部历史重新拟合，旧视频只在初始目录内竞争。全部策略都过滤最新已见记录。</p>
          <p>每人先平均三个种子，全期再平均本人合格窗口，按人等权并重采样 {{number(report.plan.interval.samples)}} 次。当前三个种子的差值（百分点）为 {{pair.seeds.map(points).join('、')}}。区间不涵盖未来周次或训练波动。</p>
          <p>当前用户 {{table.scope.users_sha256}}</p><p v-if="!common">目标 {{table.scope.targets_sha256}}</p>
          <p>报告 {{data.sha256}}</p>
        </details>
        <p class="cad-limit">这批用户未参加前两轮。周次已用于研究，结论只适用于当前补位规则和样本。</p>
      </template>
    </section>
  </div>
</template>
