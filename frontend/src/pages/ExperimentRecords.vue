<script setup>
import { labTabs, studyTabs, defaultLab, selectionIssue } from '../lab-route'
import { groupExperiments } from '../research-groups'
import ExplorationStudy from '../components/research/ExplorationStudy.vue'
import DiagnosisLab from '../components/research/DiagnosisLab.vue'
import ReliabilityReview from '../components/research/ReliabilityReview.vue'
import VariantChart from '../components/research/VariantChart.vue'
import ResearchTabs from '../components/research/ResearchTabs.vue'

import ContentBenchmark from '../components/ContentBenchmark.vue'
import { ref,computed } from 'vue'
import { FlaskConical, GitCompareArrows, CheckCircle2, ChevronRight, X, Download, Info } from 'lucide-vue-next'
import { state,useQuery,download,selectedDataset } from '../store'
import { number,percent,shortDate,algorithmLabel } from '../api'
import DataState from '../components/DataState.vue'
import Chart from '../components/Chart.vue'
import ExperimentCases from '../components/ExperimentCases.vue'
import RankingStudy from '../components/RankingStudy.vue'
import { filterRecords,reusable } from '../experiments'
import ExperimentRunner from '../components/ExperimentRunner.vue'
import DiversityStudy from '../components/DiversityStudy.vue'
import EvaluationEvidence from '../components/EvaluationEvidence.vue'
import PairedComparison from '../components/PairedComparison.vue'
import { useDialogFocus } from '../components/dialog'
import { experimentSource,evaluationAvailability,KUAIRAND_DATASET } from '../quality'
import { comparisonMismatches as validateComparison,protocolFingerprint,rankingPercent,intervalText } from '../experiments'
import { trainingVariantLabel } from '../studies'
import '../experiment-evaluation.css'
const detail=ref(null), comparison=ref(null)
function showComparison() {
  comparison.value?.focus({preventScroll:true})
  comparison.value?.scrollIntoView({block:'start'})
}
const evaluation=computed(()=>evaluationAvailability(selectedDataset.value))
const {data,loading,error,reload}=useQuery('/experiments',()=>({dataset_id:state.dataset}),false)
const evidence=useQuery('/research/index',()=>({dataset_id:state.dataset}),false)
const labField = key => computed({get:()=>state.lab[key],set:value=>{state.lab[key]=value}})
const section=computed({
  get:()=>state.lab.section,
  set:value=>{
    if(value!=='results' && state.lab.protocol==='history') choose('')
    state.lab.section=value
  }
}), scope=labField('protocol')
const selected=computed({
  // Keep the link for retry, but never mark unverified history rows as selected.
  get:()=>active.value?.id==='history' ? [] : state.lab.selected,
  set:ids=>{
    if(ids.length) scope.value=active.value.id
    state.lab.selected=ids
  }
})
const groups=computed(()=>groupExperiments(data.value||[],evidence.data.value))
const active=computed(()=>groups.value.find(g=>g.id===scope.value)||groups.value[0])
const rows=computed(()=>active.value?.rows||[])
const study=labField('study')
const rootNav=ref(null)
function revealLab() {
  rootNav.value?.$el.scrollIntoView({block:'nearest'})
}

const inAnalysis=computed(()=>['strategy','diagnosis','cohorts','cases'].includes(section.value))
const verified=computed(()=>groups.value.filter(group=>group.id!=='history'))
const labGroup=computed(()=>verified.value.find(group=>group.id===scope.value)||verified.value[0])
const strategyAccuracy=labField('accuracy'), strategyGoals=labField('goals'), onlyFront=labField('front')
const pair=labField('pair')
const issue=computed(()=>loading.value||error.value||evidence.loading.value||evidence.error.value
  ? '' : selectionIssue(state.lab,groups.value))
function resetLab() {
  state.lab={...defaultLab('shortvideo'),section:section.value}
}
function savePair(ids) {
  scope.value=labGroup.value.id
  pair.value=ids
}
function diagnose(ids) {
  savePair(ids.slice())
  detail.value=null
  section.value='diagnosis'
  revealLab()
}
function inspectSeed(ids) {
  const group=verified.value.find(g=>ids.every(id=>g.rows.some(r=>r.id===id)))
  if(!group) return
  choose(group.id)
  diagnose(ids)
}
function reloadLab() {
  reload()
  evidence.reload()
}
const runner=ref(null)
const defaults=()=>({algorithm:'',seed:'',query:'',order:'recent'})
const filters=ref(defaults())
const filteredRows=computed(()=>filterRecords(rows.value,filters.value))
function choose(id) {
  strategyAccuracy.value='ndcg'
  strategyGoals.value=['diversity','coverage']
  onlyFront.value=false
  scope.value=id
  pair.value=[]
  selected.value=[]
  filters.value=defaults()
}
function reuse(row) {
  if (!runner.value?.reuse(row)) return
  detail.value=null
  section.value='train'
}
async function completed(ids,dataset,open=true) {
  await Promise.all([reload(),evidence.reload()])
  if(dataset!==state.dataset || !open || section.value!=='train')return
  const group=groups.value.find(g=>g.id!=='history' && ids.every(id=>g.rows.some(row=>row.id===id)))
  choose(group?.id||'history')
  section.value='results'
  if(group && ids.length>1)selected.value=ids
  if(ids.length===1)detail.value=data.value?.find(row=>row.id===ids[0])
}
useDialogFocus(() => !!detail.value, () => {detail.value=null})
// Do not expose comparison actions while records are still in the unverified history bucket.
const compared=computed(()=>{
  if (loading.value || error.value || evidence.loading.value || evidence.error.value ||
      issue.value || active.value?.id==='history') return []
  return selected.value.map(id=>rows.value.find(e=>e.id===id)).filter(Boolean)
})
const comparisonMismatches=computed(()=>validateComparison(compared.value))
const {data:researchResults,loading:researchLoading,error:researchError}=useQuery('/research/results',()=>({dataset_id:state.dataset}),false)
const predictions=computed(()=>researchResults.value?.filter(x=>x.model==='LightGBM'&&x.dataset_id===state.dataset&&x.dataset_version===selectedDataset.value?.version)||[])
const featureNames={duration:'视频时长',category_code:'内容分类',user_past_count:'用户历史观看次数',user_past_effective_rate:'用户历史有效观看率',user_past_mean_ratio:'用户历史平均观看比例',user_past_like_rate:'用户历史点赞率',item_past_count:'视频历史曝光次数',item_past_effective_rate:'视频历史有效观看率',item_past_mean_ratio:'视频历史平均观看比例',item_past_like_rate:'视频历史点赞率'}
function featureOption(record){const rows=record.feature_importance?.slice(0,6).reverse()||[];return {grid:{left:145,right:48,top:8,bottom:12},xAxis:{type:'value',show:false},yAxis:{type:'category',data:rows.map(x=>featureNames[x.feature]||x.feature),axisLine:{show:false},axisTick:{show:false},axisLabel:{fontSize:10,width:132,overflow:'truncate'}},series:[{type:'bar',name:'训练增益占比',data:rows.map(x=>+(x.share*100).toFixed(2)),barWidth:12,itemStyle:{color:'#8983f4',borderRadius:[0,4,4,0]},label:{show:true,position:'right',formatter:'{c}%',fontSize:10,color:state.dark?'#aeb9d0':'#7d879b'}}]}}
const comparisonOption=computed(()=>({legend:{top:0,textStyle:{color:state.dark?'#b5c1d8':'#6e7b91'}},grid:{left:48,right:20,top:50,bottom:35},xAxis:{type:'category',data:compared.value.map(x=>`#${String(x.id).slice(0,8)} ${algorithmLabel(x.algorithm)}`),axisLine:{show:false},axisTick:{show:false}},yAxis:{type:'value',min:0,axisLabel:{formatter:'{value}%'},splitLine:{lineStyle:{color:state.dark?'#29334c':'#edf0f6',type:'dashed'}}},series:[{name:'Recall@K',type:'bar',barMaxWidth:35,itemStyle:{borderRadius:[4,4,0,0]},data:compared.value.map(x=>+(x.metrics?.recall*100).toFixed(3))},{name:'NDCG@K',type:'bar',barMaxWidth:35,itemStyle:{borderRadius:[4,4,0,0]},data:compared.value.map(x=>+(x.metrics?.ndcg*100).toFixed(3))},{name:'覆盖率',type:'bar',barMaxWidth:35,itemStyle:{borderRadius:[4,4,0,0]},data:compared.value.map(x=>+(x.metrics?.coverage*100).toFixed(3))}]}))
function protocolText(protocol){return typeof protocol==='string'?protocol:JSON.stringify(protocol,null,2)}
</script>
<template>

 <ResearchTabs ref="rootNav" v-model="section" :items="labTabs" label="实验室分区"/>
 <section v-if="issue" class="panel no-study" role="status">
   <h2>无法恢复原对照</h2><p>{{issue}}</p>
   <button class="btn" @click="resetLab">使用当前快照的默认选择</button>
 </section>
 <template v-else>
 <ReliabilityReview v-if="section==='reliability'" :groups="verified" @inspect="inspectSeed"
                    @back="section='strategy'; revealLab()"/>
 <template v-if="inAnalysis">
   <DataState v-if="loading||error||evidence.loading.value||evidence.error.value"
     :loading="loading||evidence.loading.value" :error="error||evidence.error.value" @retry="reloadLab"/>
   <template v-else-if="labGroup">
     <div v-if="verified.length>1" class="scope-tabs">
       <button v-for="group in verified" :key="group.id" :aria-pressed="labGroup.id===group.id" @click="choose(group.id)">
         Top {{group.rows[0].config.top_k}} · {{group.label}} <b>{{group.rows.length}}</b>
       </button>
     </div>
     <DiagnosisLab :key="labGroup.id" :records="labGroup.rows" :version="labGroup.rows[0].config.dataset_version"
       v-model:accuracy="strategyAccuracy" v-model:goals="strategyGoals" v-model:onlyFront="onlyFront"
       :section="section" :selection="pair" :other="(data?.length||0)-labGroup.rows.length"
       @inspect="detail=$event" @section="section=$event; revealLab()" @pair="savePair"/>
   </template>
   <section v-else class="panel no-study">
     <FlaskConical :size="28"/>
     <h2>当前快照没有可核验的实验</h2>
     <p>{{evaluation.supported?'训练一个基准模型即可查看诊断，增加同协议实验可以配对比较。':evaluation.reason}}</p>
     <button v-if="evaluation.supported" class="btn primary" @click="section='train'">训练基准模型</button>
     <button class="btn" @click="section='results'">查看实验记录</button>
     <button class="text-btn" @click="reloadLab">重新核验</button>
   </section>
 </template>
 <ExplorationStudy v-if="section==='exploration'"/>
 <template v-if="section==='studies'">
   <ResearchTabs v-model="study" :items="studyTabs" label="研究专题"/>
   <ContentBenchmark v-if="study==='content'"/>
   <RankingStudy v-if="study==='ranking'"/>
   <DiversityStudy v-if="study==='diversity'"/>
   <template v-if="study==='ablation'">
     <div v-if="verified.length>1" class="scope-tabs">
       <button v-for="group in verified" :key="group.id" :aria-pressed="labGroup.id===group.id" @click="choose(group.id)">
         Top {{group.rows[0].config.top_k}} · {{group.label}}
       </button>
     </div>
     <VariantChart v-if="labGroup?.rows.some(r=>r.algorithm==='bpr')" :key="labGroup.id" :rows="labGroup.rows" @inspect="detail=$event"/>
     <p v-else class="panel no-study">当前快照暂无可核验的标签对照实验。</p>
   </template>
 </template>
 <ExperimentRunner ref="runner" v-show="section==='train'" @completed="completed"/>

 <template v-if="section==='results'">
   <div class="research-intro">
     <div><h2>同一测试集下的推荐效果</h2>
       <p v-if="evidence.loading.value">正在核对数据快照和模型文件…</p>
       <p v-else-if="evidence.error.value">{{evidence.error.value}} <button class="text-btn" @click="evidence.reload">重新核验</button></p>
       <p v-else-if="active?.id==='history'">{{evidence.data.value?.reason||'包含其他快照、旧协议或缺少可核验文件的记录。'}}</p>
       <p v-else-if="rows.length">{{number(rows[0].config.evaluated_users)}} 位评估用户 · {{number(rows[0].config.candidate_items)}} 个候选视频 · Top {{rows[0].config.top_k}} · 勾选 2 至 4 项，第一项为对照</p>
     </div>
     <button class="btn primary" @click="section='train'">新建实验</button>
   </div>
   <div v-if="groups.length && !evidence.loading.value" class="scope-tabs">
     <button v-for="group in groups" :key="group.id" :aria-pressed="active.id===group.id" @click="choose(group.id)">
       {{group.label}} <b>{{group.rows.length}}</b>
     </button>
   </div>

 <div class="selection-bar" v-if="compared.length">
   <span>已选 {{compared.length}} 项 · 基准 #{{compared[0].id.slice(0,8)}}{{compared.length===1?'，可再选一个实验进行比较':''}}</span>
   <button class="text-btn" @click="selected=[]">清空</button>
   <button v-if="compared.length<=2" class="btn" @click="diagnose(selected)">诊断所选</button>
   <button class="btn primary" :disabled="compared.length<2" @click="showComparison">查看对比</button>
 </div>
 <section class="panel"><div class="panel-heading table-heading"><div><h2>实验记录 <span class="pill quiet">{{rows.length}} 次</span></h2><p>导出包含全部已保存实验，按快照、协议指纹和训练变体区分。</p></div><button class="btn" :disabled="state.exporting" @click="download('experiments','xlsx')"><Download :size="15"/>导出全部实验</button></div><DataState v-if="loading||error||evidence.loading.value" :loading="loading||evidence.loading.value" :error="error" @retry="reload"/><template v-else>
   <div v-if="rows.length" class="lab-filters">
     <input type="search" v-model="filters.query" placeholder="搜索实验编号或训练变体" aria-label="搜索实验"/>
     <select v-model="filters.algorithm" aria-label="筛选算法"><option value="">全部算法</option>
       <option v-for="key in new Set(rows.map(r=>r.algorithm))" :key="key" :value="key">{{algorithmLabel(key)}}</option>
     </select>
     <input type="number" min="0" v-model="filters.seed" placeholder="全部种子" aria-label="筛选种子"/>
     <select v-model="filters.order" aria-label="排序"><option value="recent">最新创建</option><option value="recall">召回率最高</option><option value="ndcg">NDCG 最高</option><option value="coverage">覆盖率最高</option></select>
     <span>{{filteredRows.length}} / {{rows.length}} 次</span>
     <button class="text-btn" @click="filters=defaults()">重置筛选</button>
   </div>
   <div class="table-scroll"><table><thead><tr><th>对比</th><th>实验 / 算法</th><th>状态</th><th class="numeric">Recall@K</th><th class="numeric">NDCG@K</th><th class="numeric">覆盖率</th><th class="numeric">耗时</th><th>创建时间 (UTC+8)</th><th></th></tr></thead><tbody><tr v-for="experiment in filteredRows" :key="experiment.id"><td><input type="checkbox" :disabled="active?.id==='history' || (selected.length>=4&&!selected.includes(experiment.id))" v-model="selected" :value="experiment.id" :aria-label="`对比实验 ${experiment.id}`"/></td><td><strong :title="experiment.id">{{algorithmLabel(experiment.algorithm)}}</strong><span v-if="trainingVariantLabel(experiment) || (experiment.algorithm==='bpr' && active.id!=='history')" class="pill purple evaluation-badge">{{trainingVariantLabel(experiment)||"观看基线"}}</span><small class="cell-subtitle">K={{experiment.config?.top_k||10}} · seed={{experiment.config?.seed??"—"}} · #{{experiment.id.slice(0,8)}}</small><span v-if="active?.id==='history' && protocolFingerprint(experiment)" class="protocol-id" :title="protocolFingerprint(experiment)">协议 {{protocolFingerprint(experiment).slice(0,16)}}…</span><span v-else-if="!protocolFingerprint(experiment)" class="pill quiet evaluation-badge">历史协议 · 缺少统一指纹</span><span v-if="active?.id==='history'" :class="['pill','experiment-source-label',experimentSource(experiment,selectedDataset).tone]" :title="experimentSource(experiment,selectedDataset).detail">{{experimentSource(experiment,selectedDataset).label}}</span></td><td><span :class="['pill',experiment.status==='completed'?'teal':'quiet']"><CheckCircle2 :size="12"/>{{experiment.status==='completed'?'已完成':experiment.status}}</span></td><td class="numeric">{{rankingPercent(experiment.metrics?.recall)}}<small v-if="experiment.metrics?.ci95?.recall" class="metric-interval">95% CI {{intervalText(experiment.metrics.ci95.recall)}}</small></td><td class="numeric">{{rankingPercent(experiment.metrics?.ndcg)}}<small v-if="experiment.metrics?.ci95?.ndcg" class="metric-interval">95% CI {{intervalText(experiment.metrics.ci95.ndcg)}}</small></td><td class="numeric">{{rankingPercent(experiment.metrics?.coverage)}}</td><td class="numeric">{{number(experiment.duration_seconds)}}s</td><td class="date-text">{{shortDate(experiment.created_at)}}</td><td><button class="text-btn" @click="detail=experiment">详情 <ChevronRight :size="13"/></button></td></tr><tr v-if="rows.length&&!filteredRows.length"><td colspan="9" class="table-empty">没有匹配记录，试试清空筛选条件。</td></tr><tr v-if="!rows.length"><td colspan="9" class="table-empty"><FlaskConical :size="30"/><strong>{{evaluation.supported?'从基线开始建立第一组对照':'当前数据尚无可运行的评估协议'}}</strong><p>{{evaluation.supported?'选择推荐算法并运行实验，结果将保存在这里。':evaluation.reason}}</p></td></tr></tbody></table></div></template></section>
 <section v-if="compared.length" class="panel" ref="comparison" tabindex="-1" style="scroll-margin-top:75px"><div class="panel-heading"><div><h2><GitCompareArrows :size="17"/>实验对比</h2><p>仅相同数据版本、Top-K和统一协议指纹的结果可共同比较</p></div><button class="text-btn" @click="selected=[]">清除选择</button></div><p v-if="comparisonMismatches.length" class="comparison-warning">无法共同比较：{{comparisonMismatches.join('、')}}。请选择保存了相同统一协议凭证的已完成实验。</p><Chart v-else-if="compared.length>=2" :option="comparisonOption" :height="285" label="所选推荐实验的召回率、NDCG与覆盖率对比"/><p v-else class="inline-empty">再选择至少一组实验，检查可比条件后生成对比图。</p><PairedComparison :experiments="compared"/><div class="panel-footnote"><Info :size="13"/>不同数据版本或评估协议下的结果不能直接解释为算法优劣。</div></section>
 <div class="note-box"><Info :size="17"/><span v-if="evaluation.supported">六种推荐算法使用统一评估器。BPR-MF在验证段选择参数后只评估一次测试段。SASRec、LightGCN尚未接入此协议；离线指标不能直接证明线上点击率提升。</span><span v-else>{{evaluation.reason}} 后续应先固定官方 split、候选集与已见过滤规则，再建立可比的实验。</span></div>
 </template>
 <template v-if="section==='studies' && study==='prediction'">
   <DataState v-if="researchLoading" :loading="true"/>
 <section v-for="record in predictions" :key="record.filename" class="panel prediction-panel"><div class="panel-heading"><div><h2>LightGBM · 行为预测 <span class="pill teal">真实训练结果</span></h2><p>使用结果中保存的独立时间划分，与排序实验分别报告</p></div><span class="pill quiet">行为预测专题</span></div><div class="prediction-layout"><div class="prediction-summary"><div class="prediction-stats"><div><strong>{{record.metrics?.test?.auc==null?'—':Number(record.metrics.test.auc).toFixed(4)}}</strong><span>测试 AUC</span></div><div><strong>{{record.metrics?.test?.logloss==null?'—':Number(record.metrics.test.logloss).toFixed(4)}}</strong><span>测试 LogLoss</span></div><div><strong>{{number(record.metrics?.test?.rows)}}</strong><span>测试样本</span></div></div><p>预测标签：{{record.protocol?.label||'参见保存的实验协议'}}。输入范围以该实验的特征和历史策略为准。</p><small>数据版本 {{record.dataset_version||record.protocol?.source?.dataset_version}}</small><details class="prediction-protocol"><summary>查看实验配置与版本</summary><pre class="code-block">{{JSON.stringify({protocol:record.protocol,versions:record.versions},null,2)}}</pre></details></div><div class="feature-importance"><h4>特征重要性 · 训练增益占比</h4><Chart :option="featureOption(record)" :height="205" label="LightGBM 训练集特征增益占比"/><p>该图为树模型训练增益，未使用 SHAP，不代表因果贡献。</p></div></div><div class="panel-footnote">{{record.note}} 页面日期、分类与完播阈值不适用于该固定实验结果。</div></section>
 <section v-if="!researchLoading&&!predictions.length&&selectedDataset?.rows" class="panel"><div class="panel-heading"><div><h2>当前版本的行为预测结果</h2><p>只展示数据来源与版本均匹配的已完成结果</p></div></div><div class="research-unavailable">{{researchError||(!evaluation.supported?evaluation.reason:'当前版本尚无可核验的已完成预测实验。历史分数不会用于此版本；请在研究环境完成训练并保留来源凭证后重新读取。')}}</div></section>
 </template>
 <div v-if="detail" class="drawer-backdrop" @click.self="detail=null"><section class="drawer wide-drawer" role="dialog" aria-modal="true" aria-label="实验详情"><div class="drawer-heading"><div><span class="muted">实验凭证 #{{detail.id}}</span><h2>{{algorithmLabel(detail.algorithm)}}</h2><span v-if="trainingVariantLabel(detail)||detail.algorithm==='bpr'" class="pill purple">{{trainingVariantLabel(detail)||(active?.id==='history'?'未标记变体':'观看基线')}}</span></div><button class="icon-btn" @click="detail=null" aria-label="关闭实验详情"><X :size="20"/></button></div><div class="profile-stats"><div><strong>{{rankingPercent(detail.metrics?.recall)}}</strong><span>Recall@K</span></div><div><strong>{{rankingPercent(detail.metrics?.ndcg)}}</strong><span>NDCG@K</span></div><div><strong>{{rankingPercent(detail.metrics?.coverage)}}</strong><span>覆盖率</span></div></div><p :class="['note-box',experimentSource(detail,selectedDataset).tone]">{{experimentSource(detail,selectedDataset).label}}。{{experimentSource(detail,selectedDataset).detail}}</p><button v-if="reusable(detail)" class="btn" @click="reuse(detail)">复用算法、K 和种子</button>
 <button v-if="section==='results' && active?.id!=='history'" class="btn" @click="diagnose([detail.id])">诊断此实验</button>
 <ExperimentCases v-if="section!=='results'||active?.id!=='history'" :key="detail.id" :id="detail.id"/>
 <EvaluationEvidence :experiment="detail"/><h4>实验配置</h4><pre class="code-block">{{JSON.stringify(detail.config,null,2)}}</pre><h4>评估协议</h4><pre class="protocol-block">{{protocolText(detail.protocol)}}</pre><h4>运行日志</h4><pre class="code-block">{{Array.isArray(detail.logs)?detail.logs.join('\n'):detail.logs}}</pre><p class="note-box">零分也是有效实验结果。请结合暖用户覆盖、冷视频、训练已见目标和完整候选目录解读分数；公开历史日志不能证明线上CTR或因果收益。</p></section></div>
 </template>
</template>

<style scoped>
.no-study{text-align:center;padding:42px 18px;color:var(--muted)}
.no-study h2{margin:12px 0;color:var(--text)}
.no-study button{margin:14px 5px 0}
.lab-filters{display:flex;flex-wrap:wrap;gap:10px;align-items:center;padding:0 20px 18px;font-size:13px;color:var(--muted)}
.lab-filters input,.lab-filters select{background:var(--surface);border:1px solid var(--border);color:var(--text);padding:8px 11px;border-radius:8px;min-width:0}
.lab-filters input[type=search]{flex:1 1 190px}
.lab-filters input[type=number]{width:115px}
</style>
