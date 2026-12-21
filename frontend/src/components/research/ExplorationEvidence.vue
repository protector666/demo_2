<script setup>
import { computed, ref } from 'vue'
import { number, percent } from '../../api'
import { rankingPercent } from '../../experiments'
import { intervalScale, intervalPosition, policyNames, bands, cohorts, outcomes, points, intervalVerdict, selectCell } from '../../exploration'
import ResearchTabs from './ResearchTabs.vue'

const props = defineProps({report:Object, period:Object, cell:Object, policy:String})
defineEmits(['choose'])
const mode = ref('cold')
const sections = [['cold','冷启动分组'],['stable','样本与种子'],['intervals','配对区间'],['rules','评估口径']]
const result = computed(()=>props.cell.models[props.policy])
const accuracyOnly = ref(true)
const intervals = computed(()=>{
  const paired = result.value.paired
  return accuracyOnly.value ? {ndcg:paired.ndcg,recall:paired.recall} : paired
})
const scale = computed(()=>intervalScale(intervals.value))
const position = value=>intervalPosition(value,scale.value)
const flow = computed(()=>props.period.flow)
const metrics = {ndcg:'NDCG@10',recall:'Recall@10',coverage:'目录覆盖率',diversity:'类别多样性'}
const metric = ref('ndcg')
const ratio = (n,d)=>d?percent(n/d):'—'
const bandTotal = computed(()=>Object.values(props.period.catalog).reduce((a,b)=>a+b,0))
const stamp = seconds=>new Date((seconds+28800)*1000).toISOString().slice(0,16).replace('T',' ')
const value = (budget,seed)=>selectCell(props.period,budget,seed).models[props.policy][metric.value]
</script>

<template>
  <section class="evidence" aria-label="策略复核">
    <ResearchTabs v-model="mode" :items="sections" label="策略复核分区"/>
    <section class="panel">
      <template v-if="mode==='cold'">
        <header><h3>从正反馈到可推荐目标</h3><span>{{policyNames[policy]}} · {{period.date}}</span></header>
        <p class="flow">
          <span>正反馈 <b>{{number(flow.positive)}}</b></span>
          <span>− 当时不在目录 {{number(flow.unavailable)}}</span>
          <span>− 已曝光 {{number(flow.seen)}}</span>
          <span>− 重复目标 {{number(flow.duplicate)}}</span>
          <strong>＝ {{number(flow.eligible)}} 个目标</strong>
        </p>
        <div v-if="result.users" class="bias-readout">
          <b>头部曝光偏差</b>
          <span>头部占可评估目标的 {{ratio(result.bands.head.targets,result.targets)}}，占榜单位置的 {{ratio(result.bands.head.slots,result.slots)}}。</span>
          <strong>相差 {{points(result.head_gap)}} 个百分点</strong>
        </div>
        <div class="split">
          <div class="table-scroll" tabindex="0" role="region" aria-label="视频分组">
            <table>
              <thead><tr><th>视频分组</th><th>目录数</th><th>目标数</th><th>榜单占比</th><th>命中数</th><th>组内召回</th></tr></thead>
              <tbody><tr v-for="(label,key) in bands" :key="key">
                <td><i :style="{background:'var(--'+key+')'}"/>{{label}}</td>
                <td>{{number(period.catalog[key])}}</td><td>{{number(result.bands[key].targets)}}</td>
                <td>{{ratio(result.bands[key].slots,result.slots)}}</td>
                <td>{{number(result.bands[key].hits)}}</td><td>{{rankingPercent(result.bands[key].recall)}}</td>
              </tr></tbody>
            </table>
            <p>新入池指训练截止后、推荐前 6 小时内首次观测的视频。组内召回按命中目标数除以该组目标数计算。</p>
          </div>
          <div class="table-scroll" tabindex="0" role="region" aria-label="用户分组">
            <table>
              <thead><tr><th>用户历史</th><th>人数</th><th>目标数</th><th>热门 NDCG</th><th>所选 NDCG</th></tr></thead>
              <tbody><tr v-for="(label,key) in cohorts" :key="key">
                <td>{{label}}</td><td>{{number(cell.groups[key].users)}}</td>
                <td>{{number(cell.groups[key].targets)}}</td>
                <td>{{rankingPercent(cell.groups[key].models.popular.ndcg)}}</td>
                <td>{{rankingPercent(cell.groups[key].models[policy].ndcg)}}</td>
              </tr></tbody>
            </table>
            <p>按推荐前曝光和完整训练期不同正例视频数分组。仅计有可评估目标的用户，未见用户指推荐前无曝光。</p>
          </div>
        </div>
      </template>
      <template v-else-if="mode==='stable'">
        <header><h3>{{policyNames[policy]}} 的稳定性</h3>
          <select v-model="metric" aria-label="稳定性指标">
            <option v-for="(label,key) in metrics" :key="key" :value="key">{{label}}</option>
          </select>
        </header>
        <div class="split">
          <div class="table-scroll" tabindex="0" role="region" aria-label="样本规模和种子敏感性">
            <table><thead><tr><th>训练反馈样本</th><th v-for="s in report.rules.seeds" :key="s">种子 {{s}}</th></tr></thead>
              <tbody><tr v-for="b in report.rules.budgets" :key="b">
                <td>{{b}}%</td>
                <td v-for="s in report.rules.seeds" :key="s">
                  <button :aria-pressed="cell.seed===s&&cell.budget===b" :aria-label="b+'% 种子 '+s+'，'+rankingPercent(value(b,s))"
                    @click="$emit('choose',{budget:b,seed:s})">{{rankingPercent(value(b,s))}}</button>
                </td>
              </tr></tbody>
            </table>
            <p>选择单元格同步更新上方对照。当前抽取 {{number(cell.train_users)}} 位训练用户的反馈，共 {{number(cell.train_positives)}} 条有效观看。</p>
          </div>
          <div class="table-scroll" tabindex="0" role="region" aria-label="跨日期对比">
            <table><thead><tr><th>测试日期</th><th>评估用户</th><th>热门基线</th><th>所选方案</th></tr></thead>
              <tbody><tr v-for="day in report.windows" :key="day.date">
                <td>{{day.date}}</td><td>{{number(day.users)}}</td>
                <td v-for="key in ['popular',policy]" :key="key">{{rankingPercent(selectCell(day,cell.budget,cell.seed).models[key][metric])}}</td>
              </tr></tbody>
            </table>
            <p>各日期分别冻结。用户可能跨日重复，不合并为独立样本。近期优先在全量训练下不依赖种子。</p>
          </div>
        </div>
      </template>
      <template v-else-if="mode==='intervals'">
        <header>
          <h3>{{policyNames[policy]}} 减去热门基线</h3>
          <div class="segmented" role="group" aria-label="区间显示范围">
            <button :class="{active:accuracyOnly}" :aria-pressed="accuracyOnly" @click="accuracyOnly=true">准确性</button>
            <button :class="{active:!accuracyOnly}" :aria-pressed="!accuracyOnly" @click="accuracyOnly=false">全部指标</button>
          </div>
        </header>
        <div class="table-scroll" tabindex="0" role="region" aria-label="配对区间">
          <table><thead><tr><th>指标</th><th>配对人数</th><th>差值</th><th class="zero-axis">零差值</th><th>95% 区间</th><th>区间与零的关系</th></tr></thead>
            <tbody><tr v-for="(m,key) in intervals" :key="key">
              <td>{{outcomes[key]}}</td><td>{{number(m.users)}}</td><td>{{points(m.delta)}}</td>
              <td class="zero-axis">
                <div v-if="m.ci95" class="extent" aria-hidden="true">
                  <span :style="{left:position(m.ci95[0]),right:'calc(100% - '+position(m.ci95[1])+')'}"/>
                  <i :style="{left:position(m.delta)}"/>
                </div>
                <span v-else>—</span>
              </td>
              <td>{{m.ci95?'['+m.ci95.map(points).join(', ')+']':'—'}}</td><td>{{intervalVerdict(m.ci95)}}</td>
            </tr></tbody>
          </table>
        </div>
        <p>圆点为差值，横线为 95% 区间，单位为百分点。<template v-if="scale">当前横轴范围为 ±{{(scale*100).toFixed(3)}}。</template>同窗同用户配对，按人有放回重采样 1,000 次。少于两人不估区间。位置占比在这里先按用户计算再平均。目录覆盖是整体去重值，不套用用户均值区间。</p>
      </template>
      <template v-else>
        <header><h3>推荐时刻可用哪些信息？</h3><span>UTC+8 · 左闭右开</span></header>
        <div class="scope">
          <p><b>训练</b>　{{stamp(period.fit_end)}} 前共 {{number(period.train_rows)}} 行。仅当曝光已超过 3 秒且观看超过 3 秒才累计热度正例。按训练用户嵌套抽样，曝光历史和目录保持完整。</p>
          <p><b>候选目录</b>　随后 6 小时有 {{number(period.buffer_rows)}} 条曝光，仅补充视频 ID、最近曝光时间和已看过滤。头部按训练曝光量前 20% 划分，边界同频全部纳入，本窗门槛为 {{period.head_min}} 次。其余训练视频归入长尾。</p>
          <p><b>排序</b>　热门基线按训练正例数降序、ID 升序排列。探索方案在末位给长尾与新入池视频预留位置，按用户和种子均匀无放回抽取。近期优先按最后曝光时间倒序选择。数量不足时由热门补齐。</p>
          <p><b>测试</b>　{{period.date}} 共 {{number(period.test_rows)}} 行。正反馈取观看超过 3 秒或明确点赞。按用户和视频去重，剔除目录外和已曝光视频。NDCG 与 Recall 按用户平均。实际观测截至 {{stamp(report.source.last)}}，边缘日期可能不完整。</p>
          <p><b>覆盖与偏差</b>　推荐 {{number(result.distinct)}} 个不同视频，目录共 {{number(bandTotal)}} 个。平均热度为每人榜单中视频训练曝光次数的均值，再按用户平均。类别多样性为不同主分类的视频对占比，仅统计至少两条分类已知的榜单，共 {{number(result.diversity_users)}} 位用户。</p>
          <p><b>特征边界</b>　分类只用于结果复核，采用推荐前第一次观测记录。点赞、作者粉丝量、画像、标签和测试期统计均不参与排序。新入池不代表刚发布。该独立协议只评估已观测行为，不能推断线上收益。</p>
          <p>快照版本 <code>{{report.source.version}}</code>　协议指纹 <code>{{report.fingerprint}}</code></p>
        </div>
      </template>
    </section>
  </section>
</template>

<style scoped>
.evidence {margin-top:22px}
.panel {padding-bottom:14px}
header,.flow,.bias-readout {display:flex;align-items:center;flex-wrap:wrap;gap:10px 20px}
header {justify-content:space-between;padding:18px var(--panel-pad) 12px;font-size:13px;color:var(--muted)}
header h3 {font-size:16px;color:var(--text)}
.flow {margin:0 var(--panel-pad) 16px;background:var(--subtle);padding:12px 16px;border-radius:8px}
.flow b,.flow strong {color:var(--text)}
.bias-readout {font-size:13px;color:var(--muted);margin:0 var(--panel-pad) 16px;gap:6px 14px}
.bias-readout b,.bias-readout strong {color:var(--text)}
.evidence .table-scroll .zero-axis {width:30%;min-width:140px;text-align:center;padding:0 18px}
.extent {position:relative;height:32px}
.extent:before {content:"";position:absolute;left:50%;top:0;bottom:0;border-left:1px dashed var(--muted)}
.extent span,.extent i {position:absolute;top:50%;background:var(--chart-1)}
.extent span {height:4px;border-radius:4px;transform:translateY(-50%);min-width:1px}
.extent i {height:10px;width:10px;border-radius:50%;transform:translate(-50%,-50%);box-shadow:0 0 0 2px var(--surface)}
.split {display:grid;grid-template-columns:1.05fr 1fr;gap:16px;margin:0 var(--panel-pad)}
.table-scroll {min-width:0}
.evidence .table-scroll :is(td,th) {text-align:right;padding:9px 10px;height:40px;white-space:nowrap}
.evidence .table-scroll :is(td,th):first-child {text-align:left}
i {display:inline-block;width:8px;height:8px;border-radius:2px;margin-right:6px}
p {font-size:13px;color:var(--muted);margin:10px var(--panel-pad)}
.split p {margin:10px 0}
select,td button {color:var(--text);background:var(--surface);border:1px solid var(--border);border-radius:var(--field-radius);font-size:13px;padding:7px 10px}
td button {min-width:82px;color:var(--accent)}
td button:hover,td button[aria-pressed=true] {border-color:var(--accent);background:var(--accent-soft)}
.scope b {color:var(--text)}
code {overflow-wrap:anywhere}
@media(max-width:1370px){.split {grid-template-columns:minmax(0,1fr)}}
</style>
