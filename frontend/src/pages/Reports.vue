<script setup>
import { computed, ref } from 'vue'
import { Download, FileSpreadsheet, FileChartColumn, FlaskConical, Table2, Files, Clock3, CheckCircle2, Info } from 'lucide-vue-next'
import { state,useQuery,download,navigateWorkspace } from '../store'
import { number,shortDate } from '../api'
import DataState from '../components/DataState.vue'
import RobustnessStudy from '../components/RobustnessStudy.vue'
import KuairandReport from '../components/KuairandReport.vue'
import { KUAIRAND_DATASET } from '../quality'
const {data,loading,error,reload}=useQuery('/reports',()=>({dataset_id:state.dataset}),false)
const format=ref('xlsx')
const types=[{kind:'overview',title:'行为分析报告',description:'导出当前核心指标，附数据来源、筛选条件和计算口径。',icon:FileChartColumn,color:'purple'},{kind:'behaviors',title:'行为日志明细',description:'导出当前版本中筛选后的交互记录，用于核验指标与补充分析。',icon:Table2,color:'teal'},{kind:'experiments',title:'推荐实验报告',description:'汇总真实实验的配置、数据版本、评估协议与离线指标。',icon:FlaskConical,color:'blue'}]
const visibleTypes=computed(()=>state.dataset===KUAIRAND_DATASET ? types.filter(type=>type.kind!=='experiments') : types)
function label(kind){return types.find(t=>t.kind===kind)?.title||kind}
</script>
<template>
 <RobustnessStudy v-if="state.dataset==='shortvideo'"/>
 <KuairandReport v-if="state.dataset===KUAIRAND_DATASET"/>
 <div class="section-title"><div><h2>生成研究报表</h2><p>报表携带数据来源、当前筛选与计算口径，便于论文核验。</p></div><label class="format-select">文件格式 <select v-model="format" aria-label="报表文件格式"><option value="xlsx">Excel (.xlsx)</option><option value="csv">CSV (.csv)</option></select></label></div>
 <div class="report-types"><section v-for="type in visibleTypes" :key="type.kind" class="panel report-type"><span :class="['report-icon',type.color]"><component :is="type.icon" :size="27"/></span><h3>{{state.dataset==='vk_lsvd'&&type.kind==='experiments'?'VK官方划分基线报告':type.title}}</h3><p>{{state.dataset==='vk_lsvd'&&type.kind==='experiments'?'查看独立基线、验证选参、配对区间与完整证据包。':type.description}}</p><button v-if="state.dataset==='vk_lsvd'&&type.kind==='experiments'" class="btn full-width" @click="navigateWorkspace('experiments')">查看 VK 基线与证据包</button><button v-else class="btn full-width" @click="download(type.kind,format)"><Download :size="16"/>导出 {{format.toUpperCase()}}</button></section></div>
 <section class="panel"><div class="panel-heading"><div><h2>导出记录</h2><p>查看已生成的报表及对应数据源</p></div><Files :size="20" class="muted"/></div><DataState v-if="loading||error" :loading="loading" :error="error" @retry="reload"/><template v-else><div class="table-scroll"><table><thead><tr><th>报表名称</th><th>类型</th><th>数据源</th><th class="numeric">记录数</th><th>生成时间 (UTC+8)</th><th>操作</th></tr></thead><tbody><tr v-for="report in data||[]" :key="report.id"><td><span class="report-name"><FileSpreadsheet :size="18" class="teal-text"/>{{report.name||label(report.kind)}}</span></td><td>{{label(report.kind)}}</td><td>{{report.dataset_id}}</td><td class="numeric">{{number(report.row_count)}}</td><td class="date-text">{{shortDate(report.created_at)}}</td><td><button class="text-btn" @click="download(report.kind,format)"><Download :size="14"/>按当前条件重新导出</button></td></tr><tr v-if="!data?.length"><td colspan="6" class="table-empty"><Files :size="30"/><strong>分析值得被记录</strong><p>选择上方报表类型，生成第一份研究报表。</p></td></tr></tbody></table></div></template></section>
 <div class="note-box"><Info :size="17"/><span>重新导出会使用当前数据版本与筛选条件。公开数据分析结果与实验结果均属于离线证据；请在论文中保留样本选择、指标定义与评估范围。</span></div>
</template>
