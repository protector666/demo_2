<script setup>
import AnalysisReports from '../components/changes/AnalysisReports.vue'
import ReportPreview from '../components/ReportPreview.vue'
import ResearchTabs from '../components/research/ResearchTabs.vue'
import CheckedEvidence from '../components/research/CheckedEvidence.vue'
import { computed, ref } from 'vue'
import { FileSpreadsheet, FileChartColumn, FlaskConical, Table2, Files, Clock3 } from 'lucide-vue-next'
import { state,useQuery,selectedDataset,notify,navigateWorkspace } from '../store'
import { describeScope,restoreFilters,settingsIssue } from '../reports'
import { number,shortDate } from '../api'
import DataState from '../components/DataState.vue'
import RobustnessStudy from '../components/RobustnessStudy.vue'
import KuairandReport from '../components/KuairandReport.vue'
import { KUAIRAND_DATASET } from '../quality'
const {data,loading,error,reload}=useQuery('/reports',()=>({dataset_id:state.dataset}),false)
const section=defineModel('section',{type:String,required:true})
const sections=[['export','数据导出'],['analysis','分析报告'],['evidence','研究凭证'],['history','导出记录']]
const format=ref('xlsx')
const kind=defineModel('kind',{type:String,required:true})
const types=[{kind:'overview',title:'行为分析报告',description:'导出当前核心指标，附数据来源、筛选条件和计算口径。',icon:FileChartColumn,color:'purple'},{kind:'behaviors',title:'行为日志明细',description:'搜索用户、视频或标题，选择排序和导出字段。',icon:Table2,color:'teal'},{kind:'experiments',title:'推荐实验报告',description:'含当前与历史实验、协议指纹和置信区间。日期筛选不适用。',icon:FlaskConical,color:'blue'}]
const visibleTypes=computed(()=>state.dataset===KUAIRAND_DATASET ? types.filter(type=>type.kind!=='experiments') : types)
function label(kind){return types.find(t=>t.kind===kind)?.title||kind}
const restored=ref(null)
function restore(settings){
  const issue=settingsIssue(settings,selectedDataset.value)
  if(issue){notify(issue);return}
  if (settings.kind!=='experiments') Object.assign(state,{cohort:''},restoreFilters(settings))
  if (settings.kind==='behaviors') Object.assign(state,{
    query:settings.q||'', orderBy:settings.sort||'time', direction:settings.direction||'desc',
  })
  kind.value=settings.kind
  format.value=settings.format
  restored.value=settings
  section.value='export'
}
function choose(type){
  if(type!==kind.value){restored.value=null;kind.value=type}
}
</script>
<template>
 <ResearchTabs v-model="section" :items="sections" label="报表分区" @update:model-value="restored=null"/>
 <AnalysisReports v-if="section==='analysis'" :key="state.dataset"/>
 <template v-else-if="section==='evidence'">
   <KuairandReport v-if="state.dataset===KUAIRAND_DATASET"/>
   <CheckedEvidence v-else/>
   <RobustnessStudy v-if="state.dataset==='shortvideo'"/>
 </template>
 <template v-else-if="section==='export'">
 <div class="export-grid">
   <div class="export-options" role="group" aria-label="报表类型">
     <button v-for="type in visibleTypes" :key="type.kind" :aria-pressed="kind===type.kind"
       @click="choose(type.kind)">
       <span :class="['report-icon',type.color]"><component :is="type.icon" :size="22"/></span>
       <span><strong>{{state.dataset==='vk_lsvd'&&type.kind==='experiments'?'VK 官方划分基线报告':type.title}}</strong>
         <small>{{state.dataset==='vk_lsvd'&&type.kind==='experiments'?'查看独立基线、验证选参、配对区间与完整证据包。':type.description}}</small></span>
     </button>
   </div>
   <section v-if="state.dataset==='vk_lsvd'&&kind==='experiments'" class="panel empty-state">
     <FlaskConical :size="28"/><h3>VK 官方划分基线</h3><p>实验室提供独立的基线和协议文件。</p>
     <button class="btn primary" @click="navigateWorkspace('experiments')">查看 VK 基线与证据包</button>
   </section>
   <ReportPreview v-else :key="kind" :kind="kind" v-model:format="format" :restored="restored"/>
 </div>
 </template>
 <section v-else class="panel">
   <div class="panel-heading"><div><h2>导出记录</h2><p>恢复原条件会更新当前筛选。核对预览后再生成新文件。</p></div></div>
   <DataState v-if="loading||error" :loading="loading" :error="error" @retry="reload"/>
   <template v-else>
     <article class="history-row" v-for="report in data||[]" :key="report.id">
       <FileSpreadsheet :size="19" class="teal-text"/>
       <div>
         <strong>{{label(report.kind)}} · {{report.name?.split('.').at(-1)?.toUpperCase()}}</strong>
         <p>{{shortDate(report.created_at)}} (UTC+8) · {{number(report.row_count)}} 行
           <span v-if="report.settings"> · {{report.settings.fields.length}} 列 · {{report.settings.dataset_version}}</span></p>
         <p v-if="report.settings">{{describeScope(report.settings)}}</p>
         <p v-if="report.reason||settingsIssue(report.settings,selectedDataset)">{{report.reason||settingsIssue(report.settings,selectedDataset)}}</p>
       </div>
       <button v-if="report.settings&&!settingsIssue(report.settings,selectedDataset)" class="btn"
         :disabled="state.exporting" @click="restore(report.settings)"><Clock3 :size="15"/>恢复条件并预览</button>
     </article>
     <div v-if="!data?.length" class="table-empty"><Files :size="30"/><strong>还没有导出记录</strong><p>在数据导出中生成第一份报表。</p></div>
   </template>
 </section>
</template>

<style scoped>
.history-row{display:flex;flex-wrap:wrap;gap:12px;align-items:center;padding:18px 22px;border-top:1px solid var(--border)}
.history-row div{flex:1 1 270px;overflow-wrap:anywhere}
.history-row p{margin:5px 0 0;font-size:13px;color:var(--muted);line-height:1.65}
.export-grid {display:grid;grid-template-columns:minmax(0,1fr);gap:var(--gap);align-items:start}
.export-options {display:grid;grid-auto-flow:column;grid-auto-columns:minmax(0,1fr);gap:12px}
.export-options button {display:flex;align-items:flex-start;gap:12px;text-align:left;
 background:var(--surface);border:1px solid var(--border);border-radius:var(--round);padding:15px;color:var(--text)}
.export-options button:hover {border-color:var(--accent)}
.export-options button[aria-pressed=true] {background:var(--accent-soft);border-color:var(--accent);box-shadow:inset 0 3px var(--accent)}
.export-options strong {font-size:15px}
.export-options small {display:block;font-size:12px;line-height:1.6;margin-top:5px;color:var(--muted)}
.export-options .report-icon {margin:0;width:40px;height:40px;flex:none;border-radius:12px;background:var(--subtle);color:var(--accent)}
@media(max-width:1050px) {
 .export-grid {grid-template-columns:minmax(0,1fr);gap:14px}
 .export-options {display:flex;flex-wrap:wrap;gap:8px}
 .export-options button {padding:10px;align-items:center;gap:6px}
 .export-options strong {font-size:13px}
 .export-options small,.export-options .report-icon {display:none}
}
@media(max-width:540px){
 .export-options{display:grid;grid-auto-flow:column;grid-auto-columns:minmax(0,1fr);gap:5px}
 .export-options button{padding:10px 2px;justify-content:center;border-radius:8px;text-align:center}
 .export-options strong{font-size:clamp(12px,3.5vw,14px);line-height:1.5}
}
</style>
