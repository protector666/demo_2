<script setup>
import { computed, nextTick, ref } from 'vue'
import { Check, ChevronRight, RotateCcw, SlidersHorizontal, X } from 'lucide-vue-next'
import { number } from '../../api'
import { points } from '../../diagnostics'
import { rankingPercent } from '../../experiments'
import { defaults, decisionFor, phases, windowPlot } from '../../windowDecision'
import SparseAudit from './SparseAudit.vue'
import './windowDecision.css'

const props=defineProps({report:{type:Object,required:true}})
const plan=computed(()=>props.report.plan)
const fixed=computed(()=>defaults(plan.value))
const editing=ref(false), draft=ref({...fixed.value})
const fixedResult=computed(()=>decisionFor(props.report,fixed.value))
const trial=computed(()=>decisionFor(props.report,draft.value))
const active=computed(()=>editing.value&&trial.value?draft.value:fixed.value)
const result=computed(()=>editing.value&&trial.value?trial.value:fixedResult.value)
const plot=computed(()=>windowPlot(props.report,active.value.gain))
const total=computed(()=>props.report.windows.reduce((n,w)=>n+w.users,0))
const selected=ref(0)
const day=computed(()=>props.report.windows[selected.value])
const exception=computed(()=>{
  for(const [i,w] of props.report.windows.entries()){
    const seed=w.metrics.ndcg.seeds.find(s=>s.delta<=0)
    if(seed) return {i,date:w.date.slice(5),...seed}
  }
  return null
})
const detail=ref(null)
async function revealException(){
  selected.value=exception.value.i
  await nextTick()
  detail.value?.focus({preventScroll:true})
  detail.value?.scrollIntoView({block:'center'})
}
const ci=m=>m.interval?'['+m.interval.map(points).join(', ')+']':'未估计'
const cost=(n,key)=>n.toFixed(key==='amortized_ms'?4:2)
function reset(){
  draft.value={...fixed.value}
}
function toggle(){
  reset()
  editing.value=!editing.value
}
</script>

<template>
  <section class="panel window-study">
    <header class="review-head">
      <div>
        <h2>收益值得额外计算吗？</h2>
        <p>{{number(report.cohort.selected)}} 人按日期分成三组，{{number(total)}} 人符合评估条件。多行为 BPR 对比热门推荐。</p>
      </div>
      <button class="btn" :aria-expanded="editing" @click="toggle">
        <SlidersHorizontal :size="15"/>{{editing?'结束试算':'试算收益与预算'}}
      </button>
    </header>
    <div class="window-verdict">
      <div>
        <span>锁定结论</span>
        <strong>{{report.decision.review?'进入人工复核':'保留当前策略'}}</strong>
        <p>{{fixedResult.reason}}</p>
      </div>
      <div>
        <span>等权 NDCG@10 变化</span>
        <strong>{{points(report.pooled.ndcg.delta)}} <small>个百分点</small></strong>
        <p>95% 区间 {{ci(report.pooled.ndcg)}}</p>
      </div>
      <div class="window-gates">
        <p :class="{pass:fixedResult.meaningful}"><component :is="fixedResult.meaningful?Check:X"/>下界{{fixedResult.meaningful?'达到':'未达到'}} +{{fixed.gain.toFixed(2)}} 个百分点</p>
        <p :class="{pass:fixedResult.consistent}"><component :is="fixedResult.consistent?Check:X"/>正向 {{fixedResult.positive}} / 9
          <button v-if="exception" class="exception-link" @click="revealException">{{exception.date}} · 种子 {{exception.seed}}</button>
        </p>
        <p :class="{pass:fixedResult.within===fixedResult.checks}"><component :is="fixedResult.within===fixedResult.checks?Check:X"/>预算达标 {{fixedResult.within}} / {{fixedResult.checks}}</p>
      </div>
    </div>

    <div v-if="editing" class="window-scenario">
      <div class="window-fields">
        <label>最低收益（百分点）<input type="number" min="0" max="100" step="0.01" v-model.number="draft.gain"/></label>
        <label v-for="p in phases" :key="p.key">{{p.label}}上限（{{p.unit}}）<input type="number" min="0" :step="p.key==='amortized_ms' ? 0.1 : 100" v-model.number="draft[p.key]"/></label>
        <button class="text-btn" @click="reset"><RotateCcw :size="14"/> 恢复预设</button>
      </div>
      <p v-if="!trial" role="alert">请输入 0 至 100 的收益和大于零的预算。图表已回到锁定方案。</p>
      <p v-else aria-live="polite"><b>临时试算 · {{trial.review?'可复核':'未通过'}}。</b>{{trial.reason}}，预算达标 {{trial.within}} / {{trial.checks}}。仅更新下方图表，锁定结论和下载文件保持原值。</p>
    </div>

    <div class="review-scope">
      <h3>逐日收益 <span>· 选择日期查看当日证据</span></h3>
      <p class="window-key"><i/>零点 <i/>收益门槛 +{{active.gain}} 个百分点</p>
    </div>
    <div class="window-chart" role="group" aria-label="各窗口的 NDCG 差值与区间">
      <div class="window-line window-label">
        <span>测试日</span><span>合格用户</span>
        <span class="window-axis"><span>{{plot.min.toFixed(1)}}</span>百分点<span>+{{plot.max.toFixed(1)}}</span></span>
        <span>平均差值</span><span>95% 配对区间</span><span>预算达标</span>
      </div>
      <component v-for="(r,i) in plot.rows" :is="r.date?'button':'div'" :key="r.date||'combined'"
        class="window-line" :class="{combined:!r.date,loss:r.delta<0}"
        :aria-pressed="r.date?i===selected:undefined" @click="r.date&&(selected=i)">
        <b><ChevronRight v-if="r.date" :size="13"/>{{r.date?r.date.slice(5):'三日等权'}}</b>
        <span>{{number(r.date?report.windows[i].users:total)}}</span>
        <span class="window-axis window-band" aria-hidden="true">
          <i class="window-zero" :style="{left:plot.zero+'%'}"/>
          <i class="window-threshold" :style="{left:plot.gate+'%'}"/>
          <i v-if="r.interval" class="window-ci" :style="{left:r.left+'%',width:r.width+'%'}"/>
          <i class="window-dot" :style="{left:r.x+'%'}"/>
        </span>
        <strong>{{points(r.delta)}}</strong><span>{{ci(r)}}</span>
        <span>{{r.date?result.costs[i].filter(c=>c.passed).length+' / 3':result.within+' / '+result.checks}}</span>
      </component>
    </div>
    <p>点为三种子的平均差值，横线为按用户配对的 95% 区间。先按人平均，再在各日内分别重采样 {{number(plan.interval.samples)}} 次，三日各占三分之一。</p>

    <section class="window-detail" ref="detail" :key="day.date" tabindex="-1" aria-live="polite">
      <div class="review-scope">
        <h3>{{day.date}} <span>· {{number(day.candidates)}} 个候选，{{number(day.targets)}} 个目标</span></h3>
        <p>按人平均后提高 {{day.metrics.ndcg.gained}} 人，下降 {{day.metrics.ndcg.lost}} 人，持平 {{day.metrics.ndcg.tied}} 人</p>
      </div>
      <div class="window-pair">
        <div>
          <div class="window-metrics window-label"><span>种子</span><span>热门</span><span>多行为</span><span>差值（百分点）</span></div>
          <div class="window-metrics" v-for="s in day.metrics.ndcg.seeds" :key="s.seed">
            <b>{{s.seed}}</b><span>{{rankingPercent(day.metrics.ndcg.base)}}</span><span>{{rankingPercent(s.value)}}</span><b :class="{over:s.delta<=0}">{{points(s.delta)}}</b>
          </div>
          <p>探索性差值（百分点）<br/>Recall@10 {{points(day.metrics.recall.delta)}}　Precision@10 {{points(day.metrics.precision.delta)}}</p>
        </div>
        <div>
          <div class="window-cost window-label"><span>中位数</span><span>热门</span><span>多行为</span><span>上限</span><span>结果</span></div>
          <div class="window-cost" v-for="item in result.costs[selected]" :key="item.key">
            <b>{{item.label}}</b><span>{{cost(item.base,item.key)}}</span><span>{{cost(item.value,item.key)}}</span><span>{{item.cap}}</span>
            <b :class="item.passed?'pass':'over'">{{item.passed?'达标':'超出'}}</b>
          </div>
          <p>耗时单位为毫秒。摊销为整批排序中位数除以 {{day.users}} 人，未测单请求延迟。</p>
        </div>
      </div>

      <details class="review-notes">
        <summary>核对 {{day.date}} 的训练边界、计时原值和指纹</summary>
        <p>UTC+8 当日零点预测未来 24 小时。此前 {{number(day.split.rows.train)}} 次曝光形成目录与已见记录，最后 {{number(day.split.buffered_rows)}} 次位于 6 小时缓冲期，反馈已屏蔽。测试 {{number(day.split.rows.test)}} 条，之后的 {{number(day.split.later_rows)}} 条不使用。</p>
        <p>种子 {{plan.timing.seed}}，数值库单线程，每个模型预热一次。六轮轮换顺序，每次重新拟合并排序，榜单经指纹核对。下表为毫秒，顺序为拟合 / 整批排序。</p>
        <div class="table-scroll">
          <table aria-label="逐轮拟合与排序">
            <thead><tr><th>轮次</th><th>先运行</th><th>后运行</th></tr></thead>
            <tbody><tr v-for="(batch,i) in day.timing.rounds" :key="i">
              <th>{{i+1}}</th><td v-for="run in batch" :key="run.model">{{run.model==='multi'?'多行为':'热门'}}　{{(run.fit_ns/1e6).toFixed(3)}} / {{(run.rank_ns/1e6).toFixed(3)}}</td>
            </tr></tbody>
          </table>
        </div>
        <p>快照 {{day.snapshot_sha256}}</p><p>协议 {{day.fingerprint}}</p>
        <p>候选 {{day.candidate_sha256}}</p><p>目标与时间 {{day.targets_sha256}}</p>
      </details>
    </section>
    <SparseAudit :day="day"/>
    <div class="review-method">
      <div>
        <h3>为何设定这些门槛？</h3>
        <p>每千名合格用户累计增加 1 个 NDCG 单位，对应平均 +0.10 个百分点。拟合与排序的中位数预算分别为 6 秒和 1 秒，排序每人最多摊销 1.2 毫秒。均为本地研究假设，未折算商业收益。</p>
        <p>每日至少 {{plan.minimum_users_per_window}} 人且差值有波动，九组差值都为正、等权区间下界达到门槛、九项预算全部达标才进入人工复核。</p>
      </div>
      <div>
        <h3>能推断未来的表现吗？</h3>
        <p>排除旧快照与上次抽样池共 {{number(report.cohort.excluded)}} 人，三组用户互不重叠。合格用户至少有两个不同训练正例和一个测试目标。日期与用户同时变化，无法单独归因于时间。仅来自同一周，不能据此预测未来月份。</p>
        <p>区间只反映固定日期和种子下的用户波动。计时不含文件读写、标签准备和指标计算，后台负载未隔离。</p>
      </div>
    </div>
  </section>
</template>
