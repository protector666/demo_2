<script setup>
import { computed,onBeforeUnmount,ref,watch } from 'vue'
import { GitBranch,RefreshCw,Download,Info,Fingerprint } from 'lucide-vue-next'
import { state,selectedDataset } from '../store'
import { request,queryString,shortDate,number } from '../api'
import DataState from './DataState.vue'
import StudyRunner from './StudyRunner.vue'
import Chart from './Chart.vue'
import { diversityMetrics,diversityStudyIssues,meanDifference,selectedValidation,validationDomains,validationPoints } from '../diversity-studies'
import { seedSummary,intervalMeaning } from '../studies'
import { rankingPercent,percentagePoints } from '../experiments'

const summaries=ref([]),study=ref(null),selectedId=ref(''),loading=ref(false),error=ref('')
const exporting=ref(false),exportError=ref(''),seed=ref(42),exampleIndex=ref(0)
const issues=computed(()=>diversityStudyIssues(study.value))
const activeRun=computed(()=>study.value?.runs?.find(run=>run.seed===Number(seed.value))||null)
const activeExample=computed(()=>activeRun.value?.examples?.[exampleIndex.value]||null)
const current=computed(()=>study.value?.dataset_id===state.dataset&&study.value?.dataset_version===selectedDataset.value?.version)
const savedSummary=computed(()=>summaries.value.find(row=>row.id===study.value?.id))
let sequence=0
async function detail(id,token){if(!id){study.value=null;return}const value=await request(`/diversity-studies/${encodeURIComponent(id)}`);if(token===sequence){study.value=value;seed.value=value.seeds?.[0]??42}}
async function refresh(preferredId){
  const token=++sequence,dataset=state.dataset
  loading.value=true;error.value='';study.value=null;exportError.value=''
  try{
    const values=await request(`/diversity-studies?${queryString({dataset_id:dataset})}`)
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
    const response=await fetch(`/api/diversity-studies/${encodeURIComponent(id)}/bundle`)
    if(!response.ok){const body=await response.json().catch(()=>({}));throw new Error(typeof body.detail==='string'?body.detail:'重排研究复现包导出失败')}
    const url=URL.createObjectURL(await response.blob()),link=document.createElement('a')
    link.href=url;link.download=`PulseLens_diversity_${id}.zip`;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000)
  }catch(e){exportError.value=e.message}
  finally{exporting.value=false}
}
watch(()=>JSON.stringify([state.dataset,state.revision]),()=>{selectedId.value='';refresh()},{immediate:true})
watch(seed,()=>{exampleIndex.value=0})
onBeforeUnmount(()=>{sequence+=1})

const validationOption=computed(()=>{
  const points=validationPoints(activeRun.value),dark=state.dark
  const labelColor=dark?'#b5c1d8':'#6e7b91'
  const data=points.map(point=>({value:[point.objective*100,point.ndcg*100],lambda:point.lambda,
    itemStyle:{color:point.selected?'#21a995':point.feasible?'#6860ef':'#aab4c6'},symbolSize:point.selected?13:9,
    label:point.selected?{position:'top',distance:8,fontWeight:600}:undefined}))
  const floor=activeRun.value?.selection?.minimum_ndcg
  const domains=validationDomains(activeRun.value)
  return {tooltip:{trigger:'item',renderMode:'richText',formatter:params=>params.data?.lambda==null?'':`λ=${params.data.lambda}\n验证多样性目标 ${Number(params.data.value[0]).toFixed(2)}%\n验证 NDCG@10 ${Number(params.data.value[1]).toFixed(3)}%`},
    grid:{left:59,right:30,top:22,bottom:66},
    xAxis:{type:'value',name:'验证多样性目标（%）',nameLocation:'middle',nameGap:38,min:domains.x[0],max:domains.x[1],axisLine:{show:false},axisTick:{show:false},axisLabel:{color:labelColor,formatter:value=>Number(value).toFixed(1)},splitLine:{lineStyle:{color:dark?'#29334c':'#edf0f6',type:'dashed'}}},
    yAxis:{type:'value',name:'验证 NDCG@10（%）',nameTextStyle:{color:labelColor},min:domains.y[0],max:domains.y[1],axisLine:{show:false},axisTick:{show:false},axisLabel:{color:labelColor,formatter:value=>Number(value).toFixed(3)},splitLine:{lineStyle:{color:dark?'#29334c':'#edf0f6',type:'dashed'}}},
    series:[{name:'验证段权衡',type:'line',data,symbol:'circle',lineStyle:{color:'#9c98df',width:1.5},
      label:{show:true,position:'top',color:labelColor,fontSize:10,formatter:params=>`λ=${params.data.lambda}`},labelLayout:{hideOverlap:true},
      markLine:typeof floor==='number'?{silent:true,symbol:'none',lineStyle:{color:'#d29a45',type:'dashed'},label:{position:'insideStartTop',offset:[4,-3],color:labelColor,formatter:'验证 NDCG 95% 下限'},data:[{yAxis:floor*100}]}:undefined}]}
})
function knownRatio(value){return typeof value==='number'&&Number.isFinite(value)?rankingPercent(value):'未定义'}
function rawNumber(value){return typeof value==='number'&&Number.isFinite(value)?value.toFixed(3):'未定义'}
</script>

<template>
  <section class="panel diversity-study" aria-label="类别与作者多样性重排研究">
    <div class="panel-heading diversity-heading"><div><h2><GitBranch :size="19" class="purple-text"/>给推荐列表留出更多不同的内容</h2><p>保留原排序模型，在准确性约束下观察类别与作者多样性的变化。</p></div><button class="btn" :disabled="loading" @click="refresh()"><RefreshCw :size="14"/>读取重排研究</button></div>
    <StudyRunner endpoint="/diversity-study-jobs" storage-key="pulselens-active-diversity-study-job" title="建立多样性重排对照" description="复用同一快照下的已完成 BPR 模型；重排强度只在验证段选择，最终仅评价选定方案。" button-label="运行多样性重排研究" completion-message="重排研究已完成，验证曲线与固定测试结果已保存" footnote="后台核验并读取已保存模型，不重新训练。切换页面不会停止任务，当前标签页刷新后可继续读取状态；日期、分类和完播阈值不改变研究目标。取消后未完成的研究不会发布为完整结果。" @completed="finished"/>
    <DataState v-if="loading||error" :loading="loading" :error="error" @retry="refresh()"/>
    <div v-else-if="!summaries.length" class="diversity-empty"><GitBranch :size="27"/><h3>此数据源尚无已保存的重排研究</h3><p>先完成相同协议的三种子 BPR 模型，再比较固定候选池中的列表权衡。</p></div>
    <template v-else>
      <div class="diversity-controls"><label class="field-label">已保存重排研究<select v-model="selectedId" @change="choose"><option v-for="summary in summaries" :key="summary.id" :value="summary.id">{{shortDate(summary.created_at)}} · {{summary.dataset_version}} · #{{summary.id.slice(0,8)}}</option></select></label><button class="btn" :disabled="!study||exporting||issues.length>0" @click="exportStudy"><Download :size="14"/>{{exporting?'正在打包…':'完整重排研究 ZIP'}}</button></div>
      <p v-if="exportError" class="error-message diversity-error" role="alert">{{exportError}}</p>
      <template v-if="study">
        <div class="diversity-provenance"><span :class="['pill',current?'purple':'quiet']">{{current?'当前数据版本的研究':'历史数据版本的研究'}}</span><span>{{study.dataset_version}}</span><span>种子 {{study.seeds?.join(' / ')}}</span></div>
        <ul v-if="issues.length" class="diversity-issues" role="alert"><li v-for="issue in issues" :key="issue">{{issue}}</li></ul>
        <template v-else>
          <p class="diversity-scope"><strong>{{number(study.counts?.test_users)}} 位测试用户 · {{number(study.counts?.target_events)}} 个用户—目标对。</strong>先由原模型从完整训练目录取每位用户前 {{study.recipe.candidate_pool_size}} 个未看过候选，再重排出前 {{study.top_k}} 个。评价目标与训练已见过滤不变；重排的可选范围仅限这个固定候选池。</p>
          <div class="diversity-workbench">
            <div class="diversity-validation">
              <div class="diversity-chart-heading"><div><h3>先在验证段选择强度</h3><p>全部点都来自验证段，未展示测试参数曲线。</p></div><label class="field-label">查看模型种子<select v-model.number="seed"><option v-for="item in study.seeds" :key="item" :value="item">{{item}}</option></select></label></div>
              <Chart :option="validationOption" :height="305" label="验证段不同重排强度的多样性目标与NDCG权衡，绿色点为验证选择"/>
              <div class="diversity-chart-legend"><span><i class="point selected"/>验证选中</span><span><i class="point"/>满足验证下限</span><span><i class="point rejected"/>低于验证下限</span></div>
              <p class="diversity-selection" v-if="activeRun"><strong>λ={{activeRun.selected_lambda}}</strong><span>在验证 NDCG 不低于原排序的 95% 的方案中，选择多样性目标最高的强度；相同目标取较小强度。</span></p>
              <p class="diversity-formula">多样性目标 = ½ 类别分散度 + ½ 不同已知作者占比。未知信息不贡献目标；绿色点代表验证选择，不保证测试准确性保持 95%。</p>
            </div>
            <div class="diversity-test">
              <h3>再看固定测试结果</h3><p>三个模型种子的均值 ± 样本标准差。每个种子仅评价验证选中的重排方案。</p>
              <table class="diversity-summary-table"><thead><tr><th>测试指标</th><th class="numeric">原排序</th><th class="numeric">选定重排</th></tr></thead><tbody><tr v-for="metric in diversityMetrics" :key="metric.key"><th>{{metric.label}}</th><td class="numeric">{{seedSummary(study.aggregate.baseline[metric.key])}}</td><td class="numeric">{{seedSummary(study.aggregate.reranked[metric.key])}}<small>{{percentagePoints(meanDifference(study,metric.key))}}</small></td></tr></tbody></table>
              <p class="diversity-unit">差值为“重排 − 原排序”，单位为百分点；标准差描述种子波动，不能当作置信区间。</p>
            </div>
          </div>
          <details class="diversity-detail"><summary>查看验证选择的全部候选方案</summary><p>种子 {{seed}}；以下结果只用验证用户。λ=0 与原排序相同，提供可回退的零重排方案。</p><div class="table-scroll"><table><thead><tr><th>重排强度 λ</th><th class="numeric">验证 NDCG@10</th><th class="numeric">验证 Recall@10</th><th class="numeric">多样性目标</th><th>验证约束</th><th>选择</th></tr></thead><tbody><tr v-for="point in activeRun?.validation_curve||[]" :key="point.lambda"><td>{{point.lambda}}</td><td class="numeric">{{rankingPercent(point.metrics.ndcg)}}</td><td class="numeric">{{rankingPercent(point.metrics.recall)}}</td><td class="numeric">{{rankingPercent(point.diversity.objective)}}</td><td>{{point.feasible?'满足 95% 下限':'低于下限'}}</td><td><span v-if="point.selected" class="pill teal">验证选中</span></td></tr></tbody></table></div></details>
          <details class="diversity-detail"><summary>查看逐种子测试指标与配对区间</summary><p>相同测试用户的 95% bootstrap 差值区间；区间不覆盖全部模型随机性，单次区间不代表三种子总体结论。</p><div class="table-scroll"><table><thead><tr><th>模型种子 / 强度</th><th>指标</th><th class="numeric">原排序</th><th class="numeric">选定重排</th><th class="numeric">差值</th><th class="numeric">95% 用户差值区间</th><th>该次运行</th></tr></thead><tbody><template v-for="run in study.runs" :key="run.seed"><tr v-for="[key,label] in [['recall','Recall@10'],['ndcg','NDCG@10']]" :key="key"><td>{{run.seed}} / λ={{run.selected_lambda}}<small>bootstrap {{run.paired.bootstrap_seed}}</small></td><td>{{label}}</td><td class="numeric">{{rankingPercent(run.baseline_test.metrics[key])}}</td><td class="numeric">{{rankingPercent(run.reranked_test.metrics[key])}}</td><td class="numeric">{{percentagePoints(run.paired.metrics[key].difference)}}</td><td class="numeric">{{percentagePoints(run.paired.metrics[key].ci_lower)}} 至 {{percentagePoints(run.paired.metrics[key].ci_upper)}}</td><td>{{intervalMeaning(run.paired.metrics[key])}}</td></tr></template></tbody></table></div></details>
          <details class="diversity-detail"><summary>查看类别与作者缺失情况、指标分母</summary><p>类别来自训练事件中的根类目集合；作者只在训练中唯一且已知时使用。缺失或冲突不会被合并为一个“未知作者”。以下覆盖率与条件指标说明列表分散度可以解释的范围。</p><div class="diversity-metadata"><span>训练目录 {{number(study.metadata.summary.catalog_items)}} 视频</span><span>已知类目 {{number(study.metadata.summary.known_root_items)}}</span><span>未知类目 {{number(study.metadata.summary.unknown_root_items)}}</span><span>已知作者 {{number(study.metadata.summary.known_author_items)}}</span><span>作者缺失 {{number(study.metadata.summary.missing_author_items)}}</span><span>作者冲突 {{number(study.metadata.summary.conflicting_author_items)}}</span></div><div class="table-scroll"><table><thead><tr><th>种子 {{seed}} 的测试列表</th><th class="numeric">原排序</th><th class="numeric">选定重排</th><th>口径</th></tr></thead><tbody><tr><td>已知类目位置占比</td><td class="numeric">{{knownRatio(activeRun?.baseline_test.diversity.category_known_slot_ratio)}}</td><td class="numeric">{{knownRatio(activeRun?.reranked_test.diversity.category_known_slot_ratio)}}</td><td>有已知类目的视频位置 / 全部列表位置</td></tr><tr><td>类目配对覆盖</td><td class="numeric">{{knownRatio(activeRun?.baseline_test.diversity.category_pair_coverage)}}</td><td class="numeric">{{knownRatio(activeRun?.reranked_test.diversity.category_pair_coverage)}}</td><td>双方类目已知的视频对 / 全部列表视频对</td></tr><tr><td>已知类目条件分散度</td><td class="numeric">{{knownRatio(activeRun?.baseline_test.diversity.category_ild_known)}}</td><td class="numeric">{{knownRatio(activeRun?.reranked_test.diversity.category_ild_known)}}</td><td>仅对双方类目已知的视频对求平均</td></tr><tr><td>已知类目熵</td><td class="numeric">{{number(activeRun?.baseline_test.diversity.category_entropy_known)}}</td><td class="numeric">{{number(activeRun?.reranked_test.diversity.category_entropy_known)}}</td><td>多标签按视频等权分配，自然对数；未定义时显示 —</td></tr><tr><td>已知作者位置占比</td><td class="numeric">{{knownRatio(activeRun?.baseline_test.diversity.author_known_slot_ratio)}}</td><td class="numeric">{{knownRatio(activeRun?.reranked_test.diversity.author_known_slot_ratio)}}</td><td>作者唯一已知的位置 / 全部列表位置</td></tr><tr><td>已知作者集中度 HHI</td><td class="numeric">{{rawNumber(activeRun?.baseline_test.diversity.author_hhi_known)}}</td><td class="numeric">{{rawNumber(activeRun?.reranked_test.diversity.author_hhi_known)}}</td><td>已知作者份额的平方和，越低越分散</td></tr></tbody></table></div><p>主表的类别分散度以全部列表视频对为分母，只有双方类别已知的对才贡献距离；不同作者占比以全部列表位置为分母。未知信息不被计为“更多样”。指标先按用户计算，再对固定评价用户求均值。</p></details>
          <details class="diversity-detail"><summary>查看固定用户的推荐列表变化</summary><p>每个种子展示按用户ID排序的前三位测试用户，未按效果挑选。标记“测试相关目标”只表示属于固定日志评价目标，不证明用户的真实兴趣。</p><label class="field-label diversity-example-select">查看固定用户<select v-model.number="exampleIndex"><option v-for="(example,index) in activeRun?.examples||[]" :key="example.user_id" :value="index">{{example.user_id}}</option></select></label><div v-if="activeExample" class="diversity-example-lists"><section v-for="[key,label] in [['baseline','原排序'],['reranked','选定重排']]" :key="key"><h4>{{label}}<span>种子 {{seed}} · {{key==='reranked'?`λ=${activeRun.selected_lambda}`:'BPR 原模型'}}</span></h4><ol><li v-for="item in activeExample[key]" :key="item.video_id"><div><strong>{{item.video_id}}</strong><span v-if="item.relevant" class="diversity-target">测试相关目标</span></div><small>根类目 {{item.root_ids.length?item.root_ids.join(' / '):'未知'}} · 作者 {{item.author_status==='known'?item.author_id:item.author_status==='conflicting'?'冲突，未使用':'未知'}}</small></li></ol></section></div></details>
          <details class="diversity-detail"><summary>查看原模型与重排配方凭证</summary><dl class="diversity-identities"><div><dt><Fingerprint :size="13"/>共同评价协议</dt><dd>{{study.protocol_fingerprint}}</dd></div><div><dt>固定输入快照</dt><dd>{{study.snapshot_sha256}}</dd></div><div><dt>训练元数据 SHA256</dt><dd>{{study.metadata.summary.metadata_sha256}}</dd></div><div><dt>重排配方指纹</dt><dd>{{study.recipe_fingerprint}}</dd></div><div v-if="savedSummary?.manifest_sha256"><dt>完整研究清单 SHA256</dt><dd>{{savedSummary.manifest_sha256}}</dd></div></dl><div class="table-scroll"><table><thead><tr><th>种子</th><th>原 BPR 模型凭证</th><th>验证选中 λ</th><th>所选验证 NDCG@10</th></tr></thead><tbody><tr v-for="run in study.runs" :key="run.seed"><td>{{run.seed}}</td><td><a class="text-btn" :href="`/api/experiments/${encodeURIComponent(run.base_experiment_id)}/artifact`">#{{run.base_experiment_id.slice(0,8)}} JSON</a></td><td>{{run.selected_lambda}}</td><td>{{rankingPercent(selectedValidation(run)?.metrics.ndcg)}}</td></tr></tbody></table></div><p>完整ZIP保存原模型引用、训练元数据、逐用户固定候选池、验证曲线、所选测试列表与源码指纹，用于独立复核。</p></details>
          <div class="diversity-conclusion"><Info :size="17"/><div><h3>把结果看作一次权衡</h3><p>重排改变固定候选池内的列表选择。验证准确性约束不保证测试准确性，也不能据此证明线上留存或因果收益。当前来源仍待上游核验。</p><ul v-if="study.limitations?.length"><li v-for="limit in study.limitations" :key="limit">{{limit}}</li></ul></div></div>
        </template>
      </template>
    </template>
  </section>
</template>

<style scoped>
.diversity-heading{align-items:center}.diversity-heading h2{display:flex;align-items:center}.diversity-controls{display:flex;align-items:flex-end;justify-content:space-between;gap:18px;padding:20px 24px}.diversity-controls .field-label{min-width:0;max-width:72%}.diversity-controls select{max-width:100%}.diversity-provenance{display:flex;gap:12px;align-items:center;flex-wrap:wrap;padding:0 24px;font-size:12px;color:var(--muted);overflow-wrap:anywhere}.diversity-scope{font-size:12px;color:var(--muted);line-height:1.9;padding:0 24px;max-width:100ch}.diversity-scope strong{color:var(--text)}.diversity-workbench{display:grid;grid-template-columns:minmax(0,1fr) minmax(330px,.9fr);margin:23px 24px 24px;border-top:1px solid var(--border);border-bottom:1px solid var(--border)}.diversity-validation{min-width:0;padding:21px 24px 22px 0;border-right:1px solid var(--border)}.diversity-chart-heading{display:flex;align-items:center;justify-content:space-between;gap:15px}.diversity-chart-heading h3,.diversity-test h3{font-size:14px;margin:0 0 7px}.diversity-chart-heading p,.diversity-test>p{font-size:12px;line-height:1.8;color:var(--muted);margin:0}.diversity-chart-heading .field-label{flex-shrink:0;font-size:12px}.diversity-chart-heading select{min-width:75px;width:100%;font-size:12px;padding:8px 10px}.diversity-chart-legend{display:flex;justify-content:center;flex-wrap:wrap;gap:15px;font-size:12px;color:var(--muted);margin-top:-7px}.diversity-chart-legend>span{display:flex;align-items:center;gap:6px}.point{display:inline-block;width:7px;height:7px;border-radius:50%;background:var(--purple,#6860ef)}.point.selected{background:#21a995}.point.rejected{background:#aab4c6}.diversity-selection{display:flex;gap:13px;margin:19px 0 0;padding:12px 14px;background:var(--subtle);border-left:3px solid #21a995}.diversity-selection strong{font-size:16px;white-space:nowrap;color:var(--text)}.diversity-selection span{font-size:12px;line-height:1.8;color:var(--muted)}.diversity-formula{font-size:12px;line-height:1.9;color:var(--muted);margin:12px 0 0}.diversity-test{padding:21px 0 22px 24px;min-width:0}.diversity-summary-table{margin-top:18px;min-width:0;width:100%;table-layout:fixed}.diversity-summary-table th{font-size:12px;font-weight:500;padding:11px 8px;line-height:1.8}.diversity-summary-table td{font-size:12px;padding:11px 8px;line-height:1.8;white-space:normal;overflow-wrap:anywhere}.diversity-summary-table td small{display:block;color:var(--muted);font-size:12px;margin-top:5px}.diversity-summary-table th:first-child{width:27%;color:var(--text)}.diversity-summary-table th:not(:first-child){width:36.5%}.diversity-test>.diversity-unit{margin-top:15px;font-size:12px}.diversity-detail{border-top:1px solid var(--border);padding:17px 24px}.diversity-detail summary{cursor:pointer;font-size:13px;font-weight:600}.diversity-detail>p{font-size:12px;color:var(--muted);line-height:1.9;max-width:90ch}.diversity-detail table{min-width:740px;margin-top:15px}.diversity-detail td{font-size:12px}.diversity-detail td small{display:block;color:var(--muted);font-size:12px;margin-top:5px}.diversity-detail .text-btn{font-size:12px}.diversity-metadata{display:flex;flex-wrap:wrap;gap:10px 20px;margin:16px 0;font-size:12px;color:var(--muted)}.diversity-example-select{max-width:360px;margin:18px 0}.diversity-example-select select{max-width:100%;width:100%}.diversity-example-lists{display:grid;grid-template-columns:1fr 1fr;gap:20px;margin:16px 0}.diversity-example-lists>section{border:1px solid var(--border);border-radius:9px;overflow:hidden;min-width:0}.diversity-example-lists h4{margin:0;padding:14px 16px;font-size:13px;background:var(--subtle);display:flex;justify-content:space-between;gap:12px}.diversity-example-lists h4 span{font-size:12px;font-weight:400;color:var(--muted)}.diversity-example-lists ol{padding:0 16px 0 42px;margin:0}.diversity-example-lists li{padding:12px 0 12px 4px;color:var(--muted);font-size:12px;border-bottom:1px solid var(--border)}.diversity-example-lists li:last-child{border-bottom:0}.diversity-example-lists li>div{display:flex;align-items:center;gap:7px;flex-wrap:wrap}.diversity-example-lists strong{font-size:12px;font-weight:500;color:var(--text);overflow-wrap:anywhere}.diversity-example-lists small{display:block;margin-top:7px;font-size:12px;line-height:1.8;overflow-wrap:anywhere}.diversity-target{color:var(--teal,#21a995);background:var(--subtle);font-size:12px;padding:3px 6px;border-radius:4px}.diversity-identities{display:grid;grid-template-columns:1fr 1fr;gap:18px}.diversity-identities dt{font-size:12px;color:var(--muted);margin-bottom:6px;display:flex;gap:6px;align-items:center}.diversity-identities dd{margin:0;font-size:12px;line-height:1.8;overflow-wrap:anywhere}.diversity-conclusion{display:flex;gap:12px;margin:0 24px 24px;padding:16px 18px;background:var(--subtle);border-radius:9px}.diversity-conclusion>svg{flex-shrink:0;color:var(--purple);margin-top:2px}.diversity-conclusion h3{font-size:13px;margin:0 0 6px}.diversity-conclusion p,.diversity-conclusion li{color:var(--muted);font-size:12px;line-height:1.9;margin:0}.diversity-conclusion ul{padding-left:18px;margin-bottom:0}.diversity-issues{margin:18px 24px;padding:13px 30px;line-height:1.9;font-size:12px;border:1px solid var(--border);border-radius:9px;color:var(--text);background:color-mix(in srgb,var(--amber) 12%,var(--surface))}.diversity-empty{text-align:center;padding:30px 24px;color:var(--muted)}.diversity-empty h3{font-size:14px;color:var(--text)}.diversity-empty p{font-size:12px;line-height:1.8}.diversity-error{margin:0 24px 15px}
@media(max-width:1100px){.diversity-workbench{grid-template-columns:1fr}.diversity-validation{padding-right:0;border-right:0}.diversity-test{padding-left:0;border-top:1px solid var(--border)}.diversity-summary-table th,.diversity-summary-table td{font-size:12px}.diversity-summary-table td small{font-size:12px}.diversity-summary-table th:first-child{width:24%}.diversity-summary-table th:not(:first-child){width:38%}}
@media(max-width:760px){.diversity-heading,.diversity-controls{align-items:stretch;flex-direction:column;gap:13px}.diversity-controls{padding:17px}.diversity-controls .field-label{max-width:100%}.diversity-controls select{width:100%;min-width:0}.diversity-controls>.btn{align-self:flex-start}.diversity-provenance,.diversity-scope{padding:0 17px;gap:9px}.diversity-workbench{margin:20px 17px}.diversity-chart-heading{align-items:flex-start;gap:10px}.diversity-chart-heading .field-label{max-width:90px}.diversity-chart-legend{gap:11px}.diversity-selection{gap:10px;padding:11px}.diversity-selection strong{font-size:14px}.diversity-detail{padding:17px}.diversity-summary-table th,.diversity-summary-table td{font-size:12px;padding:11px 5px}.diversity-summary-table td small{font-size:12px}.diversity-example-lists,.diversity-identities{grid-template-columns:1fr}.diversity-example-lists h4{font-size:12px}.diversity-conclusion{margin:0 17px 20px;padding:14px}.diversity-issues{margin:17px}.diversity-error{margin-left:17px;margin-right:17px}}
</style>
