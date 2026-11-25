<script setup>
import { computed,onBeforeUnmount,ref,watch } from 'vue'
import { FlaskConical,RefreshCw,Download,Fingerprint,Info } from 'lucide-vue-next'
import { state,selectedDataset } from '../store'
import { request,queryString,number,shortDate } from '../api'
import { factorCells,studyIssues,seedSummary,intervalMeaning,trainingCoverage } from '../studies'
import { rankingPercent,percentagePoints } from '../experiments'
import DataState from './DataState.vue'
import StudyRunner from './StudyRunner.vue'

const summaries=ref([]),study=ref(null),selectedId=ref(''),loading=ref(false),error=ref('')
const metric=ref('recall'),exporting=ref(false),exportError=ref('')
const metricLabels={recall:'Recall@10',ndcg:'NDCG@10',coverage:'目录覆盖率'}
const issues=computed(()=>studyIssues(study.value))
const current=computed(()=>study.value?.dataset_id===state.dataset&&study.value?.dataset_version===selectedDataset.value?.version)
const cells=computed(()=>factorCells.map(cell=>({...cell,result:study.value?.variants?.find(row=>row.duration_calibrated===cell.duration&&row.multi_behavior===cell.behavior)})))
const savedSummary=computed(()=>summaries.value.find(row=>row.id===study.value?.id))
let sequence=0
async function detail(id,token){
  if(!id){study.value=null;return}
  const value=await request(`/studies/${encodeURIComponent(id)}`)
  if(token===sequence)study.value=value
}
async function refresh(preferredId){
  const token=++sequence,dataset=state.dataset
  loading.value=true;error.value='';study.value=null
  try{
    const values=await request(`/studies?${queryString({dataset_id:dataset})}`)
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
function pairedRows(variant){return variant.paired||[]}
function trialValue(run){return run.training_summary||{}}
async function exportStudy(){
  if(!study.value?.id)return
  exporting.value=true;exportError.value=''
  try{
    const response=await fetch(`/api/studies/${encodeURIComponent(study.value.id)}/bundle`)
    if(!response.ok){const body=await response.json().catch(()=>({}));throw new Error(typeof body.detail==='string'?body.detail:'研究复现包导出失败')}
    const url=URL.createObjectURL(await response.blob()),link=document.createElement('a')
    link.href=url;link.download=`PulseLens_study_${study.value.id}.zip`;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000)
  }catch(e){exportError.value=e.message}
  finally{exporting.value=false}
}
watch(()=>JSON.stringify([state.dataset,state.revision]),()=>{selectedId.value='';refresh()},{immediate:true})
onBeforeUnmount(()=>{sequence+=1})
</script>

<template>
  <section class="panel ablation-study" aria-label="固定目标的消融研究">
    <div class="panel-heading study-heading"><div><h2><FlaskConical :size="19" class="purple-text"/>固定评价目标，检验训练标签</h2><p>四组训练因素 × 相同种子，区分时长校准与正向互动各自带来的变化。</p></div><button class="btn" :disabled="loading" @click="refresh()"><RefreshCw :size="14"/>读取研究结果</button></div>
    <StudyRunner @completed="finished"/>
    <DataState v-if="loading||error" :loading="loading" :error="error" @retry="refresh()"/>
    <div v-else-if="!summaries.length" class="study-empty"><FlaskConical :size="27"/><h3>此数据源尚无已保存的消融研究</h3><p>运行研究后，这里将显示四组真实训练结果、相同用户的差值区间和来源凭证。</p></div>
    <template v-else>
      <div class="study-controls"><label class="field-label">已保存研究<select v-model="selectedId" @change="choose"><option v-for="summary in summaries" :key="summary.id" :value="summary.id">{{shortDate(summary.created_at)}} · {{summary.dataset_version}} · #{{summary.id.slice(0,8)}}</option></select></label><button class="btn" :disabled="!study||exporting||issues.length>0" @click="exportStudy"><Download :size="14"/>{{exporting?'正在打包…':'完整研究复现包 ZIP'}}</button></div>
      <p v-if="exportError" class="error-message" role="alert">{{exportError}}</p>
      <template v-if="study">
        <div class="study-provenance"><span :class="['pill',current?'purple':'quiet']">{{current?'当前数据版本的研究':'历史数据版本的研究'}}</span><span>{{study.dataset_version}}</span><span>固定种子 {{study.seeds?.join(' / ')}}</span></div>
        <ul v-if="issues.length" class="study-issues" role="alert"><li v-for="issue in issues" :key="issue">{{issue}}</li></ul>
        <template v-else>
          <dl class="study-identities"><div><dt><Fingerprint :size="13"/>共同评价协议</dt><dd>{{study.protocol_fingerprint}}</dd></div><div><dt>固定输入快照</dt><dd>{{study.snapshot_sha256}}</dd></div></dl>
          <dl v-if="savedSummary?.manifest_sha256" class="study-identities"><div><dt>完整研究清单 SHA256</dt><dd>{{savedSummary.manifest_sha256}}</dd></div></dl>
          <p class="study-fixed-target"><strong>{{number(study.counts?.test_users)}} 位测试用户 · {{number(study.counts?.target_events)}} 个用户—目标对 · {{number(study.counts?.candidate_items)}} 个候选视频。</strong>四组使用相同评价目标、目录和训练已见过滤；只改变训练侧标签。页面日期、分类和完播滑块不改变本研究的评价目标。相同参数网格和训练轮数下，标签数量仍会改变更新次数；本研究不是匹配正例数量的因果对照。</p>
          <div class="study-metric-control"><label class="field-label">查看指标<select v-model="metric"><option value="recall">Recall@10</option><option value="ndcg">NDCG@10</option><option value="coverage">目录覆盖率</option></select></label><p>单元格为相同种子运行的均值 ± 样本标准差。标准差描述训练波动，不是置信区间。</p></div>
          <div class="factor-matrix" aria-label="时长校准与多行为的四组实验"><div class="factor-axis">训练标签因素</div><div class="factor-axis">多行为关闭</div><div class="factor-axis">多行为开启</div><template v-for="duration in [false,true]" :key="String(duration)"><div class="factor-row-label">{{duration?'时长校准开启':'时长校准关闭'}}</div><article v-for="cell in cells.filter(value=>value.duration===duration)" :key="cell.label" :class="['factor-cell',{'factor-baseline':!cell.duration&&!cell.behavior}]"><span v-if="!cell.duration&&!cell.behavior" class="pill quiet">共同基线</span><h3>{{cell.label}}</h3><p>{{cell.hint}}</p><strong>{{seedSummary(cell.result?.aggregate?.[metric])}}</strong><small>{{metricLabels[metric]}} · {{cell.result?.runs.length}} 次真实运行</small><small v-if="trainingCoverage(cell.result?.runs?.[0]?.training_summary)?.zero">固定队列保留 {{number(trainingCoverage(cell.result.runs[0].training_summary).zero)}} 位零训练正例用户</small></article></template></div>
          <details class="study-detail"><summary>查看分种子成绩与已保存实验</summary><div class="table-scroll"><table><thead><tr><th>训练组</th><th>种子</th><th class="numeric">Recall@10</th><th class="numeric">NDCG@10</th><th class="numeric">覆盖率</th><th>训练凭证</th><th>实验</th></tr></thead><tbody><template v-for="cell in cells" :key="cell.label"><tr v-for="run in cell.result?.runs||[]" :key="`${cell.label}-${run.seed}`"><td>{{cell.label}}</td><td>{{run.seed}}</td><td class="numeric">{{rankingPercent(run.metrics?.recall)}}</td><td class="numeric">{{rankingPercent(run.metrics?.ndcg)}}</td><td class="numeric">{{rankingPercent(run.metrics?.coverage)}}</td><td><span v-if="trialValue(run).selected_positive_pairs!=null">{{number(trialValue(run).selected_positive_pairs)}} 对训练正例</span><span v-else>见实验复现包</span><small v-if="trainingCoverage(trialValue(run))">测试零正例用户 {{number(trainingCoverage(trialValue(run)).zero)}} / {{number(trainingCoverage(trialValue(run)).users)}}，保持分母</small></td><td><a class="text-btn" :href="`/api/experiments/${encodeURIComponent(run.experiment_id)}/artifact`">#{{run.experiment_id.slice(0,8)}} JSON</a></td></tr></template></tbody></table></div></details>
          <details class="study-detail"><summary>查看同用户配对差值区间</summary><p>每行对比该训练种子下的训练组与观看基线；bootstrap 种子单独列出。差值方向为“该组 − 基线”；以下区间按用户计算，不覆盖训练种子或来源缺陷，也未据此宣称总体改进。</p><div class="table-scroll"><table><thead><tr><th>训练组 / 训练种子</th><th>指标</th><th class="numeric">平均差值</th><th class="numeric">95% 用户差值区间</th><th>该次运行</th></tr></thead><tbody><template v-for="cell in cells.filter(value=>value.duration||value.behavior)" :key="cell.label"><template v-for="pair in pairedRows(cell.result)" :key="pair.seed"><tr v-for="[key,label] in [['recall','Recall@10'],['ndcg','NDCG@10']]" :key="key"><td>{{cell.label}} / {{pair.training_seed}}<small>bootstrap 种子 {{pair.bootstrap_seed}}</small></td><td>{{label}}</td><td class="numeric">{{percentagePoints(pair.metrics?.[key]?.difference)}}</td><td class="numeric">{{percentagePoints(pair.metrics?.[key]?.ci_lower)}} 至 {{percentagePoints(pair.metrics?.[key]?.ci_upper)}}</td><td>{{intervalMeaning(pair.metrics?.[key])}}</td></tr></template></template></tbody></table></div></details>
          <details v-if="study.factorial_effects?.length" class="study-detail"><summary>查看两个因素的主效应与交互</summary><p>时长主效应为 [(时长 − 基线) + (联合 − 多行为)] / 2；多行为主效应同理。交互为联合 − 时长 − 多行为 + 基线。每个种子在相同用户内计算，以下多项比较未作显著性校正。</p><div class="table-scroll"><table><thead><tr><th>训练种子 / 指标</th><th>因素对照</th><th class="numeric">平均差值</th><th class="numeric">95% 用户差值区间</th><th>该次运行</th></tr></thead><tbody><template v-for="effect in study.factorial_effects" :key="effect.seed"><template v-for="[key,label] in [['recall','Recall@10'],['ndcg','NDCG@10']]" :key="key"><tr v-for="[factor,factorLabel] in [['duration_main','时长主效应'],['multi_main','多行为主效应'],['interaction','两因素交互']]" :key="factor"><td>{{effect.seed}} / {{label}}</td><td>{{factorLabel}}</td><td class="numeric">{{percentagePoints(effect.metrics?.[key]?.[factor]?.difference)}}</td><td class="numeric">{{percentagePoints(effect.metrics?.[key]?.[factor]?.ci_lower)}} 至 {{percentagePoints(effect.metrics?.[key]?.[factor]?.ci_upper)}}</td><td>{{intervalMeaning(effect.metrics?.[key]?.[factor])}}</td></tr></template></template></tbody></table></div></details><details class="study-detail"><summary>查看训练段校准规则与阈值</summary><dl class="study-rules"><div><dt>拟合分区</dt><dd>{{study.calibration?.fit_partition==='train'?'仅训练段':'请检查保存的拟合分区'}}</dd></div><div><dt>校准方法</dt><dd>{{study.calibration?.method||'未保存'}}</dd></div><div><dt>预定时长分位点</dt><dd>{{study.calibration?.duration_quantile_positions?.join(' / ')||'未保存'}}</dd></div><div><dt>训练拟合事件</dt><dd>{{number(study.calibration?.fitted_summary?.fit_rows)}}</dd></div><div><dt>拟合后的时长分位边界 / 秒</dt><dd>{{study.calibration?.fitted_summary?.duration_quantiles?.map(number).join(' / ')||'未保存'}}</dd></div><div><dt>每桶最少支持量</dt><dd>{{number(study.calibration?.min_support)}}</dd></div><div><dt>观看分位阈值</dt><dd>{{study.calibration?.threshold??'未保存'}}</dd></div><div><dt>训练正例规则</dt><dd>{{study.calibration?.positive_rule||'未保存'}}</dd></div></dl><div v-if="study.calibration?.fitted_summary?.bins?.length" class="table-scroll"><table><thead><tr><th>训练桶</th><th class="numeric">训练支持事件</th><th>参考分布</th><th class="numeric">观看比例 = 1 的同值事件</th></tr></thead><tbody><tr v-for="bin in study.calibration.fitted_summary.bins" :key="bin.bin"><td>{{bin.bin}}</td><td class="numeric">{{number(bin.support)}}</td><td>{{bin.fallback_to_global?'回退全训练分布':'本桶训练分布'}}</td><td class="numeric">{{number(bin.ratio_one_tie_events)}}</td></tr></tbody></table></div><p>观看比例按 min(watch_time / duration, 1) 计算，上侧经验分位把同值一起保留，因此 0.75 阈值不保证恰好保留 25% 的事件。点赞、评论、转发、关注、收藏按已知标记用作训练正例代理，不证明行为动机。完整分桶、支持量、正例数量与验证选择保存在复现包中；校准不能解释为已经消除因果时长偏差。</p></details>
          <div class="study-conclusion"><Info :size="17"/><div><h3>当前研究结论</h3><p>{{study.conclusion||'请结合分种子成绩、配对区间与来源限制解读，不按单次最高分宣布改进。'}}</p><ul v-if="study.limitations?.length"><li v-for="limitation in study.limitations" :key="limitation">{{limitation}}</li></ul></div></div>
        </template>
      </template>
    </template>
  </section>
</template>

<style scoped>
.ablation-study{margin-bottom:22px;min-width:0}.study-heading h2{display:flex;align-items:center;gap:8px}.study-controls{display:flex;align-items:end;justify-content:space-between;gap:16px;padding:20px 24px}.study-controls .field-label{min-width:0;max-width:75%}.study-controls select{max-width:100%}.study-empty{text-align:center;padding:34px 24px;color:var(--muted)}.study-empty h3{color:var(--text);font-size:15px;margin:12px 0 8px}.study-empty p{line-height:1.7}.study-provenance{display:flex;gap:10px;align-items:center;flex-wrap:wrap;padding:0 24px;color:var(--muted);font-size:12px;overflow-wrap:anywhere}.study-identities{padding:8px 24px;margin:12px 0 0;display:grid;grid-template-columns:1fr 1fr;gap:20px}.study-identities dt{font-size:12px;color:var(--muted);display:flex;align-items:center;gap:6px;margin-bottom:7px}.study-identities dd{margin:0;font-family:monospace;font-size:12px;line-height:1.7;overflow-wrap:anywhere}.study-fixed-target{padding:0 24px;color:var(--muted);font-size:12px;line-height:1.9}.study-fixed-target strong{display:block;color:var(--text);font-weight:600}.study-metric-control{margin:20px 24px 16px;display:flex;gap:20px;align-items:center}.study-metric-control .field-label{min-width:155px}.study-metric-control p{color:var(--muted);font-size:12px;line-height:1.8;margin:0}.factor-matrix{display:grid;grid-template-columns:118px minmax(0,1fr) minmax(0,1fr);gap:1px;margin:0 24px 24px;background:var(--border,var(--border));border:1px solid var(--border,var(--border));border-radius:10px;overflow:hidden}.factor-axis,.factor-row-label{padding:16px;background:var(--subtle,var(--subtle));font-size:12px;font-weight:600;display:flex;align-items:center}.factor-cell{background:var(--surface,var(--surface));padding:20px;min-width:0}.factor-cell h3{font-size:14px;margin:6px 0}.factor-cell p{font-size:12px;color:var(--muted);margin:0 0 16px;line-height:1.7}.factor-cell>strong{font-size:17px;line-height:1.6;display:block;letter-spacing:-.3px;overflow-wrap:anywhere}.factor-cell>small{font-size:12px;color:var(--muted);display:block;margin-top:6px}.factor-baseline{background:var(--subtle,var(--subtle))}.study-detail{border-top:1px solid var(--border,var(--border));padding:17px 24px}.study-detail summary{cursor:pointer;font-size:13px;font-weight:600}.study-detail p{line-height:1.9;font-size:12px;color:var(--muted);max-width:78ch}.study-detail table{margin-top:14px;min-width:720px}.study-detail td{font-size:12px}.study-detail .text-btn{font-size:12px}.study-rules{display:grid;grid-template-columns:1fr 1fr;gap:16px}.study-rules dt{font-size:12px;color:var(--muted);margin-bottom:5px}.study-rules dd{font-size:12px;margin:0;line-height:1.8;overflow-wrap:anywhere}.study-conclusion{display:flex;gap:12px;background:var(--subtle,var(--subtle));margin:0 24px 24px;padding:16px 18px;border-radius:9px}.study-conclusion>svg{flex-shrink:0;color:var(--purple,var(--purple));margin-top:3px}.study-conclusion h3{font-size:13px;margin:0 0 7px}.study-conclusion p,.study-conclusion li{font-size:12px;color:var(--muted);line-height:1.9;margin:0}.study-conclusion ul{padding-left:18px;margin-bottom:0}.study-issues{margin:18px 24px;padding:13px 30px;background:color-mix(in srgb,var(--amber) 12%,var(--surface));border:1px solid color-mix(in srgb,var(--amber) 35%,var(--border));color:var(--text);font-size:12px;line-height:1.9;border-radius:9px}
@media(max-width:760px){.study-heading,.study-controls,.study-metric-control{align-items:stretch;flex-direction:column}.study-heading{gap:12px}.study-controls,.study-detail{padding:17px}.study-provenance{padding:0 17px}.study-identities{padding:6px 17px;grid-template-columns:1fr;gap:12px}.study-fixed-target{padding:0 17px}.study-controls .field-label{max-width:100%}.study-controls select,.study-metric-control select{min-width:0;width:100%}.study-metric-control{margin:16px 17px}.factor-matrix{grid-template-columns:75px minmax(0,1fr) minmax(0,1fr);margin:0 17px 20px}.factor-axis,.factor-row-label{padding:10px 8px;font-size:12px;line-height:1.7}.factor-cell{padding:12px 9px}.factor-cell h3{font-size:12px;line-height:1.7}.factor-cell p{font-size:12px;line-height:1.8;margin-bottom:10px}.factor-cell>strong{font-size:13px;line-height:1.8;letter-spacing:0}.factor-cell>small{font-size:12px;line-height:1.7}.factor-cell .pill{font-size:12px}.study-rules{grid-template-columns:1fr}.study-conclusion{margin:0 17px 20px;padding:14px}.study-issues{margin:16px 17px}.study-controls .btn{align-self:flex-start}}
</style>
