<script setup>
import { computed, ref } from 'vue'
import { Download } from 'lucide-vue-next'
import { state, selectedDataset, useQuery } from '../../store'
import { useStudyDownload } from '../../composables/useStudyDownload'
import { number } from '../../api'
import { points } from '../../diagnostics'
import { rankingPercent as pct } from '../../experiments'
import { seconds } from '../../cadence'
import { names, channels, phases, slots, share, lossSummary, saving } from '../../quota'
import DataState from '../DataState.vue'
import './reliability.css'
import './quota.css'

const endpoint=()=>'/experiments/quota'
const params=()=>({dataset_id:state.dataset,expected_version:selectedDataset.value?.version})
const {data,loading,error,reload}=useQuery(endpoint,params,false)
const {download,exporting,downloadError}=useStudyDownload(endpoint,params,()=>'VK-quota')
const report=computed(()=>data.value?.report)
const mode=ref(0), period=ref(-1), contrast=ref(0), arm=ref('balanced'), pass=ref(0)
const current=computed(()=>period.value<0?report.value.pooled:report.value.windows[period.value])
const pair=computed(()=>current.value.comparisons[contrast.value])
const loss=computed(()=>lossSummary(report.value,arm.value,period.value))
const baseline=computed(()=>lossSummary(report.value,'author',period.value))
const main=computed(()=>report.value.pooled.comparisons[0])
const metrics={recall200:'前 200 召回率',ndcg:'NDCG@10'}
const width=computed(()=>Math.max(...Object.values(report.value.costs).flatMap(c=>c.passes_ms)))
</script>

<template>
  <div class="reliability">
    <DataState v-if="loading||error" :loading="loading" :error="error" @retry="reload"/>
    <section v-else-if="!report" class="panel review-empty" role="status">
      <h2>暂无匹配的召回名额研究</h2>
      <p>{{data?.reason}}</p><button class="btn" @click="reload">重新核验</button>
    </section>
    <section v-else class="panel quota-study">
      <header class="review-tools">
        <div class="review-switch" role="group" aria-label="名额研究">
          <button v-for="(label,i) in ['名额与收益','新增目标去向','索引与成本']" :key="i"
            :aria-pressed="mode===i" @click="mode=i">{{label}}</button>
        </div>
        <button class="btn" :disabled="exporting" @click="download"><Download :size="15"/>{{exporting?'正在核验…':'下载名额报告'}}</button>
      </header>
      <p v-if="downloadError" role="alert">{{downloadError}}</p>
      <div v-if="mode!==2" class="review-head">
        <h2>{{mode===0?'把多少位置留给共现视频？':'前 200 中的新增目标，多少进入了前十？'}}</h2>
        <label class="review-choices">评分窗口
          <select v-model="period" aria-label="名额窗口">
            <option :value="-1">全期</option>
            <option v-for="(w,i) in report.windows" :value="i" :key="i">{{w.weeks.join('–')}} 周</option>
          </select>
        </label>
      </div>

      <template v-if="mode===0">
        <p>全期主比较 · 共现 20% 相对热度＋作者，NDCG@10 {{points(main.ndcg.delta)}} 个百分点。{{report.decision.supported?'达到预设收益和预算要求。':'未满足全部预设条件。'}}前两窗的 NDCG 差值区间均含零，未更换默认策略。</p>
        <div class="quota-key">
          <span v-for="(label,k) in channels" :key="k"><i :class="k"/>{{label}}</span>
          <span>色块按顺序表示循环使用的十个优先位置，缺位由热度补足。</span>
        </div>
        <div class="table-scroll">
          <table class="quota-grid" aria-label="名额与收益">
            <thead><tr><th>策略</th><th>优先位置</th><th>实际共现</th><th>前 200 召回</th><th>前十召回</th><th>NDCG@10</th><th>三批累计</th></tr></thead>
            <tbody><tr v-for="(r,k) in current.arms" :key="k" :class="{chosen:[pair.left,pair.right].includes(k)}">
              <th scope="row">{{names[k]}}</th>
              <td><div class="quota-slots" role="img" :aria-label="slots(report.plan,k).map(v=>channels[v]).join('、')">
                <i v-for="(v,i) in slots(report.plan,k)" :class="v" :key="i" :title="channels[v]"/></div></td>
              <td>{{pct(share(report.costs[k].fills,'P'))}}</td>
              <td>{{pct(r.recall200)}}</td><td>{{pct(r.recall)}}</td><td>{{pct(r.ndcg)}}</td>
              <td :class="{fail:!report.gates[k].checks.budget}">{{seconds(report.costs[k].median_ms)}} 秒</td>
            </tr></tbody>
          </table>
        </div>
        <p>实际共现占比按三批全部前 200 位置计算。成本为三轮累计中位数，上限 {{report.plan.limits.budget_ms/1000}} 秒。这两列不随评分窗口切换。</p>
        <div class="review-head quota-compare">
          <label class="review-choices">基准 → 对照
            <select v-model="contrast" aria-label="名额策略对照">
              <option v-for="(p,i) in current.comparisons" :value="i" :key="i">{{names[p.left]}} → {{names[p.right]}}</option>
            </select>
          </label>
          <span>{{period===-1&&!contrast?'预设主比较':'探索性对照'}} · {{number(current.users)}} 人 · 对照减基准，单位为百分点</span>
        </div>
        <div class="quota-pair" aria-live="polite">
          <div v-for="(label,m) in metrics" :key="m">
            <h3>{{label}} <strong>{{points(pair[m].delta)}}</strong></h3>
            <p>95% 区间 {{pair[m].interval?'['+pair[m].interval.map(points).join(', ')+']':'未估计（差值恒定或样本不足）'}}</p>
            <p>提高 {{pair[m].gained}} 人，下降 {{pair[m].lost}} 人，持平 {{number(pair[m].tied)}} 人</p>
          </div>
        </div>
        <p>全期主比较中，NDCG 下降的 {{main.ndcg.lost}} 人里，{{report.regressions.recall_up}} 人的前 200 召回率仍有提高。召回更多目标不保证前十排得更好。</p>
        <p>按用户平均有效窗口，再等权平均。配对重抽 5,000 次。主比较要求双方满足分布和预算，召回差的区间下限大于零，NDCG 差的下限超过 {{points(report.plan.minimum_gain)}} 个百分点。</p>
      </template>

      <template v-else-if="mode===1">
        <p>新增目标指样本历史目录外、扩展历史目录内的未见正反馈视频。按用户、视频和窗口各计一次。</p>
        <label class="review-choices quota-compare">追踪榜单
          <select v-model="arm" aria-label="损失追踪榜单">
            <option v-for="k in report.plan.policies" :key="k" :value="k">独立样本 · {{names[k]}}</option>
            <option value="mixed">上轮样本 · 三路联合</option>
          </select>
        </label>
        <p v-if="arm==='mixed'">上轮和本轮评分人群不同，不能直接比较人数或命中次数。</p>
        <p v-else class="quota-hits">最终前十 · {{names[arm]}} 命中原目录目标 {{loss.localHits}} 个、新增目标 {{loss.hits}} 个。<template v-if="arm!=='author'">同窗热度＋作者分别命中 {{baseline.localHits}} 个和 {{baseline.hits}} 个。</template></p>
        <div class="quota-loss" aria-live="polite">
          <div class="quota-band"><span>原始名次</span><span>进入候选</span><span class="quota-legend"><i/>最终命中<i/>未进榜</span><span>命中</span><span>未进榜</span></div>
          <div v-for="r in loss.bands" class="quota-band" :key="r.name">
            <b>{{r.name}}</b><span>{{r.count}}</span>
            <div><i :style="{width:100*r.hits/(loss.count||1)+'%'}"/><i :style="{width:100*r.lost/(loss.count||1)+'%'}"/></div>
            <span>{{r.hits}}</span><span>{{r.lost}}</span>
          </div>
          <div class="quota-band"><b>合计</b><strong>{{loss.count}}</strong><span/><strong>{{loss.hits}}</strong><strong>{{loss.lost}}</strong></div>
        </div>
        <p>原前十移除 {{loss.bands[0].lost}} 个，其中曝光上限 {{loss.removed.cap}} 个、作者去重 {{loss.removed.author}} 个、末位轮转 {{loss.removed.rotation}} 个。从第 11–200 位救回 {{loss.rescued}} 个，已计入最终命中。</p>
        <p>按实际分配顺序记录首先遇到的限制。后排名次未入榜可能受多个因素影响，不能直接归因于某一条约束。</p>
      </template>

      <template v-else>
        <div class="review-head">
          <h2>同一份榜单，计算时间省在哪里？</h2>
          <select v-model="pass" aria-label="计时轮次" class="quota-pass">
            <option v-for="i in report.plan.timing.repeats" :value="i-1" :key="i">第 {{i}} 轮</option>
          </select>
        </div>
        <p>共现 20% 的新旧索引在每窗每轮都生成相同前 200 和前十。三轮累计中位数从 {{seconds(report.costs.legacy.median_ms)}} 秒降至 {{seconds(report.costs.balanced.median_ms)}} 秒，节省 {{pct(saving(report))}}。</p>
        <div class="quota-key"><span v-for="(label,k) in phases" :key="k"><i :class="k"/>{{label}}</span>本轮三批累计 · 秒</div>
        <div class="table-scroll">
          <table class="quota-clock" aria-label="计时分解">
            <thead><tr><th>策略</th><th>耗时分布</th><th v-for="(label,k) in phases" :key="k">{{label}}</th><th>合计</th></tr></thead>
            <tbody><tr v-for="(c,k) in report.costs" :key="k">
              <th scope="row">{{names[k]}}</th>
              <td><div class="quota-stack"><i v-for="(_,p) in phases" :key="p" :class="p" :style="{width:100*c.parts_ms[p][pass]/width+'%'}"/></div></td>
              <td v-for="(_,p) in phases" :key="p">{{seconds(c.parts_ms[p][pass])}}</td><td>{{seconds(c.passes_ms[pass])}}</td>
            </tr></tbody>
          </table>
        </div>
        <p>计入目录、热度、兴趣参考、索引、检索融合和分配。单线程预热后轮转计时，排除磁盘读取、静态作者载入和评分。分项独立舍入。</p>
        <details class="review-notes">
          <summary>复核分布门槛与报告凭证</summary>
          <div class="table-scroll">
            <table aria-label="最差窗口与资格">
              <thead><tr><th>策略</th><th>覆盖 ≥0.5%</th><th>集中 ≤60%</th><th>榜间 ≥50%</th><th>作者 ≥95%</th><th>含预算</th></tr></thead>
              <tbody><tr v-for="(g,k) in report.gates" :key="k"><th scope="row">{{names[k]}}</th>
                <td v-for="m in ['coverage','top_share','diversity','author_ratio']" :key="m">{{pct(g.worst[m])}}</td>
                <td>{{g.eligible?'通过':'未通过'}}</td>
              </tr></tbody>
            </table>
          </div>
          <p>报告 SHA-256 · {{data.sha256}}</p>
        </details>
      </template>
    </section>
  </div>
</template>
