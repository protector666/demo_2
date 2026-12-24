<script setup>
import { computed, ref } from 'vue'
import { Download } from 'lucide-vue-next'
import { state, selectedDataset, useQuery } from '../../store'
import { useStudyDownload } from '../../composables/useStudyDownload'
import { number } from '../../api'
import { points } from '../../diagnostics'
import { rankingPercent as pct } from '../../experiments'
import { seconds, signed } from '../../cadence'
import { activity, comparison, evidenceText, labels, rules } from '../../protection'
import DataState from '../DataState.vue'
import './reliability.css'
import './protection.css'

const endpoint=()=>'/experiments/protection'
const params=()=>({dataset_id:state.dataset,expected_version:selectedDataset.value?.version})
const {data,loading,error,reload}=useQuery(endpoint,params,false)
const {download,exporting,downloadError}=useStudyDownload(endpoint,params,()=>'VK-protection')
const report=computed(()=>data.value?.report)
const mode=ref(0),period=ref(0),key=ref('ninth')
const scope=computed(()=>period.value?report.value.windows[period.value-1]:report.value.pooled)
const rows=computed(()=>comparison(scope.value))
const pair=computed(()=>rows.value.find(p=>p.right===key.value))
const ledger=computed(()=>pair.value.balance)
const moves=computed(()=>activity(report.value,key.value,period.value))
const verdict=computed(()=>report.value.decision.policies[key.value])
const cap=computed(()=>report.value.plan.protection.max_loss_percent)
const title=k=>k==='early'?'首位共现 20%':labels[k]
</script>

<template>
  <div class="reliability">
    <DataState v-if="loading||error" :loading="loading" :error="error" @retry="reload"/>
    <section v-else-if="!report" class="panel review-empty" role="status">
      <h2>暂无匹配的收益保护研究</h2>
      <p>{{data?.reason}}</p><button class="btn" @click="reload">重新核验</button>
    </section>
    <section v-else class="panel protect-study">
      <header class="review-tools">
        <div class="review-switch" role="group" aria-label="保护研究">
          <button v-for="(label,i) in ['位置与损失','兴趣触发','验收条件']" :key="i"
            :aria-pressed="mode===i" @click="mode=i">{{label}}</button>
        </div>
        <button class="btn" :disabled="exporting" @click="download"><Download :size="15"/>{{exporting?'正在核验…':'下载保护报告'}}</button>
      </header>
      <p v-if="downloadError" role="alert">{{downloadError}}</p>
      <div class="review-head">
        <h2>{{['前移到哪一位，能保住原有命中？','哪些榜单触发了前移？','收益是否足以支持更换策略？'][mode]}}</h2>
        <div class="review-choices">
          <select v-if="mode" v-model="key" aria-label="前移策略">
            <option v-for="p in rows" :key="p.right" :value="p.right">{{title(p.right)}}</option>
          </select>
          <select v-if="mode!==2" v-model="period" aria-label="保护窗口">
            <option :value="0">全期</option>
            <option v-for="(w,i) in report.windows" :key="i" :value="i+1">{{w.weeks.join('–')}} 周</option>
          </select>
        </div>
      </div>

      <template v-if="!mode">
        <p>基准为首位共现 20%。{{number(scope.users)}} 名评分用户中，原目录目标命中 {{ledger.loss.baseline}} 次。按 {{cap}}% 上限最多允许损失 {{ledger.loss.allowance}} 次，新获命中不能抵扣。</p>
        <div class="protect-grid" role="group" aria-label="选择前移策略">
          <div class="protect-row heading"><span>前移策略</span><span>原目录损失　<i/> 允许上限</span><span>损失率</span><span>原目录净增</span><span>新增目录净增</span><span>总净增</span></div>
          <button v-for="p in rows" :key="p.right" class="protect-row" :aria-pressed="key===p.right"
            :class="{breach:p.balance.loss.passed===false}" @click="key=p.right">
            <b>{{title(p.right)}}</b>
            <span class="protect-rail"><span aria-hidden="true"><i :style="{width:p.actual+'%'}"/><em :style="{left:p.allowed+'%'}"/></span>
              <strong>{{p.balance.local.lost}}</strong>
            </span>
            <span>{{p.balance.loss.rate==null?'未知':pct(p.balance.loss.rate)}}</span>
            <span>{{signed(p.balance.local.net)}}</span><span>{{signed(p.balance.new.net)}}</span><b>{{signed(p.balance.total)}}</b>
          </button>
        </div>
        <section class="protect-read" aria-live="polite">
          <h3>{{title(key)}} · {{key===report.decision.primary?'预设位置':'探索位置'}} · {{ledger.loss.passed==null?'缺少基准':ledger.loss.passed?'本范围损失达标':'本范围损失超限'}}</h3>
          <p>原目录保留 {{ledger.local.kept}} 次，失去 {{ledger.local.lost}} 次，新获 {{ledger.local.gained}} 次。新增目录保留 {{ledger.new.kept}} 次，失去 {{ledger.new.lost}} 次，新获 {{ledger.new.gained}} 次。</p>
          <div class="protect-score">
            <div>前十 NDCG<b>{{pct(scope.arms.early.ndcg)}} → {{pct(scope.arms[key].ndcg)}}</b></div>
            <div>差值与 95% 区间（百分点）<b>{{points(pair.ndcg.delta)}}　{{pair.ndcg.interval?'['+pair.ndcg.interval.map(points).join(', ')+']':'未估计'}}</b></div>
            <div>提高 / 持平 / 下降（人）<b>{{pair.ndcg.gained}} / {{number(pair.ndcg.tied)}} / {{pair.ndcg.lost}}</b></div>
          </div>
          <p>下降者中，{{pair.regressions.fewer}} 人总命中减少，{{pair.regressions.same}} 人次数不变，{{pair.regressions.more}} 人次数增加。相同次数也可能因位置靠后而失分。</p>
        </section>
        <p>点击策略行查看得失。新增目录指训练子集历史可见、样本人群历史未见的视频。按用户、视频与窗口计次。保护上限是离线验收标准，无法在出榜时预知未来命中。</p>
      </template>

      <template v-else-if="mode===1">
        <p>从同一份前 200 候选的第 11–50 位，优先选择最近八个正反馈视频的作者作品，其次按原名次选择。{{key==='fixed'?'有候选就前移。':'仅熟悉作者或与至少两个兴趣视频有近期共现时前移。'}}</p>
        <div class="protect-flow">
          <div v-for="(label,k) in {lists:'出榜',opportunities:'有候选',moved:'执行前移',in_list:'进入前十'}" :key="k">
            <span>{{label}}</span><strong>{{number(moves[k])}}</strong><span>份</span>
            <div><i :style="{width:100*moves[k]/moves.lists+'%'}"/></div>
          </div>
        </div>
        <section class="protect-read" aria-live="polite">
          <h3>有候选的 {{number(moves.opportunities)}} 份榜单</h3>
          <p>熟悉作者 {{number(moves.author)}} 份，其他作者中有多项共现支持 {{moves.co}} 份，证据不足 {{moves.weak}} 份。{{key==='fixed'?'固定前移保留了弱证据候选。':'弱证据候选保持原位。'}}</p>
          <p>未前移 {{number(moves.untouched)}} 份，其中 {{moves.indirect}} 份的前十仍因整批曝光分配发生变化。</p>
          <p>前移视频中有 {{moves.selected}} 个是评分目标，最终命中 {{moves.delivered}} 个，其中 {{moves.already}} 个原本也命中。</p>
        </section>
        <p>每位出榜用户每窗计一份，含没有评分目标的用户。前移至候选第 {{report.plan.positions[key]}} 位后再执行作者去重、单视频曝光限制和末位轮转。</p>
      </template>

      <template v-else>
        <p>全期结论 · {{key===report.decision.primary?'预设主比较':'探索性对照'}}{{verdict.passed?'通过全部条件':'未通过全部条件'}}。当前默认策略保持不变。</p>
        <div class="protect-rules">
          <div v-for="(label,k) in rules" :key="k"><span>{{label}}</span><b :class="{fail:!verdict.checks[k]}">{{verdict.checks[k]?'通过':k==='new_gain'&&!verdict.new_evidence.interval?'证据不足':'未通过'}}</b></div>
        </div>
        <p>{{evidenceText(verdict.new_evidence,report.plan.protection.min_changed_users)}} 全期按用户累计新增命中，配对重抽 5,000 次。</p>
        <p>每窗与全期的原目录损失率须 ≤{{cap}}%，NDCG 差的区间下限须高于 −0.10 个百分点。另要求全期总命中净增、每人新增目录净命中差的区间下限大于零。</p>
        <h3>三批累计用时与最差窗口</h3>
        <div class="table-scroll">
          <table aria-label="保护预算">
            <thead><tr><th>策略</th><th>中位 ≤6 秒</th><th>覆盖 ≥0.5%</th><th>集中 ≤60%</th><th>榜间 ≥50%</th><th>作者 ≥95%</th></tr></thead>
            <tbody><tr v-for="(g,k) in report.gates" :key="k" :class="{selected:k===key||k==='early'}">
              <th>{{title(k)}}</th><td>{{seconds(report.costs[k].median_ms)}}</td>
              <td v-for="m in ['coverage','top_share','diversity','author_ratio']" :key="m">{{pct(g.worst[m])}}</td>
            </tr></tbody>
          </table>
        </div>
        <details class="review-notes">
          <summary>计时口径与报告凭证</summary>
          <p>单线程预热后轮转三轮。各策略承担准备、索引、检索、实际重排和约束分配。排除磁盘读取、静态作者载入、摘要和评分。</p>
          <p>报告 SHA-256 · {{data.sha256}}</p>
        </details>
      </template>
    </section>
  </div>
</template>
