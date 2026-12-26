<script setup>
import { computed, ref } from 'vue'
import { Table2, Eye, UsersRound, Play, CheckCheck, Timer, FlaskConical, Heart, ArrowUpRight, Sparkles, ChevronRight, Info, ChartNoAxesCombined, CircleHelp } from 'lucide-vue-next'
import OverviewInsight from '../components/OverviewInsight.vue'
import Chart from '../components/Chart.vue'
import DataState from '../components/DataState.vue'
import WatchBreakdown from '../components/WatchBreakdown.vue'
import MetricTrend from '../components/MetricTrend.vue'
import ActionsSummary from '../components/ActionsSummary.vue'
import CategoryAnalysis from '../components/CategoryAnalysis.vue'
import ExposureComparison from '../components/ExposureComparison.vue'
import { useQuery, state, selectedDataset, resetFilters, navigateWorkspace } from '../store'
import { number,percent } from '../api'
import { evaluationAvailability,periodAxisLabel } from '../quality'
const {data,loading,error,reload} = useQuery('/overview',()=>({include_actions:true}))
const trendMetric = ref('combined')
const exposureTrendMetric = ref('avg_watch_time')
function alignExposureWindow({start,end}){state.start=start;state.end=end}
const showMultiCategory = ref(false)
const hasCategory=computed(()=>!!selectedDataset.value?.capabilities?.category)
const evaluation=computed(()=>evaluationAvailability(selectedDataset.value))
const insights=computed(()=>(data.value?.insights||[]).filter(insight=>hasCategory.value||(insight.kind!=='category'&&!String(insight.title).includes('「未分类」'))))
const icons={views:Eye,users:UsersRound,effective_rate:Play,completion_rate:CheckCheck,avg_watch_time:Timer,like_rate:Heart}
const colors=['purple','blue','purple','teal','amber','rose']
function value(k){if(k.value==null)return '—'; if(k.key.includes('rate')) return percent(k.value); return number(k.value)+(k.key==='avg_watch_time'?' s':'')}
function kpiFoot(k){if(k.key==='like_rate')return `点赞 ${number(k.numerator)} / ${number(k.denominator)}`;if(k.key.includes('rate'))return `${number(k.denominator)} 条可计算`;return k.key==='users'?'去重匿名用户':k.key==='avg_watch_time'?(selectedDataset.value?.capabilities?.official_splits?'官方秒数，标记 255 边界':'保留重播产生的观看时长'):state.dataset==='shortvideo'?'筛选后的曝光数':'筛选后的观测行数'}
const topCategories = computed(()=>[...(data.value?.categories||[])].sort((a,b)=>b.views-a.views).slice(0,7))
function drill(name) {
  navigateWorkspace('behaviors', state.dataset, {category:name})
}
function inspectPeriod(index) {
  const period = data.value?.trend[index]?.period
  if (!period) return
  const scope = period.startsWith('week_') ? {week:Number(period.slice(-2))} : {start:period, end:period}
  navigateWorkspace('behaviors', state.dataset, scope)
}
const trendOption = computed(() => {
  const rows = data.value?.trend || []
  const mixed = trendMetric.value === 'combined'
  const counts = trendMetric.value === 'views'
  const gridLines = {lineStyle:{color:'#eef1f6',type:'dashed'}}
  const amount = {type:'value',min:0,splitLine: mixed ? {show:false} : gridLines,
    axisLabel:{formatter:v=>v>=10000?number(v/10000)+'万':number(v)}}
  const rates = {type:'value',min:0,max:100,axisLabel:{formatter:'{value}%'},splitLine:gridLines}
  const lines = [['effective_rate','有效观看率','#6860ef'],['completion_rate','近似完播率','#21a995']]
    .map(([key,name,color])=>({
      name,type:'line',data:rows.map(x=>x[key]==null?null:+(x[key]*100).toFixed(2)),
      tooltip:{valueFormatter:v=>v==null?'—':v+'%'},smooth:0.18,symbol:'circle',symbolSize:7,
      lineStyle:{width:3},itemStyle:{color,borderColor:'#fff',borderWidth:1.4},
      areaStyle:mixed?undefined:{color:'rgba(104,96,239,.06)'},
    }))
  const volume = {name:'交互量',type:'bar',data:rows.map(x=>x.views),barMaxWidth:38,
    yAxisIndex:mixed?1:0,itemStyle:{borderRadius:[5,5,0,0],color:mixed?'var(--chart-volume)':'#6860ef'}}
  return {
    grid:{left:8,right:12,top:18,bottom:12,containLabel:true},
    xAxis:{type:'category',boundaryGap:true,data:rows.map(x=>x.period),axisLine:{show:false},axisTick:{show:false},
      axisLabel:{hideOverlap:true,margin:14,formatter:v=>periodAxisLabel(v,data.value?.dataset?.time_granularity)}},
    yAxis:mixed?[rates,amount]:counts?amount:rates,
    series:mixed?[volume,...lines]:counts?[volume]:lines,
  }
})
const trendTable = ref(false)
const peak = computed(()=>(data.value?.trend || []).reduce((best,row)=>
  !best || row.views>best.views ? row : best, null))
</script>
<template>
  <DataState v-if="loading||error||!data" :loading="loading" :error="error" :empty="!data" @retry="reload"/>
  <div v-else-if="!data.total_rows" class="empty-state">
    <Eye :size="30"/><h3>当前范围内没有观测</h3>
    <button class="btn" @click="resetFilters">查看全部数据</button>
  </div>
  <template v-else>
    <OverviewInsight :snapshot="{id:data.dataset.id,version:data.dataset.version,rows:data.total_rows}"/>
    <section class="kpi-strip" aria-label="核心指标"><button v-for="(kpi,index) in data.kpis" :key="kpi.key" class="kpi-item" @click="state.metric=kpi"><div class="kpi-label"><span :class="['metric-icon',colors[index%colors.length]]"><component :is="icons[kpi.key]||Eye" :size="15"/></span>{{kpi.label}}<CircleHelp class="kpi-help" :size="12"/></div><strong>{{value(kpi)}}</strong>
      <MetricTrend :samples="data.trend" :metric="kpi.key"/>
      <span class="kpi-foot">{{kpiFoot(kpi)}}<ChevronRight :size="11"/></span></button></section>
    <div class="dashboard-main-grid">
      <section class="panel trend-panel">
        <div class="panel-heading">
          <div><h2>观看趋势 <span class="pill quiet">{{data.dataset.time_granularity==='week'?'按周':'按日'}}</span></h2></div>
          <div v-if="!trendTable" class="segmented" role="group" aria-label="趋势指标">
            <button v-for="(label,key) in {combined:'综合',rates:'观看率',views:'交互量'}" :key="key"
              :aria-pressed="trendMetric===key" :class="{active:trendMetric===key}" @click="trendMetric=key">{{label}}</button>
          </div>
          <button class="text-btn switch-trend" @click="trendTable=!trendTable">
            <ChartNoAxesCombined v-if="trendTable" :size="15"/><Table2 v-else :size="15"/>
            {{trendTable?'返回趋势图':'查看趋势表'}}
          </button>
        </div>
        <div v-if="trendTable" class="table-scroll trend-data" tabindex="0" role="region" aria-label="观看趋势数据">
          <table>
            <thead><tr><th>时段</th><th class="numeric">交互量</th><th class="numeric">有效观看率</th><th class="numeric">近似完播率</th><th>明细</th></tr></thead>
            <tbody><tr v-for="(row,i) in data.trend" :key="row.period">
              <td>{{row.period}}</td><td class="numeric">{{number(row.views)}}</td>
              <td class="numeric">{{percent(row.effective_rate)}}</td><td class="numeric">{{percent(row.completion_rate)}}</td>
              <td><button class="text-btn" :aria-label="row.period+' 行为日志'" @click="inspectPeriod(i)">行为日志 <ChevronRight :size="14"/></button></td>
            </tr></tbody>
          </table>
        </div>
        <template v-else>
          <div class="chart-legend">
            <template v-if="trendMetric!=='views'"><span><i style="background:var(--chart-1)"></i>有效观看率</span>
              <span><i style="background:var(--chart-2)"></i>近似完播率</span></template>
            <span v-if="trendMetric!=='rates'"><i :style="{background:trendMetric==='combined'?'var(--chart-volume)':'var(--chart-1)'}"></i>交互量{{trendMetric==='combined'?'（右轴）':''}}</span>
          </div>
          <Chart :option="trendOption" :height="268" label="所选时段观看表现趋势" @select="inspectPeriod"/>
        </template>
        <div class="panel-footnote">
          <template v-if="peak"><Info :size="14"/>交互峰值 {{peak.period}} · {{number(peak.views)}} 次</template>
          <select v-if="!trendTable" aria-label="查看时段明细" value="" @change="inspectPeriod(Number($event.target.value))">
            <option value="" disabled>查看时段明细</option>
            <option v-for="(row,i) in data.trend" :key="row.period" :value="i">{{row.period}}</option>
          </select>
        </div>
      </section>
      <section class="panel behavior-structure">
        <div class="panel-heading"><h2>观看与互动</h2><button class="text-btn" @click="navigateWorkspace('bias')">调整阈值 <ChevronRight :size="14"/></button></div>
        <WatchBreakdown :kpis="data.kpis" :events="data.funnel" :total="data.total_rows" @inspect="state.metric=$event"/>
        <div class="panel-footnote">右列为各行为占总观测的比例，行为可重叠。</div>
      </section>
    </div>
    <ActionsSummary :actions="data.actions"/>
    <ExposureComparison v-if="data.exposure_comparison" v-model:metric="exposureTrendMetric"
      :rows="data.exposure_comparison" :aligned="data.exposure_aligned" :daily="data.exposure_daily" :shared-window="data.exposure_shared_window" :threshold="state.threshold"
      @align="alignExposureWindow"/>
    <div v-if="!hasCategory || state.dataset==='shortvideo'" class="category-analysis-toggle"><button v-if="hasCategory" class="text-btn" :aria-expanded="showMultiCategory" @click="showMultiCategory=!showMultiCategory">{{showMultiCategory?'收起根分类多标签统计':'查看根分类多标签统计'}}</button><span v-else class="muted">当前数据源未提供内容分类，不支持多分类统计。</span></div>
    <CategoryAnalysis v-if="showMultiCategory && hasCategory && state.dataset==='shortvideo'"/>
    <div class="dashboard-bottom-grid"><section class="panel"><div class="panel-heading"><div><h2>内容分类表现</h2><p>{{hasCategory?'按已观测交互量查看内容曝光结构':'内容分类字段未提供'}}</p></div><button class="text-btn" @click="navigateWorkspace('behaviors')">探索明细 <ChevronRight :size="14"/></button></div><div v-if="hasCategory" class="rank-list">
        <button v-for="(row,i) in topCategories" :key="row.name" @click="drill(row.name)" :title="'查看 '+row.name+' 的行为日志'">
          <small>{{String(i+1).padStart(2,'0')}}</small><span>{{row.name}}</span>
          <i><b :style="{width:100*row.views/topCategories[0].views+'%'}"/></i>
          <strong>{{number(row.views)}}</strong><ChevronRight :size="14"/>
        </button>
      </div><div v-else class="inline-empty">当前数据源未提供内容分类字段，暂不推断内容主题或用户兴趣。可在行为明细中查看视频 ID 与观看记录。</div></section><section class="panel insights-panel"><div class="panel-heading"><div><h2><Sparkles :size="17" class="purple-text"/>样本特征</h2><p>当前筛选下的整体分布</p></div></div><div class="insight-list"><article v-for="(insight,index) in insights" :key="index"><span :class="['insight-mark',index%2?'teal':'purple']"><ChartNoAxesCombined v-if="index%2" :size="16"/><ArrowUpRight v-else :size="16"/></span><div><h3>{{insight.title}}</h3><p>{{insight.body}}</p></div></article><div v-if="!insights.length" class="inline-empty">当前筛选样本不足，暂不生成洞察。</div></div><button class="insight-link" @click="navigateWorkspace('bias')">深入探索视频时长偏差 <ArrowUpRight :size="16"/></button></section></div>
    <div class="research-note"><div class="research-note-icon"><FlaskConical/></div><div><strong>对照推荐策略的离线效果</strong><p>{{evaluation.supported?'从热门推荐基线开始，使用统一的时间划分与候选集评估算法。':evaluation.reason}}</p></div><button class="btn" @click="navigateWorkspace('experiments')">进入推荐实验室 <ChevronRight :size="15"/></button></div>
  </template>
</template>

<style scoped>
.trend-data {margin-top:16px;max-height:308px;overflow:auto}
.trend-panel .trend-data :is(th,td) {height:37px;padding:4px 12px}
.trend-data th {position:sticky;top:0;z-index:1}
.trend-panel .panel-heading {min-height:62px;flex-wrap:wrap;gap:12px}
.trend-panel .panel-heading>div:first-child {margin-right:auto}
.trend-panel .switch-trend {min-height:32px}
.trend-panel select {background:var(--surface);color:var(--accent);border:0;font-size:12px;margin-left:auto}
</style>
