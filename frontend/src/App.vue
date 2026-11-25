<script setup>
import { computed, ref, onMounted, onBeforeUnmount, watch } from 'vue'
import { Activity, LayoutDashboard, Database, MousePointer2, UsersRound, FlaskConical, ChartNoAxesCombined, Files, Moon, Sun, Maximize2, Minimize2, Download, ChevronRight, RotateCw, X, BookOpen, CircleHelp, Check, Menu } from 'lucide-vue-next'
import { state, selectedDataset, refreshDatasets, refreshAll, useQuery, download, notify, resetFilters, navigateWorkspace } from './store'
import { workspaceHref } from './workspace-route'
import { number } from './api'
import Overview from './pages/Overview.vue'
import Data from './pages/Data.vue'
import Behaviors from './pages/Behaviors.vue'
import Users from './pages/Users.vue'
import Experiments from './pages/Experiments.vue'
import Bias from './pages/Bias.vue'
import Reports from './pages/Reports.vue'
import { useDialogFocus } from './components/dialog'
import SourceQuality from './components/SourceQuality.vue'
import { EXPOSURE_LABELS,KUAIRAND_DATASET,sourceQuality } from './quality'
const nav = [
  {id:'overview',label:'分析概览',icon:LayoutDashboard,description:'查看当前样本的观看、互动与内容分布。'},
  {id:'data',label:'数据管理',icon:Database,description:'统一数据口径，让每一次分析都有据可循。'},
  {id:'behaviors',label:'行为探索',icon:MousePointer2,description:'回到每一条日志，理解观看与互动。'},
  {id:'users',label:'用户画像',icon:UsersRound,description:'沿着用户的已观测内容与观看轨迹，观察行为差异。'},
  {id:'experiments',label:'推荐实验室',icon:FlaskConical,description:'在同一评估协议下，检验推荐算法的表现。'},
  {id:'bias',label:'时长偏差研究',icon:ChartNoAxesCombined,description:'观看得更久，是否意味着更感兴趣？'},
  {id:'reports',label:'报表中心',icon:Files,description:'将分析证据与实验结果整理为可追溯报表。'},
]
const components = {overview:Overview,data:Data,behaviors:Behaviors,users:Users,experiments:Experiments,bias:Bias,reports:Reports}
const activePage = computed(() => nav.find(x => x.id === state.page))
const datasetChoice = computed({
  get: () => state.dataset,
  set: id => navigateWorkspace(state.page, id),
})
const {data:overview} = useQuery('/overview')
const {data:metrics} = useQuery('/metrics')
const activeMetric = computed(() => metrics.value?.find(m => m.key === state.metric?.key) || state.metric)
const mobileMenu=ref(false), refreshing=ref(false)
const desktopMedia=window.matchMedia('(min-width:801px)')
const desktopLayout=ref(desktopMedia.matches)
const closeDesktopMenu=()=>{desktopLayout.value=desktopMedia.matches;if(desktopMedia.matches)mobileMenu.value=false}
const filtersChanged = computed(() => state.start || state.end || state.category || state.exposurePolicy || state.week!=='')
const filterable = computed(() => !['data','experiments'].includes(state.page))
const dateFilterable = computed(() => filterable.value && selectedDataset.value?.time_granularity!=='week')
watch(() => [state.dataset,state.start,state.end,state.week,state.category,state.exposurePolicy,state.threshold,state.revision], () => {state.metric=null})
watch(() => state.page, () => window.scrollTo({top:0,left:0,behavior:'auto'}), {flush:'post'})
useDialogFocus(() => !!state.metric, () => {state.metric=null})
useDialogFocus(() => mobileMenu.value, () => {mobileMenu.value=false}, '.sidebar[role="dialog"]')
async function refresh(){refreshing.value=true;try{await refreshAll();notify('数据已刷新')}catch(e){notify(e.message)}finally{refreshing.value=false}}
onMounted(async () => {desktopMedia.addEventListener('change',closeDesktopMenu);try{await refreshDatasets()}catch(e){notify('请先启动后端服务：'+e.message)}})
onBeforeUnmount(()=>desktopMedia.removeEventListener('change',closeDesktopMenu))
function navigate(page){navigateWorkspace(page);mobileMenu.value=false}
</script>
<template>
  <div class="app" :class="{dark:state.dark,presentation:state.presentation}">
    <aside class="sidebar" :class="{open:mobileMenu}" :inert="!desktopLayout&&!mobileMenu" :aria-hidden="!desktopLayout&&!mobileMenu?'true':undefined" :role="mobileMenu?'dialog':undefined" :aria-modal="mobileMenu?'true':undefined" aria-label="工作台导航">
      <div class="sidebar-heading"><a class="brand" :href="workspaceHref('overview',state.dataset)" @click="mobileMenu=false"><span class="brand-symbol"><Activity :size="26" :stroke-width="2.2"/></span><span>PulseLens<small>脉镜 · 推荐分析平台</small></span></a><button v-if="mobileMenu" class="icon-btn mobile-nav-close" aria-label="关闭导航" @click="mobileMenu=false"><X :size="19"/></button></div>
      <div class="workspace-label">研究工作台 <span>Workspace</span></div>
      <nav aria-label="主导航"><button v-for="item in nav" :key="item.id" :class="{active:state.page===item.id}" :aria-current="state.page===item.id?'page':undefined" @click="navigate(item.id)"><component :is="item.icon" :size="19"/><span>{{item.label}}</span><i v-if="state.page===item.id" class="active-dot"></i></button></nav>
      <div class="sidebar-research"><FlaskConical :size="20"/><strong>研究方法与证据</strong><p>统一评价口径<br>保留来源与分母</p><button @click="navigate('experiments')">查看推荐实验 <ChevronRight :size="15"/></button></div>
      <div class="sidebar-bottom"><span class="avatar">研</span><div><strong>毕业设计研究空间</strong><small>本地独立工作台</small></div><span class="status-dot"></span></div>
    </aside>
    <div v-if="mobileMenu" class="mobile-backdrop" @click="mobileMenu=false"></div>
    <main class="workspace">
      <header class="topbar"><div class="breadcrumb"><button class="icon-btn mobile-menu" aria-label="打开导航" @click="mobileMenu=true"><Menu :size="20"/></button><span>工作台</span><ChevronRight :size="13"/><strong>{{activePage.label}}</strong></div><div class="topbar-actions"><span class="local-status"><i class="status-dot"></i>本地研究环境</span><span class="topbar-divider"></span><button class="icon-btn" :aria-label="state.dark?'切换浅色模式':'切换深色模式'" :title="state.dark?'浅色模式':'深色模式'" @click="state.dark=!state.dark"><Sun v-if="state.dark" :size="18"/><Moon v-else :size="18"/></button><button class="icon-btn" :aria-label="state.presentation?'退出展示模式':'进入展示模式'" title="展示模式" @click="state.presentation=!state.presentation"><Minimize2 v-if="state.presentation" :size="18"/><Maximize2 v-else :size="18"/></button><button class="icon-btn" aria-label="查看指标口径" title="指标口径" @click="state.metric={key:'effective_rate',name:'有效观看率'}"><CircleHelp :size="18"/></button><span class="top-avatar">研</span></div></header>
      <div class="page-content">
        <div class="page-heading"><div><div class="heading-context"><span class="tiny-pulse"></span>短视频用户行为与推荐效果</div><h1>{{activePage.label}}</h1><p>{{activePage.description}}</p></div><div class="actions"><button class="btn" title="刷新分析结果" @click="refresh" :disabled="refreshing"><RotateCw :size="15" :class="{spinning:refreshing}"/>刷新</button><button v-if="!(state.page==='experiments'&&['vk_lsvd',KUAIRAND_DATASET].includes(state.dataset))" class="btn primary" @click="download(state.page==='experiments'?'experiments':state.page==='behaviors'?'behaviors':'overview')"><Download :size="16"/>导出报表</button></div></div>
        <section class="filterbar" aria-label="全局筛选">
          <label class="dataset-control">
            <Database :size="16" aria-hidden="true"/>
            <select v-model="datasetChoice" aria-label="选择数据集">
              <option v-for="source in state.datasets" :value="source.id" :key="source.id">{{ source.name }}{{ source.status === 'unavailable' ? ' · 未导入' : '' }}</option>
              <option v-if="!state.datasets.length" :value="state.dataset">{{ state.dataset==='shortvideo'?'ShortVideo':'读取数据源…' }}</option>
            </select>
          </label>
          <span class="filter-divider" aria-hidden="true"></span>
          <label v-if="selectedDataset?.time_granularity === 'week'" class="week-control">
            <span>官方周次</span>
            <select v-model="state.week" :disabled="!filterable" aria-label="选择官方周次">
              <option value="">全部 27 周</option>
              <option v-for="n in 27" :key="n-1" :value="n-1">week_{{ String(n-1).padStart(2, '0') }} · {{ n <= 25 ? '训练' : n === 26 ? '验证' : '测试' }}</option>
            </select>
          </label>
          <label v-else class="date-control">
            <span>时间</span>
            <input v-model="state.start" :disabled="!dateFilterable" type="date" aria-label="开始日期" :max="state.end || undefined"/>
            <span class="date-dash">至</span>
            <input v-model="state.end" :disabled="!dateFilterable" type="date" aria-label="结束日期" :min="state.start || undefined"/>
          </label>
          <span v-if="selectedDataset?.capabilities?.category === false" class="filter-unavailable">来源未提供分类</span>
          <select v-else v-model="state.category" class="category-control" :disabled="!filterable" aria-label="选择内容分类">
            <option value="">全部内容分类</option>
            <option v-for="category in (overview?.dataset?.id===state.dataset ? overview.filters.categories : []) || []" :key="category" :value="category">{{ category }}</option>
          </select>
          <select v-if="state.dataset===KUAIRAND_DATASET" v-model="state.exposurePolicy" class="exposure-control" :disabled="!filterable" aria-label="选择曝光方式">
            <option value="">全部曝光方式</option>
            <option v-for="(label,policy) in EXPOSURE_LABELS" :key="policy" :value="policy">{{ label }}</option>
          </select>
          <button v-if="filtersChanged" class="text-btn" @click="resetFilters">清除筛选</button>
          <div class="filter-tail"><span :class="['sample-badge',sourceQuality(selectedDataset).tone]"><span class="status-dot"></span>{{ sourceQuality(selectedDataset).label }}</span></div>
        </section>
        <SourceQuality/>
        <component :is="components[state.page]" :key="state.page"/>
        <footer class="page-footer"><span><Activity :size="13"/>PulseLens 脉镜</span><span>来源可追溯 · 明确口径 · 离线实验</span><span>离线研究分析平台</span></footer>
      </div>
    </main>
    <div v-if="state.toast" class="toast" role="status"><Check :size="17"/>{{state.toast}}<button aria-label="关闭提示" @click="state.toast=''" class="icon-btn"><X :size="15"/></button></div>
    <div v-if="state.metric" class="drawer-backdrop" @click.self="state.metric=null"><section class="drawer" role="dialog" aria-modal="true" aria-label="指标口径" @keydown.esc="state.metric=null"><div class="drawer-heading"><div><span class="muted">指标透视</span><h2>{{activeMetric?.name||activeMetric?.label}}</h2></div><button class="icon-btn" @click="state.metric=null" aria-label="关闭指标详情"><X :size="20"/></button></div><span class="pill purple"><BookOpen :size="13"/>可追溯的计算口径</span><h4>计算公式</h4><div class="formula">{{activeMetric?.formula||activeMetric?.description||'按当前筛选条件聚合有效交互记录'}}</div><h4>指标说明</h4><p>{{activeMetric?.description||state.metric.description}}</p><template v-if="state.metric.denominator!=null"><h4>当前筛选样本</h4><dl class="definition-list"><div><dt>分子</dt><dd>{{number(state.metric.numerator)}}</dd></div><div><dt>分母</dt><dd>{{number(state.metric.denominator)}}</dd></div></dl></template><h4>依赖字段</h4><div class="actions wrap"><code v-for="field in activeMetric?.required_fields||[]" :key="field">{{field}}</code></div><p class="note-box">完播率按观看比例达到 {{Math.round(state.threshold*100)}}% 定义。观看超过视频长度可能来自重播，不能据此推断真实点击率或因果关系。</p><button class="btn full-width" @click="state.metric=null">返回分析</button></section></div>
  </div>
</template>
