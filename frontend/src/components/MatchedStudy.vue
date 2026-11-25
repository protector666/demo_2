<script setup>
import { computed,onBeforeUnmount,ref,watch } from 'vue'
import { Scale,RefreshCw,Download,Fingerprint,Info,Check } from 'lucide-vue-next'
import { state,selectedDataset } from '../store'
import { request,queryString,number,shortDate } from '../api'
import { matchedComparisons,matchedStudyIssues } from '../matched-studies'
import { seedSummary,intervalMeaning } from '../studies'
import { rankingPercent,percentagePoints } from '../experiments'
import DataState from './DataState.vue'
import StudyRunner from './StudyRunner.vue'

const summaries=ref([]),study=ref(null),selectedId=ref(''),loading=ref(false),error=ref('')
const metric=ref('recall'),exporting=ref(false),exportError=ref('')
const metricLabels={recall:'Recall@10',ndcg:'NDCG@10',coverage:'目录覆盖率'}
const issues=computed(()=>matchedStudyIssues(study.value))
const current=computed(()=>study.value?.dataset_id===state.dataset&&study.value?.dataset_version===selectedDataset.value?.version)
const comparisons=computed(()=>matchedComparisons.map(spec=>({...spec,result:study.value?.comparisons?.find(row=>row.id===spec.id)})))
const savedSummary=computed(()=>summaries.value.find(row=>row.id===study.value?.id))
let sequence=0
async function detail(id,token){if(!id){study.value=null;return}const value=await request(`/matched-studies/${encodeURIComponent(id)}`);if(token===sequence)study.value=value}
async function refresh(preferredId){
  const token=++sequence,dataset=state.dataset
  loading.value=true;error.value='';study.value=null;exportError.value=''
  try{
    const values=await request(`/matched-studies?${queryString({dataset_id:dataset})}`)
    if(token!==sequence)return
    summaries.value=values
    const preferred=preferredId||selectedId.value
    selectedId.value=values.some(row=>row.id===preferred)?preferred:(values.find(row=>row.dataset_version===selectedDataset.value?.version)?.id||values[0]?.id||'')
    await detail(selectedId.value,token)
  }catch(e){if(token===sequence){error.value=e.message;summaries.value=[]}}
  finally{if(token===sequence)loading.value=false}
}
async function choose(){const token=++sequence;loading.value=true;error.value='';study.value=null;try{await detail(selectedId.value,token)}catch(e){if(token===sequence)error.value=e.message}finally{if(token===sequence)loading.value=false}}
function finished(id,dataset){if(dataset===state.dataset)refresh(id)}
async function exportStudy(){
  const id=study.value?.id
  if(!id||issues.value.length)return
  exporting.value=true;exportError.value=''
  try{
    const response=await fetch(`/api/matched-studies/${encodeURIComponent(id)}/bundle`)
    if(!response.ok){const body=await response.json().catch(()=>({}));throw new Error(typeof body.detail==='string'?body.detail:'匹配对照复现包导出失败')}
    const url=URL.createObjectURL(await response.blob()),link=document.createElement('a')
    link.href=url;link.download=`PulseLens_matched_${id}.zip`;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000)
  }catch(e){exportError.value=e.message}
  finally{exporting.value=false}
}
watch(()=>JSON.stringify([state.dataset,state.revision]),()=>{selectedId.value='';refresh()},{immediate:true})
onBeforeUnmount(()=>{sequence+=1})
</script>

<template>
  <section class="panel matched-study" aria-label="逐用户正例数量匹配对照">
    <div class="panel-heading matched-heading"><div><h2><Scale :size="19" class="purple-text"/>数量相同后，时长筛选还有效吗？</h2><p>给每位用户保留相同数量的训练正例，比较时长筛选与训练段随机筛选。</p></div><button class="btn" :disabled="loading" @click="refresh()"><RefreshCw :size="14"/>读取匹配对照</button></div>
    <StudyRunner endpoint="/matched-study-jobs" storage-key="pulselens-active-matched-study-job" title="建立逐用户等量对照" description="需要同一快照下已完成的四组消融研究。复用原时长组，最多新增两种等量对照 × 3 个种子；兼容的已保存运行会复用。" button-label="运行正例数量匹配对照" completion-message="匹配对照已完成，真实结果与选样凭证已保存" @completed="finished"/>
    <DataState v-if="loading||error" :loading="loading" :error="error" @retry="refresh()"/>
    <div v-else-if="!summaries.length" class="matched-empty"><Scale :size="27"/><h3>此数据源尚无已保存的匹配对照</h3><p>完成四组消融研究后，可进一步检查结果差异是否与训练正例数量有关。</p></div>
    <template v-else>
      <div class="matched-controls"><label class="field-label">已保存匹配对照<select v-model="selectedId" @change="choose"><option v-for="summary in summaries" :key="summary.id" :value="summary.id">{{shortDate(summary.created_at)}} · {{summary.dataset_version}} · #{{summary.id.slice(0,8)}}</option></select></label><button class="btn" :disabled="!study||exporting||issues.length>0" @click="exportStudy"><Download :size="14"/>{{exporting?'正在打包…':'完整匹配对照 ZIP'}}</button></div>
      <p v-if="exportError" class="error-message matched-error" role="alert">{{exportError}}</p>
      <template v-if="study">
        <div class="matched-provenance"><span :class="['pill',current?'purple':'quiet']">{{current?'当前数据版本的研究':'历史数据版本的研究'}}</span><span>{{study.dataset_version}}</span><span>种子 {{study.seeds?.join(' / ')}}</span></div>
        <ul v-if="issues.length" class="matched-issues" role="alert"><li v-for="issue in issues" :key="issue">{{issue}}</li></ul>
        <template v-else>
          <p class="matched-fixed-target"><strong>{{number(study.counts?.test_users)}} 位测试用户 · {{number(study.counts?.target_events)}} 个用户—目标对 · {{number(study.counts?.candidate_items)}} 个候选视频。</strong>评价目标、训练已见过滤与原研究一致，日期、分类和完播滑块均不改变本研究。保留显式正向互动，只在训练段候选正例中选择其余样本。</p>
          <div class="matched-metric-control"><label class="field-label">查看指标<select v-model="metric"><option value="recall">Recall@10</option><option value="ndcg">NDCG@10</option><option value="coverage">目录覆盖率</option></select></label><p>结果为 3 个种子的均值 ± 样本标准差，标准差不是置信区间。</p></div>
          <div class="matched-grid" aria-label="两项逐用户等量对照"><div class="matched-grid-head">训练侧对照</div><div class="matched-grid-head">时长筛选</div><div class="matched-grid-head">等量随机筛选</div><template v-for="comparison in comparisons" :key="comparison.id"><div class="matched-row-label">{{comparison.id==='duration'?'观看正例池':'多行为正例池'}}<small><Check :size="12"/>逐用户对数一致</small></div><article class="matched-cell"><h3>{{comparison.target}}</h3><strong>{{seedSummary(comparison.result?.aggregate?.target?.[metric])}}</strong><small>{{metricLabels[metric]}} · 复用原研究 3 次运行</small></article><article class="matched-cell matched-control-cell"><h3>{{comparison.control}}</h3><strong>{{seedSummary(comparison.result?.aggregate?.control?.[metric])}}</strong><small>{{metricLabels[metric]}} · 匹配组 3 次运行</small></article></template></div>
          <details class="matched-detail"><summary>查看逐用户数量匹配与训练预算</summary><p>匹配单位是每用户去重后的正例视频对，含零正例用户。一个正例对可能对应多个事件，所以事件量不要求一致；验证选出的训练轮数也可能不同。这里列出真实轮数与更新量，不将数量匹配解释为完全相同的优化过程。</p><div class="table-scroll"><table><thead><tr><th>对照 / 种子</th><th>训练组</th><th class="numeric">正例对数</th><th class="numeric">正例事件</th><th class="numeric">所选轮数</th><th class="numeric">三元组更新</th><th>匹配检查</th></tr></thead><tbody><template v-for="comparison in comparisons" :key="comparison.id"><template v-for="run in comparison.result?.runs||[]" :key="run.seed"><tr><td rowspan="2">{{comparison.target}} / {{run.seed}}</td><td>{{comparison.target}}</td><td class="numeric">{{number(run.support.target_pairs)}}</td><td class="numeric">{{number(run.target_training?.selected_positive_events)}}</td><td class="numeric">{{number(run.target_selected?.epochs)}}</td><td class="numeric">{{number(run.target_training?.optimizer_triplet_updates)}}</td><td rowspan="2">逐用户一致<small>已知正向互动均保留</small></td></tr><tr><td>{{comparison.control}}</td><td class="numeric">{{number(run.support.control_pairs)}}</td><td class="numeric">{{number(run.control_training?.selected_positive_events)}}</td><td class="numeric">{{number(run.control_selected?.epochs)}}</td><td class="numeric">{{number(run.control_training?.optimizer_triplet_updates)}}</td></tr></template></template></tbody></table></div></details>
          <details class="matched-detail"><summary>查看分种子指标和同用户配对区间</summary><p>差值方向为“时长筛选 − 等量随机筛选”，以相同用户计算 95% bootstrap 区间。每个种子的区间不能概括训练波动；多项比较未作显著性校正。</p><div class="table-scroll"><table><thead><tr><th>对照 / 训练种子</th><th>指标</th><th class="numeric">时长筛选</th><th class="numeric">等量随机</th><th class="numeric">差值</th><th class="numeric">95% 用户差值区间</th><th>该次运行</th></tr></thead><tbody><template v-for="comparison in comparisons" :key="comparison.id"><template v-for="run in comparison.result?.runs||[]" :key="run.seed"><tr v-for="[key,label] in [['recall','Recall@10'],['ndcg','NDCG@10']]" :key="key"><td>{{comparison.target}} / {{run.seed}}<small>bootstrap {{run.paired.bootstrap_seed}}</small></td><td>{{label}}</td><td class="numeric">{{rankingPercent(run.target_metrics[key])}}</td><td class="numeric">{{rankingPercent(run.control_metrics[key])}}</td><td class="numeric">{{percentagePoints(run.paired.metrics?.[key]?.difference)}}</td><td class="numeric">{{percentagePoints(run.paired.metrics?.[key]?.ci_lower)}} 至 {{percentagePoints(run.paired.metrics?.[key]?.ci_upper)}}</td><td>{{intervalMeaning(run.paired.metrics?.[key])}}</td></tr></template></template></tbody></table></div></details>
          <details class="matched-detail"><summary>查看数据、选样与模型凭证</summary><dl class="matched-identities"><div><dt><Fingerprint :size="13"/>共同评价协议</dt><dd>{{study.protocol_fingerprint}}</dd></div><div><dt>输入快照 SHA256</dt><dd>{{study.snapshot_sha256}}</dd></div><div><dt>关联原研究</dt><dd>#{{study.parent_study.id}}</dd></div><div><dt>原研究清单 SHA256</dt><dd>{{study.parent_study.manifest_sha256}}</dd></div><div v-if="savedSummary?.manifest_sha256"><dt>匹配研究清单 SHA256</dt><dd>{{savedSummary.manifest_sha256}}</dd></div></dl><div class="table-scroll"><table><thead><tr><th>对照 / 种子</th><th>原时长组实验</th><th>匹配组实验</th></tr></thead><tbody><template v-for="comparison in comparisons" :key="comparison.id"><tr v-for="run in comparison.result?.runs||[]" :key="run.seed"><td>{{comparison.target}} / {{run.seed}}</td><td><a class="text-btn" :href="`/api/experiments/${encodeURIComponent(run.target_experiment_id)}/artifact`">#{{run.target_experiment_id.slice(0,8)}} JSON</a></td><td><a class="text-btn" :href="`/api/experiments/${encodeURIComponent(run.control_experiment_id)}/artifact`">#{{run.control_experiment_id.slice(0,8)}} JSON</a></td></tr></template></tbody></table></div><p>ZIP 保存研究清单、逐用户评价、模型参数与选中正例对的选样凭证，便于独立核对。</p></details>
          <div class="matched-conclusion"><Info :size="17"/><div><h3>如何解释这组对照</h3><p>正例数量已按用户匹配。选样种子与训练种子一同变化，3 次配对运行仍不足以分离全部选样和优化波动，也不能证明线上效果。来源质量仍按原数据版本保留。</p><ul v-if="study.limitations?.length"><li v-for="limit in study.limitations" :key="limit">{{limit}}</li></ul></div></div>
        </template>
      </template>
    </template>
  </section>
</template>

<style scoped>
.matched-heading{align-items:center;padding-bottom:18px}.matched-heading h2{display:flex;align-items:center}.matched-controls,.matched-metric-control{display:flex;align-items:flex-end;justify-content:space-between;gap:18px;padding:20px 24px}.matched-controls .field-label{min-width:0;max-width:72%}.matched-controls select{max-width:100%}.matched-metric-control{align-items:center;padding:0;margin:20px 24px}.matched-metric-control p{font-size:12px;color:var(--muted);line-height:1.8;margin:0}.matched-provenance{display:flex;gap:12px;align-items:center;flex-wrap:wrap;padding:0 24px;font-size:12px;color:var(--muted);overflow-wrap:anywhere}.matched-fixed-target{font-size:12px;color:var(--muted);line-height:1.9;padding:0 24px;max-width:100ch}.matched-fixed-target strong{color:var(--text)}.matched-grid{display:grid;grid-template-columns:150px minmax(0,1fr) minmax(0,1fr);gap:1px;margin:0 24px 24px;border:1px solid var(--border);border-radius:9px;overflow:hidden;background:var(--border)}.matched-grid-head,.matched-row-label{padding:15px 17px;background:var(--subtle);font-size:12px;font-weight:600;display:flex;flex-direction:column;justify-content:center;gap:9px}.matched-row-label small{display:flex;align-items:center;gap:4px;font-size:12px;color:var(--muted);font-weight:400}.matched-cell{padding:20px;background:var(--surface);min-width:0}.matched-control-cell{background:var(--subtle)}.matched-cell h3{font-size:13px;margin:0 0 15px;line-height:1.7}.matched-cell strong{display:block;font-size:17px;line-height:1.7;overflow-wrap:anywhere;letter-spacing:-.3px}.matched-cell>small{display:block;color:var(--muted);font-size:12px;margin-top:6px;line-height:1.7}.matched-detail{border-top:1px solid var(--border);padding:17px 24px}.matched-detail summary{cursor:pointer;font-size:13px;font-weight:600}.matched-detail p{font-size:12px;color:var(--muted);line-height:1.9;max-width:80ch}.matched-detail table{min-width:790px;margin-top:14px}.matched-detail td{font-size:12px}.matched-detail td small{display:block;color:var(--muted);font-size:12px;margin-top:5px}.matched-detail .text-btn{font-size:12px}.matched-identities{display:grid;grid-template-columns:1fr 1fr;gap:18px}.matched-identities dt{font-size:12px;color:var(--muted);margin-bottom:6px;display:flex;gap:6px;align-items:center}.matched-identities dd{margin:0;font-size:12px;line-height:1.8;overflow-wrap:anywhere}.matched-conclusion{display:flex;gap:12px;margin:0 24px 24px;padding:16px 18px;background:var(--subtle);border-radius:9px}.matched-conclusion>svg{flex-shrink:0;color:var(--purple);margin-top:2px}.matched-conclusion h3{font-size:13px;margin:0 0 6px}.matched-conclusion p,.matched-conclusion li{color:var(--muted);font-size:12px;line-height:1.9;margin:0}.matched-conclusion ul{padding-left:18px;margin-bottom:0}.matched-empty{text-align:center;padding:30px 24px;color:var(--muted)}.matched-empty h3{font-size:14px;color:var(--text)}.matched-empty p{font-size:12px;line-height:1.8}.matched-issues{margin:18px 24px;padding:13px 30px;line-height:1.9;font-size:12px;border:1px solid var(--border);border-radius:9px;color:var(--text);background:color-mix(in srgb,var(--amber) 12%,var(--surface))}.matched-error{margin:0 24px 15px}
@media(max-width:760px){.matched-heading,.matched-controls,.matched-metric-control{align-items:stretch;flex-direction:column;gap:13px}.matched-controls,.matched-detail{padding:17px}.matched-controls .field-label{max-width:100%}.matched-controls select{width:100%;min-width:0}.matched-controls>.btn{align-self:flex-start}.matched-provenance{padding:0 17px;gap:9px}.matched-fixed-target{padding:0 17px}.matched-metric-control{margin:17px}.matched-grid{grid-template-columns:75px minmax(0,1fr) minmax(0,1fr);margin:0 17px 20px}.matched-grid-head,.matched-row-label{padding:11px 8px;font-size:12px;line-height:1.8}.matched-row-label small{font-size:12px;align-items:flex-start}.matched-row-label svg{flex-shrink:0;margin-top:3px}.matched-cell{padding:13px 9px}.matched-cell h3{font-size:12px;margin-bottom:11px}.matched-cell strong{font-size:13px;letter-spacing:0;line-height:1.8}.matched-cell>small{font-size:12px;line-height:1.8}.matched-identities{grid-template-columns:1fr}.matched-conclusion{margin:0 17px 20px;padding:14px}.matched-issues{margin:17px}.matched-error{margin-left:17px;margin-right:17px}}
</style>
