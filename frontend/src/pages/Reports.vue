<script setup>
import ReportPreview from '../components/ReportPreview.vue'
import ResearchTabs from '../components/research/ResearchTabs.vue'
import CheckedEvidence from '../components/research/CheckedEvidence.vue'
import { computed, ref } from 'vue'
import { Download, FileSpreadsheet, FileChartColumn, FlaskConical, Table2, Files, Clock3, CheckCircle2, Info } from 'lucide-vue-next'
import { state,useQuery,download,navigateWorkspace } from '../store'
import { number,shortDate } from '../api'
import DataState from '../components/DataState.vue'
import RobustnessStudy from '../components/RobustnessStudy.vue'
import KuairandReport from '../components/KuairandReport.vue'
import { KUAIRAND_DATASET } from '../quality'
const {data,loading,error,reload}=useQuery('/reports',()=>({dataset_id:state.dataset}),false)
const section=defineModel('section',{type:String,required:true})
const sections=[['export','数据导出'],['evidence','研究凭证'],['history','导出记录']]
const format=ref('xlsx')
const kind=defineModel('kind',{type:String,required:true})
const types=[{kind:'overview',title:'行为分析报告',description:'导出当前核心指标，附数据来源、筛选条件和计算口径。',icon:FileChartColumn,color:'purple'},{kind:'behaviors',title:'行为日志明细',description:'使用本页筛选，不含行为探索的局部搜索词。指定用户或标题请到行为探索导出。',icon:Table2,color:'teal'},{kind:'experiments',title:'推荐实验报告',description:'包括当前与历史实验、种子、训练标签、协议指纹和置信区间，不受日期筛选影响。',icon:FlaskConical,color:'blue'}]
const visibleTypes=computed(()=>state.dataset===KUAIRAND_DATASET ? types.filter(type=>type.kind!=='experiments') : types)
function label(kind){return types.find(t=>t.kind===kind)?.title||kind}
</script>
<template>
 <ResearchTabs v-model="section" :items="sections" label="报表分区"/>
 <template v-if="section==='evidence'">
   <KuairandReport v-if="state.dataset===KUAIRAND_DATASET"/>
   <CheckedEvidence v-else/>
   <RobustnessStudy v-if="state.dataset==='shortvideo'"/>
 </template>
 <template v-else-if="section==='export'">
 <div class="export-grid">
   <div class="export-options">
     <button v-for="type in visibleTypes" :key="type.kind" :aria-pressed="kind===type.kind"
       @click="kind=type.kind">
       <span :class="['report-icon',type.color]"><component :is="type.icon" :size="22"/></span>
       <span><strong>{{state.dataset==='vk_lsvd'&&type.kind==='experiments'?'VK 官方划分基线报告':type.title}}</strong>
         <small>{{state.dataset==='vk_lsvd'&&type.kind==='experiments'?'查看独立基线、验证选参、配对区间与完整证据包。':type.description}}</small></span>
     </button>
   </div>
   <section v-if="state.dataset==='vk_lsvd'&&kind==='experiments'" class="panel empty-state">
     <FlaskConical :size="28"/><h3>VK 官方划分基线</h3><p>实验室提供独立的基线和协议文件。</p>
     <button class="btn primary" @click="navigateWorkspace('experiments')">查看 VK 基线与证据包</button>
   </section>
   <ReportPreview v-else :key="kind" :kind="kind" v-model:format="format"/>
 </div>
 </template>
 <section v-else class="panel"><div class="panel-heading"><div><h2>导出记录</h2><p>仅记录文件类型和条数。重新导出会使用当前筛选，无法还原历史关键词。</p></div><label class="format-select">重新导出格式 <select v-model="format" aria-label="重新导出格式"><option value="xlsx">Excel (.xlsx)</option><option value="csv">CSV (.csv)</option></select></label></div><DataState v-if="loading||error" :loading="loading" :error="error" @retry="reload"/><template v-else><div class="table-scroll"><table><thead><tr><th>报表名称</th><th>类型</th><th>数据源</th><th class="numeric">记录数</th><th>生成时间 (UTC+8)</th><th>操作</th></tr></thead><tbody><tr v-for="report in data||[]" :key="report.id"><td><span class="report-name"><FileSpreadsheet :size="18" class="teal-text"/>{{report.name||label(report.kind)}}</span></td><td>{{label(report.kind)}}</td><td>{{report.dataset_id}}</td><td class="numeric">{{number(report.row_count)}}</td><td class="date-text">{{shortDate(report.created_at)}}</td><td><button class="text-btn" :disabled="state.exporting" @click="download(report.kind,format)"><Download :size="14"/>按当前条件重新导出</button></td></tr><tr v-if="!data?.length"><td colspan="6" class="table-empty"><Files :size="30"/><strong>还没有导出记录</strong><p>在数据导出中生成第一份报表。</p></td></tr></tbody></table></div></template></section>
 <div v-if="section==='history'" class="note-box"><Info :size="17"/><span>导出记录仅供查询。需要筛选特定用户或视频时，请在行为探索中搜索并导出。</span></div>
</template>

<style scoped>
.export-grid {display:grid;grid-template-columns:minmax(252px,32%) minmax(0,1fr);gap:22px;align-items:start}
.export-options {display:grid;gap:12px}
.export-options button {display:flex;align-items:flex-start;gap:14px;text-align:left;
 background:var(--surface);border:1px solid var(--border);border-radius:14px;padding:20px;color:var(--text)}
.export-options button:hover {border-color:var(--accent)}
.export-options button[aria-pressed=true] {background:var(--accent-soft);border-color:var(--accent);box-shadow:inset 3px 0 var(--accent)}
.export-options strong {font-size:15px}
.export-options small {display:block;font-size:13px;line-height:1.7;margin-top:7px;color:var(--muted)}
.export-options .report-icon {margin:0;width:40px;height:40px;flex:none;border-radius:12px;background:var(--subtle);color:var(--accent)}
@media(max-width:1050px) {
 .export-grid {grid-template-columns:minmax(0,1fr);gap:14px}
 .export-options {display:flex;flex-wrap:wrap;gap:8px}
 .export-options button {padding:10px;align-items:center;gap:6px}
 .export-options strong {font-size:13px}
 .export-options small,.export-options .report-icon {display:none}
}
</style>
