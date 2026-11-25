<script setup>
import { computed, ref } from 'vue'
import { Eye, UsersRound, Play, CheckCheck, Timer, Heart, ArrowUpRight, Sparkles, ChevronRight, Info, ChartNoAxesCombined, CircleHelp } from 'lucide-vue-next'
import Chart from '../components/Chart.vue'
import DataState from '../components/DataState.vue'
import ActionsSummary from '../components/ActionsSummary.vue'
import CategoryAnalysis from '../components/CategoryAnalysis.vue'
import ExposureComparison from '../components/ExposureComparison.vue'
import { useQuery, state, selectedDataset, navigateWorkspace } from '../store'
import { number,percent } from '../api'
import { evaluationAvailability,periodAxisLabel } from '../quality'
const {data,loading,error,reload} = useQuery('/overview')
const trendMetric = ref('rates')
const exposureTrendMetric = ref('avg_watch_time')
function alignExposureWindow({start,end}){state.start=start;state.end=end}
const showMultiCategory = ref(false)
const hasCategory=computed(()=>!!selectedDataset.value?.capabilities?.category)
const evaluation=computed(()=>evaluationAvailability(selectedDataset.value))
const insights=computed(()=>(data.value?.insights||[]).filter(insight=>hasCategory.value||(insight.kind!=='category'&&!String(insight.title).includes('「未分类」'))))
const icons={views:Eye,users:UsersRound,effective_rate:Play,completion_rate:CheckCheck,avg_watch_time:Timer,like_rate:Heart}
const colors=['purple','blue','teal','purple','amber','rose']
function value(k){if(k.value==null)return '—'; if(k.key.includes('rate')) return percent(k.value); return number(k.value)+(k.key==='avg_watch_time'?' s':'')}
function kpiFoot(k){if(k.key==='like_rate')return `正例 ${number(k.numerator)} / ${number(k.denominator)} 条已知标签`;if(k.key.includes('rate'))return `分母 ${number(k.denominator)} 条有效观测`;return k.key==='users'?'当前筛选下的匿名用户':k.key==='avg_watch_time'?(selectedDataset.value?.capabilities?.official_splits?'官方秒数；255 边界单独标记':'保留重播产生的观看时长'):'当前版本的已导入事件'}
const trendOption=computed(() => {
 const rows=data.value?.trend||[]
 const counts=trendMetric.value==='views'
 return {grid:{left:45,right:16,top:24,bottom:33},xAxis:{type:'category',boundaryGap:false,data:rows.map(x=>x.period),axisLine:{show:false},axisTick:{show:false},axisLabel:{margin:16,formatter:v=>periodAxisLabel(v,data.value?.dataset?.time_granularity)}},yAxis:{type:'value',min:0,...(!counts?{max:100}:{}),axisLabel:{formatter:counts?'{value}':'{value}%'},splitLine:{lineStyle:{color:state.dark?'#29334c':'#eef1f6',type:'dashed'}}},series:counts?[{name:'交互量',type:'line',data:rows.map(x=>x.views),smooth:0.25,symbolSize:6,lineStyle:{width:3},areaStyle:{color:state.dark?'rgba(104,96,239,.18)':'rgba(104,96,239,.08)'}}]:[{name:'有效观看率',type:'line',data:rows.map(x=>x.effective_rate==null?null:+(x.effective_rate*100).toFixed(2)),smooth:0.25,symbol:'circle',symbolSize:6,lineStyle:{width:3},areaStyle:{color:state.dark?'rgba(104,96,239,.18)':'rgba(104,96,239,.06)'}},{name:'近似完播率',type:'line',data:rows.map(x=>x.completion_rate==null?null:+(x.completion_rate*100).toFixed(2)),smooth:0.25,symbolSize:5,lineStyle:{width:2.5}}]}
})
const categoryOption=computed(() => {
 const rows=[...(data.value?.categories||[])].sort((a,b)=>b.views-a.views).slice(0,7).reverse()
 return {grid:{left:92,right:53,top:4,bottom:8},xAxis:{type:'value',show:false},yAxis:{type:'category',data:rows.map(x=>x.name),axisLine:{show:false},axisTick:{show:false},axisLabel:{width:78,overflow:'truncate',fontSize:12}},tooltip:{trigger:'axis',renderMode:'richText'},series:[{name:'交互量',type:'bar',data:rows.map(x=>x.views),barWidth:13,itemStyle:{borderRadius:[0,4,4,0],color:'#8983f4'},showBackground:true,backgroundStyle:{color:state.dark?'#252f48':'#f4f5fa',borderRadius:4},label:{show:true,position:'right',color:state.dark?'#aeb9d0':'#7d879b',fontSize:11}}]}
})
const funnelMax=computed(() => Math.max(...(data.value?.funnel||[]).map(x=>x.value),1))
</script>
<template>
  <DataState v-if="loading||error||!data" :loading="loading" :error="error" :empty="!data" @retry="reload"/>
  <template v-else>
    <section class="kpi-strip" aria-label="核心指标"><button v-for="(kpi,index) in data.kpis" :key="kpi.key" class="kpi-item" @click="state.metric=kpi"><div class="kpi-label"><span :class="['metric-icon',colors[index%colors.length]]"><component :is="icons[kpi.key]||Eye" :size="15"/></span>{{kpi.label}}<CircleHelp class="kpi-help" :size="12"/></div><strong>{{value(kpi)}}</strong><span class="kpi-foot">{{kpiFoot(kpi)}}<ChevronRight :size="11"/></span></button></section>
    <ActionsSummary/>
    <ExposureComparison v-if="data.exposure_comparison" v-model:metric="exposureTrendMetric"
      :rows="data.exposure_comparison" :daily="data.exposure_daily" :shared-window="data.exposure_shared_window" :threshold="state.threshold"
      @align="alignExposureWindow"/>
    <div v-if="!hasCategory || state.dataset==='shortvideo'" class="category-analysis-toggle"><button v-if="hasCategory" class="text-btn" :aria-expanded="showMultiCategory" @click="showMultiCategory=!showMultiCategory">{{showMultiCategory?'收起根分类多标签统计':'查看根分类多标签统计'}}</button><span v-else class="muted">当前数据源未提供内容分类，不支持多分类统计。</span></div>
    <CategoryAnalysis v-if="showMultiCategory && hasCategory && state.dataset==='shortvideo'"/>
    <div class="dashboard-main-grid">
      <section class="panel trend-panel"><div class="panel-heading"><div><h2>观看表现趋势 <span class="pill quiet">{{data.dataset.time_granularity==='week'?'按周统计':'按日统计'}}</span></h2><p>观察有效观看与近似完播的变化</p></div><div class="segmented"><button :class="{active:trendMetric==='rates'}" @click="trendMetric='rates'">观看率</button><button :class="{active:trendMetric==='views'}" @click="trendMetric='views'">交互量</button></div></div><div class="chart-legend"><span v-if="trendMetric==='rates'"><i style="background:var(--chart-1)"></i>有效观看率</span><span v-if="trendMetric==='rates'"><i style="background:var(--chart-2)"></i>近似完播率</span><span v-else><i style="background:var(--chart-1)"></i>已导入交互量</span></div><Chart :option="trendOption" :height="278" label="按时间统计的有效观看率和近似完播率趋势"/><div class="panel-footnote"><Info :size="13"/>近似完播：观看时长 / 视频时长 ≥ {{Math.round(state.threshold*100)}}%；样本分布变化也会影响指标。</div></section>
      <section class="panel behavior-structure"><div class="panel-heading"><div><h2>用户行为结构</h2><p>从观看到互动，看见行为深度</p></div><Eye :size="19" class="muted"/></div><div class="behavior-bars"><div v-for="(item,index) in data.funnel" :key="item.name" class="behavior-row"><div><span><i :style="{background:['var(--chart-1)','var(--chart-1)','var(--chart-2)','var(--chart-3)','var(--chart-4)'][index%5]}"></i>{{item.name}}</span><strong>{{number(item.value)}}</strong></div><div class="behavior-track"><span :style="{width:`${item.value/funnelMax*100}%`,background:['var(--chart-1)','var(--chart-1)','var(--chart-2)','var(--chart-3)','var(--chart-4)'][index%5]}"></span></div><small>占全部交互 {{percent(data.total_rows>0?item.value/data.total_rows:null)}}</small></div></div><div class="panel-footnote">各类行为存在交集，不构成严格转化漏斗。</div></section>
    </div>
    <div class="dashboard-bottom-grid"><section class="panel"><div class="panel-heading"><div><h2>内容分类表现</h2><p>{{hasCategory?'按已观测交互量查看内容曝光结构':'内容分类字段未提供'}}</p></div><button class="text-btn" @click="navigateWorkspace('behaviors')">探索明细 <ChevronRight :size="14"/></button></div><Chart v-if="hasCategory" :option="categoryOption" :height="248" label="各内容类别的交互量排名"/><div v-else class="inline-empty">当前数据源未提供内容分类字段，暂不推断内容主题或用户兴趣。可在行为明细中查看视频 ID 与观看记录。</div></section><section class="panel insights-panel"><div class="panel-heading"><div><h2><Sparkles :size="17" class="purple-text"/>数据洞察</h2><p>来自当前样本的描述性观察</p></div><span class="pill purple">自动归纳</span></div><div class="insight-list"><article v-for="(insight,index) in insights" :key="index"><span :class="['insight-mark',index%2?'teal':'purple']"><ChartNoAxesCombined v-if="index%2" :size="16"/><ArrowUpRight v-else :size="16"/></span><div><h3>{{insight.title}}</h3><p>{{insight.body}}</p></div></article><div v-if="!insights.length" class="inline-empty">当前筛选样本不足，暂不生成洞察。</div></div><button class="insight-link" @click="navigateWorkspace('bias')">深入探索视频时长偏差 <ArrowUpRight :size="16"/></button></section></div>
    <div class="research-note"><div class="research-note-icon"><FlaskConicalFallback/></div><div><strong>让推荐效果，拥有可解释的答案</strong><p>{{evaluation.supported?'从热门推荐基线开始，使用统一的时间划分与候选集评估算法。':evaluation.reason}}</p></div><button class="btn" @click="navigateWorkspace('experiments')">进入推荐实验室 <ChevronRight :size="15"/></button></div>
  </template>
</template>

<script>
import { FlaskConical as FlaskConicalFallback } from 'lucide-vue-next'
export default {components:{FlaskConicalFallback}}
</script>

