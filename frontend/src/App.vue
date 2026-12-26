<script setup>
import { restorePosition } from './workspace-return'
import { version } from "../package.json"
import { computed, ref, onMounted, onBeforeUnmount, watch, nextTick } from 'vue'
import { ChevronDown, ShieldCheck, Activity, LayoutDashboard, Database, MousePointer2, UsersRound, FlaskConical, ChartNoAxesCombined, Files, Moon, Sun, Maximize2, Minimize2, Download, ChevronRight, RotateCw, X, BookOpen, CircleHelp, Check, AlertCircle, Menu } from 'lucide-vue-next'
import { state, selectedDataset, refreshDatasets, refreshAll, useQuery, download, cancelDownload, notify, resetFilters, navigateWorkspace } from './store'
import { workspaceHref } from './workspace-route'
import { number } from './api'
import CohortPanel from './components/CohortPanel.vue'
import TaskProgress from './components/TaskProgress.vue'
import DataState from './components/DataState.vue'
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
  {id:'overview',label:'分析概览',icon:LayoutDashboard,description:'比较时段变化，查看观看趋势与互动表现'},
  {id:'data',label:'数据管理',icon:Database,description:'核对数据来源，管理导入记录和样本版本'},
  {id:'behaviors',label:'行为探索',icon:MousePointer2,description:'查询行为日志，比较活跃、留存和重复观看'},
  {id:'users',label:'用户画像',icon:UsersRound,description:'根据观看频次与完播率探索用户群体'},
  {id:'experiments',label:'推荐实验室',icon:FlaskConical,description:'在同一评估协议下，检验推荐算法的表现'},
  {id:'bias',label:'时长偏差研究',icon:ChartNoAxesCombined,description:'观看得更久，是否意味着更感兴趣？'},
  {id:'reports',label:'报表中心',icon:Files,description:'下载筛选后的数据或核验独立研究结果'},
]
const components = {overview:Overview,data:Data,behaviors:Behaviors,users:Users,experiments:Experiments,bias:Bias}
const cohortPanel = ref()
const activePage = computed(() => nav.find(x => x.id === state.page))
const datasetChoice = computed({
  get: () => state.dataset,
  set: id => navigateWorkspace(state.page, id),
})
const {data:metrics} = useQuery('/metrics')
const activeMetric = computed(() => metrics.value?.find(m => m.key === state.metric?.key) || state.metric)
const mobileMenu=ref(false), refreshing=ref(false), showSource=ref(false)
const readyCount=computed(()=>state.datasets.filter(item=>item.status==='ready').length)
const officialWeeks=computed(()=>selectedDataset.value?.capabilities?.official_splits)
watch(()=>[state.page,state.dataset],()=>{showSource.value=false})
const desktopMedia=window.matchMedia('(min-width:801px)')
const desktopLayout=ref(desktopMedia.matches)
const closeDesktopMenu=()=>{desktopLayout.value=desktopMedia.matches;if(desktopMedia.matches)mobileMenu.value=false}
const filtersChanged = computed(() => state.threshold!==.9 || state.start || state.end || state.category || state.exposurePolicy || state.week!=='')
const reportSection = computed({
  get:()=>state.reportTab || (state.dataset===KUAIRAND_DATASET?'evidence':'export'),
  set:value=>{state.reportTab=value},
})
const reportKind = computed({get:()=>state.reportKind,set:value=>{state.reportKind=value}})
const frozen = computed(()=>state.page==='experiments'||(state.page==='reports'&&(
  reportSection.value==='evidence'||(reportSection.value==='export'&&reportKind.value==='experiments')
)))
const filterable = computed(() => state.page!=='data' && !frozen.value)
const dateFilterable = computed(() => filterable.value && selectedDataset.value?.time_granularity!=='week')
watch(() => [state.dataset,state.start,state.end,state.week,state.category,state.exposurePolicy,state.threshold,state.revision], () => {state.metric=null})
const pageTitle = ref(null)
watch(() => [state.page,state.dataset], async (_,previous) => {
  document.title = activePage.value.label + ' · PulseLens 脉镜'
  await nextTick()
  if (!state.profile && restorePosition()) return
  if(previous && !state.profile) pageTitle.value?.focus({preventScroll:true})
  window.scrollTo({top:0,left:0,behavior:'auto'})
}, {immediate:true})
useDialogFocus(() => !!state.metric, () => {state.metric=null})
useDialogFocus(() => mobileMenu.value, () => {mobileMenu.value=false}, '.sidebar[role="dialog"]')
async function refresh(){refreshing.value=true;try{await refreshAll();notify('数据源已更新，正在重载分析')}catch(e){notify(e.message)}finally{refreshing.value=false}}
onMounted(async () => {desktopMedia.addEventListener('change',closeDesktopMenu);try{await refreshDatasets()}catch(e){notify('请先启动后端服务：'+e.message)}})
onBeforeUnmount(()=>desktopMedia.removeEventListener('change',closeDesktopMenu))
function navigate(page){navigateWorkspace(page);mobileMenu.value=false}
</script>
<template>
  <div class="app" :data-page="state.page" :class="{dark:state.dark,presentation:state.presentation}">
    <a class="skip-main" href="#main-content" @click.prevent="pageTitle?.focus()">跳到当前页面</a>
    <aside class="sidebar" :class="{open:mobileMenu}" :inert="!desktopLayout&&!mobileMenu" :aria-hidden="!desktopLayout&&!mobileMenu?'true':undefined" :role="mobileMenu?'dialog':undefined" :aria-modal="mobileMenu?'true':undefined" aria-label="工作台导航">
      <div class="sidebar-heading">
        <a class="brand" :href="workspaceHref('overview',state.dataset,state)" @click="mobileMenu=false">
          <svg viewBox="0 0 40 40" width="38" height="38" fill="none" aria-hidden="true">
            <rect width="40" height="40" rx="12" fill="#2857E5"/>
            <path d="M9 23V17M16 30V10M23 25V14M30 22V18" stroke="white" stroke-width="4.2" stroke-linecap="round"/>
            <path d="M23 25V20M30 22V18" stroke="#6BF1D4" stroke-width="4.2" stroke-linecap="round"/>
          </svg>
          <span>PulseLens<small>脉镜</small></span>
        </a>
        <button v-if="mobileMenu" class="icon-btn mobile-nav-close" aria-label="关闭导航" @click="mobileMenu=false"><X :size="19"/></button>
      </div>
      <nav aria-label="主导航">
        <template v-for="(item,index) in nav" :key="item.id">
          <div v-if="index===0||index===4" class="workspace-label">{{index===0?'数据分析':'推荐研究'}}</div>
          <button :class="{active:state.page===item.id}" :aria-current="state.page===item.id?'page':undefined" @click="navigate(item.id)">
            <component :is="item.icon" :size="19"/><span>{{item.label}}</span>
            <ChevronRight v-if="state.page===item.id" class="nav-cursor" :size="15"/>
          </button>
        </template>
      </nav>
      <section class="rail-info" v-if="selectedDataset">
        <div><Database :size="16"/> 本地数据源 <span>{{ readyCount }} / {{ state.datasets.length }}</span></div>
        <strong>{{selectedDataset.name}}</strong>
        <small>{{selectedDataset.status==='ready'?number(selectedDataset.rows)+' 条观测':'等待导入'}}</small>
        <button @click="navigate('data')">管理数据版本 <ChevronRight :size="14"/></button>
      </section>
      <div class="rail-foot"><Activity :size="15"/> PulseLens <span>v{{version}}</span></div>
    </aside>
    <div v-if="mobileMenu" class="mobile-backdrop" @click="mobileMenu=false"></div>
    <main class="workspace" id="main-content">
      <header class="topbar">
        <div class="breadcrumb">
          <button class="icon-btn mobile-menu" aria-label="打开导航" @click="mobileMenu=true"><Menu :size="20"/></button>
          <div>
            <h1 tabindex="-1" ref="pageTitle">{{activePage.label}}</h1>
            <p>{{activePage.description}}</p>
          </div>
        </div>
        <div class="topbar-actions">
          <button class="icon-btn" :aria-label="state.dark?'切换浅色模式':'切换深色模式'" :title="state.dark?'浅色模式':'深色模式'" @click="state.dark=!state.dark">
            <Sun v-if="state.dark" :size="18"/><Moon v-else :size="18"/>
          </button>
          <button class="icon-btn" :aria-label="state.presentation?'退出展示模式':'进入展示模式'" :title="state.presentation?'退出展示模式':'展示模式'" @click="state.presentation=!state.presentation">
            <Minimize2 v-if="state.presentation" :size="18"/><Maximize2 v-else :size="18"/>
          </button>
          <button class="icon-btn" aria-label="查看指标口径" title="指标口径" @click="state.metric={key:'effective_rate',name:'有效观看率'}">
            <CircleHelp :size="18"/>
          </button>
          <span class="topbar-divider"></span>
          <button class="btn" title="刷新分析结果" @click="refresh" :disabled="refreshing">
            <RotateCw :size="16" :class="{spinning:refreshing}"/>{{refreshing?'刷新中':'刷新'}}
          </button>
          <button v-if="state.page==='overview'" class="btn primary" :disabled="state.exporting||!selectedDataset?.version||selectedDataset.status!=='ready'" @click="download('overview')">
            <Download :size="16"/>导出概览
          </button>
        </div>
      </header>
      <div class="page-content">
        <section class="filterbar" aria-label="全局筛选">
          <label class="dataset-control" :class="{ready:selectedDataset?.status==='ready'}">
            <Database :size="16" aria-hidden="true"/>
            <select v-model="datasetChoice" aria-label="选择数据集">
              <option v-for="source in state.datasets" :value="source.id" :key="source.id">{{ source.name }}{{ source.status === 'unavailable' ? ' · 未导入' : '' }}</option>
              <option v-if="!state.datasets.length" :value="state.dataset">{{ state.dataset==='shortvideo'?'ShortVideo':'读取数据源…' }}</option>
            </select>
          </label>
          <template v-if="filterable">
          <span class="filter-divider" aria-hidden="true"></span>
          <label v-if="selectedDataset?.time_granularity === 'week'" class="week-control">
            <span>{{officialWeeks?'官方周次':'上传周次'}}</span>
            <select v-model="state.week" :disabled="!filterable" :aria-label="officialWeeks?'选择官方周次':'选择上传周次'">
              <option value="">全部周次</option>
              <option v-for="n in 27" :key="n-1" :value="n-1">week_{{ String(n-1).padStart(2, '0') }}{{ officialWeeks ? (n <= 25 ? ' · 训练' : n === 26 ? ' · 验证' : ' · 测试') : '' }}</option>
            </select>
          </label>
          <label v-else class="date-control">
            <span>时间</span>
            <input v-model="state.start" :disabled="!dateFilterable" type="date" aria-label="开始日期" :max="state.end || undefined"/>
            <span class="date-dash">至</span>
            <input v-model="state.end" :disabled="!dateFilterable" type="date" aria-label="结束日期" :min="state.start || undefined"/>
          </label>
          <select v-if="selectedDataset?.capabilities?.category" v-model="state.category" class="category-control" :disabled="!filterable" aria-label="选择内容分类">
            <option value="">全部内容分类</option>
            <option v-for="category in selectedDataset?.categories || []" :key="category" :value="category">{{ category }}</option>
          </select>
          <select v-if="state.dataset===KUAIRAND_DATASET" v-model="state.exposurePolicy" class="exposure-control" :disabled="!filterable" aria-label="选择曝光方式">
            <option value="">全部曝光方式</option>
            <option v-for="(label,policy) in EXPOSURE_LABELS" :key="policy" :value="policy">{{ label }}</option>
          </select>
          <button v-if="filtersChanged" class="text-btn" @click="resetFilters">清除筛选</button>
          </template>
          <span v-else-if="frozen" class="frozen-scope">按实验快照评估，常规筛选不适用{{filtersChanged||state.cohort?'，返回分析时保留筛选':''}}</span>
          <button class="provenance" :aria-expanded="showSource" @click="showSource=!showSource">
            <ShieldCheck :size="15"/>{{sourceQuality(selectedDataset).label}}<ChevronDown :size="14"/>
          </button>
        </section>
        <CohortPanel v-if="filterable && selectedDataset?.status==='ready'" ref="cohortPanel" :key="state.dataset"/>
        <SourceQuality v-if="showSource||state.metadata_error"/>
        <DataState v-if="selectedDataset?.status==='unavailable' && ['overview','behaviors','users','bias'].includes(state.page)"
          empty @retry="refresh"/>
        <Reports v-else-if="state.page==='reports'" v-model:section="reportSection" v-model:kind="reportKind" :key="state.dataset"/>
        <component v-else :is="components[state.page]" @segment="cohortPanel?.create($event)" :key="state.page+':'+state.dataset"/>
        <footer class="page-footer"><span><Activity :size="13"/>PulseLens 脉镜</span><span>{{selectedDataset?.version}}</span></footer>
      </div>
    </main>
    <div v-if="state.exporting" class="toast export-status">
      <TaskProgress :label="state.exportProgress === null ? '正在生成报表' : '正在下载报表'"
                    :job="state.exportJob" :seconds="state.exportSeconds" :percent="state.exportProgress">
        <button class="stop-export" @click="cancelDownload">{{ state.exportProgress === null ? '取消导出' : '停止下载' }}</button>
      </TaskProgress>
    </div>
    <div v-else-if="state.toast" class="toast" :role="state.toastError?'alert':'status'"><AlertCircle v-if="state.toastError" :size="17"/><Check v-else :size="17"/>{{state.toast}}<button aria-label="关闭提示" @click="state.toast=''" class="icon-btn"><X :size="15"/></button></div>
    <div v-if="state.metric" class="drawer-backdrop" @click.self="state.metric=null"><section class="drawer" role="dialog" aria-modal="true" aria-label="指标口径" @keydown.esc="state.metric=null"><div class="drawer-heading"><div><span class="muted">指标透视</span><h2>{{activeMetric?.name||activeMetric?.label}}</h2></div><button class="icon-btn" @click="state.metric=null" aria-label="关闭指标详情"><X :size="20"/></button></div><span class="pill purple"><BookOpen :size="13"/>可追溯的计算口径</span><h4>计算公式</h4><div class="formula">{{activeMetric?.formula||activeMetric?.description||'按当前筛选条件聚合有效交互记录'}}</div><h4>指标说明</h4><p>{{activeMetric?.description||state.metric.description}}</p><template v-if="state.metric.denominator!=null"><h4>当前筛选样本</h4><dl class="definition-list"><div><dt>分子</dt><dd>{{number(state.metric.numerator)}}</dd></div><div><dt>分母</dt><dd>{{number(state.metric.denominator)}}</dd></div></dl></template><h4>依赖字段</h4><div class="actions wrap"><code v-for="field in activeMetric?.required_fields||[]" :key="field">{{field}}</code></div><p class="note-box">完播率按观看比例达到 {{Math.round(state.threshold*100)}}% 定义。观看超过视频长度可能来自重播，不能据此推断真实点击率或因果关系。</p><button class="btn full-width" @click="state.metric=null">返回分析</button></section></div>
  </div>
</template>

<style scoped>
.stop-export{background:transparent;color:inherit;border:1px solid var(--border);border-radius:6px;padding:6px 10px;cursor:pointer;white-space:nowrap}
.stop-export:hover{background:var(--subtle)}
.toast.export-status{width:396px;max-width:calc(100vw - 28px);padding:16px 18px;border-radius:12px}
</style>
