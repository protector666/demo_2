<script setup>
import { computed,onBeforeUnmount,ref,watch } from 'vue'
import { GitBranch,Download,RefreshCw,ExternalLink,Info } from 'lucide-vue-next'
import { state,selectedDataset } from '../store'
import { request,number,shortDate } from '../api'
import { rankingPercent,percentagePoints,intervalText } from '../experiments'
import { benchmarkIssues,confidenceMeaning } from '../vk-benchmark'
import StudyRunner from './StudyRunner.vue'
import DataState from './DataState.vue'
import Chart from './Chart.vue'

const summaries=ref([]),study=ref(null),protocol=ref(null),selectedId=ref(''),loading=ref(false),error=ref(''),exporting=ref(false),exportError=ref('')
const issues=computed(()=>benchmarkIssues(study.value))
const current=computed(()=>study.value?.dataset_version===selectedDataset.value?.version)
let sequence=0
async function refresh(preferred){
  const token=++sequence
  loading.value=true;error.value='';study.value=null
  try{
    const [list,preview]=await Promise.all([request('/vk-benchmarks'),request('/vk-evaluation-protocol')])
    if(token!==sequence)return
    summaries.value=list;protocol.value=preview
    selectedId.value=list.find(x=>x.id===preferred)?.id||list.find(x=>x.dataset_version===selectedDataset.value?.version)?.id||list[0]?.id||''
    if(selectedId.value){const value=await request(`/vk-benchmarks/${selectedId.value}`);if(token===sequence)study.value=value}
  }catch(e){if(token===sequence){error.value=e.message;protocol.value=null}}
  finally{if(token===sequence)loading.value=false}
}
async function choose(){const token=++sequence;loading.value=true;error.value='';study.value=null;try{const value=await request(`/vk-benchmarks/${selectedId.value}`);if(token===sequence)study.value=value}catch(e){if(token===sequence)error.value=e.message}finally{if(token===sequence)loading.value=false}}
function completed(id,dataset){if(dataset===state.dataset)refresh(id)}
async function download(){
  if(!study.value||issues.value.length||exporting.value)return
  exporting.value=true;exportError.value=''
  try{const response=await fetch(`/api/vk-benchmarks/${study.value.id}/bundle`);if(!response.ok)throw new Error('证据完整性检查未通过，无法下载');const url=URL.createObjectURL(await response.blob()),a=document.createElement('a');a.href=url;a.download=`VK_benchmark_${study.value.id}.zip`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}catch(e){exportError.value=e.message}finally{exporting.value=false}
}
watch(()=>JSON.stringify([state.dataset,state.revision]),()=>refresh(),{immediate:true})
onBeforeUnmount(()=>{sequence++})
const counts=computed(()=>study.value?.counts||protocol.value?.protocol?.counts)
const chart=computed(()=>({legend:{top:0,textStyle:{color:state.dark?'#b5c1d8':'#6e7b91'}},grid:{left:55,right:20,top:48,bottom:28},xAxis:{type:'category',data:['Popularity','ItemKNN'],axisLine:{show:false},axisTick:{show:false}},yAxis:{type:'value',min:0,axisLabel:{formatter:'{value}%'},splitLine:{lineStyle:{color:state.dark?'#29334c':'#edf0f6'}}},series:['recall','ndcg'].map((key,i)=>({name:i?'NDCG@10':'Recall@10',type:'bar',barMaxWidth:45,data:['popularity','itemknn'].map(name=>study.value?.results?.[name]?.[key]==null?null:study.value.results[name][key]*100),itemStyle:{color:i?'#29b6a0':'#7569ed',borderRadius:[5,5,0,0]}}))}))
</script>
<template>
  <section class="panel vk-benchmark" aria-label="VK官方划分推荐基线">
    <div class="panel-heading"><div><h2><GitBranch :size="19" class="purple-text"/>官方周次，独立检验</h2><p>Popularity 与不依赖周内顺序的 ItemKNN；保留完整训练历史与固定测试目标。</p></div><button class="btn" :disabled="loading" @click="refresh()"><RefreshCw :size="14"/>读取基线</button></div>
    <StudyRunner endpoint="/vk-benchmark-jobs" storage-key="pulselens-active-vk-benchmark" :official-weeks="true" title="运行 VK 官方划分基线" description="train 00–24 周 · validation 25 周 · test 26 周 · 固定 Top10" button-label="运行或复用完整基线" completion-message="VK基线已完成，参数选择与逐用户证据已保存" footnote="近邻数20/50/100仅按验证NDCG选择，测试只评估选定方案。相同源码、快照与配方复用已有结果。全局日期、周次、分类与完播阈值不改变本研究。取消后不发布未完成结果。" @completed="completed"/>
    <DataState v-if="loading||error" :loading="loading" :error="error" @retry="refresh()"/>
    <template v-else>
      <div v-if="counts" class="vk-counts"><article><strong>{{number(counts.candidate_items)}}</strong><span>训练可见视频目录</span></article><article><strong>{{number(counts.valid.evaluated_users)}} / {{number(counts.test.evaluated_users)}}</strong><span>验证 / 测试合格用户</span></article><article><strong>{{number(counts.test.target_events)}}</strong><span>测试不同用户—目标对</span></article></div>
      <div v-if="summaries.length" class="vk-controls"><label class="field-label">已保存的 VK 基线<select v-model="selectedId" @change="choose"><option v-for="entry in summaries" :key="entry.id" :value="entry.id">{{shortDate(entry.created_at)}} · {{entry.dataset_version}}</option></select></label><button class="btn" :disabled="!study||issues.length>0||exporting" @click="download"><Download :size="14"/>{{exporting?'正在打包…':'下载完整证据 ZIP'}}</button><a v-if="study&&!issues.length" class="btn" :href="`/api/vk-benchmarks/${study.id}/report`" target="_blank" rel="noopener"><ExternalLink :size="14"/>可读报告</a></div>
      <p v-if="exportError" class="error-message">{{exportError}}</p>
      <div v-if="issues.length" class="comparison-warning" role="alert">{{issues.join('；')}}。无法将不完整凭证展示为已核验成绩。</div>
      <div v-else-if="study" class="vk-results"><p><span :class="['pill',current?'teal':'quiet']">{{current?'当前数据版本':'历史数据版本'}}</span> <code>{{study.dataset_version}}</code></p><Chart :option="chart" :height="265" label="VK相同官方划分下的Popularity与ItemKNN测试指标"/><div class="table-scroll"><table><thead><tr><th>模型</th><th>测试 Recall@10</th><th>测试 NDCG@10</th><th>目录覆盖率</th></tr></thead><tbody><tr v-for="name in ['popularity','itemknn']" :key="name"><td><strong>{{name==='popularity'?'Popularity':'ItemKNN'}}</strong><small class="cell-subtitle">{{name==='popularity'?'训练正例用户支持数':`验证选定近邻数 ${study.selection.neighbors}`}}</small></td><td>{{rankingPercent(study.results[name].recall)}}<small class="cell-subtitle">95% CI {{intervalText(study.results[name].ci95?.recall)}}</small></td><td>{{rankingPercent(study.results[name].ndcg)}}<small class="cell-subtitle">95% CI {{intervalText(study.results[name].ci95?.ndcg)}}</small></td><td>{{rankingPercent(study.results[name].coverage)}}</td></tr></tbody></table></div><h3>ItemKNN − Popularity · 相同用户配对</h3><div class="vk-paired"><article v-for="key in ['recall','ndcg']" :key="key"><strong>{{key==='recall'?'Recall@10':'NDCG@10'}} {{percentagePoints(study.paired.metrics[key].difference)}}</strong><p>95% CI {{percentagePoints(study.paired.metrics[key].ci_lower)}} 至 {{percentagePoints(study.paired.metrics[key].ci_upper)}}</p><small>{{confidenceMeaning(study.paired.metrics[key])}}</small></article></div><details><summary>验证选参：完整近邻数网格</summary><div class="table-scroll"><table><thead><tr><th>近邻数</th><th>验证 Recall@10</th><th>验证 NDCG@10</th><th>选择</th></tr></thead><tbody><tr v-for="point in study.selection.grid" :key="point.neighbors"><td>{{point.neighbors}}</td><td>{{rankingPercent(point.metrics.recall)}}</td><td>{{rankingPercent(point.metrics.ndcg)}}</td><td>{{point.neighbors===study.selection.neighbors?'验证选定':'未选定'}}</td></tr></tbody></table></div></details><details><summary>协议与计算配方指纹</summary><pre class="code-block">{{JSON.stringify({protocol:study.protocol_fingerprint,snapshot:study.snapshot_sha256,recipe:study.recipe_fingerprint},null,2)}}</pre></details><ul class="evidence-warnings"><li v-for="text in study.limitations" :key="text">{{text}}</li></ul></div>
      <div v-else class="evidence-empty"><strong>评估协议已准备，尚未保存本版本基线</strong><p>运行后将保存两个模型的固定测试成绩、验证网格、逐用户排名、配对区间和完整源码凭证。</p></div>
      <details v-if="counts" class="vk-diagnostics"><summary>查看暖用户、冷视频与目标排除分母</summary><div class="table-scroll"><table><thead><tr><th>正例观测去向（按固定顺序）</th><th>验证周</th><th>测试周</th></tr></thead><tbody><tr v-for="(label,key) in {positive_events:'全部相关观测',cold_user_events:'非暖用户排除',cold_item_events:'冷视频排除（非暖用户后）',seen_target_events:'训练已见排除',duplicate_target_events:'重复目标合并',target_events:'最终不同目标对'}" :key="key"><td>{{label}}</td><td>{{number(counts.valid[key])}}</td><td>{{number(counts.test[key])}}</td></tr></tbody></table></div><p class="field-help">暖用户至少有2个不同训练相关视频。两个留出分区只过滤训练曝光，不吸收验证反馈。目录外冷视频保留排除计数，不将缺失预测当零分或从说明中隐藏。</p></details>
    </template>
    <div class="panel-footnote"><Info :size="14"/>VK结果独立保存。原ShortVideo的时间划分、模型和研究保持原口径；此处的项目评估规则不等同于官方挑战赛全部协议。</div>
  </section>
</template>
<style scoped>
.vk-counts{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px;padding:24px}.vk-counts article{padding:18px;background:var(--subtle,var(--subtle));border-radius:10px}.vk-counts strong{display:block;font-size:26px;color:var(--text)}.vk-counts span{display:block;color:var(--muted);font-size:12px;margin-top:5px}.vk-controls{display:flex;gap:14px;align-items:flex-end;flex-wrap:wrap;padding:0 24px 20px}.vk-controls label{flex:1;min-width:200px}.vk-results{padding:0 24px 22px;min-width:0}.vk-results h3{font-size:14px;margin:24px 0 12px}.vk-results details{margin-top:18px}.vk-results summary,.vk-diagnostics summary{cursor:pointer;font-size:12px;color:var(--purple);padding:6px 0}.vk-results code{overflow-wrap:anywhere;font-size:12px}.vk-paired{display:grid;grid-template-columns:1fr 1fr;gap:16px}.vk-paired article{border:1px solid var(--border);border-radius:10px;padding:16px;overflow-wrap:anywhere}.vk-paired strong{font-size:13px}.vk-paired p,.vk-paired small{font-size:12px;line-height:1.8;color:var(--muted)}.vk-diagnostics{padding:0 24px 22px}.vk-benchmark .comparison-warning,.vk-benchmark .error-message{margin:16px 24px}.vk-benchmark table td{white-space:normal;min-width:90px}.vk-benchmark .field-help{line-height:1.8}@media(max-width:650px){.vk-counts{grid-template-columns:1fr;padding:17px;gap:9px}.vk-counts article{padding:12px 16px}.vk-counts strong{font-size:23px}.vk-controls,.vk-results,.vk-diagnostics{padding-left:17px;padding-right:17px}.vk-controls{align-items:stretch}.vk-controls label{min-width:0;flex-basis:100%}.vk-paired{grid-template-columns:1fr}.panel-heading{align-items:flex-start;gap:10px}.panel-heading h2{font-size:16px}}
</style>
