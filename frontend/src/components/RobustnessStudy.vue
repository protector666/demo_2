<script setup>
import { computed,onBeforeUnmount,ref,watch } from 'vue'
import { Download,RefreshCw,ScanLine,Info,Fingerprint,FileText } from 'lucide-vue-next'
import { state,selectedDataset } from '../store'
import { request,queryString,number,shortDate } from '../api'
import { rankingPercent,percentagePoints } from '../experiments'
import { seedSummary } from '../studies'
import { robustnessAxes,robustnessMetrics,robustnessStudyIssues,intervalRows,intervalDomain,intervalPosition,groupSupport } from '../robustness-studies'
import DataState from './DataState.vue'
import StudyRunner from './StudyRunner.vue'

const summaries=ref([]),study=ref(null),selectedId=ref(''),loading=ref(false),error=ref('')
const axis=ref('activity'),metric=ref('recall'),seed=ref(42),exporting=ref(false),exportError=ref('')
const issues=computed(()=>robustnessStudyIssues(study.value))
const dimension=computed(()=>study.value?.dimensions?.find(row=>row.id===axis.value)||null)
const rows=computed(()=>intervalRows(dimension.value,seed.value,metric.value))
const domain=computed(()=>intervalDomain(rows.value))
const metricLabel=computed(()=>robustnessMetrics.find(row=>row.key===metric.value)?.label||'Recall@10')
const current=computed(()=>study.value?.dataset_id===state.dataset&&study.value?.dataset_version===selectedDataset.value?.version)
const savedSummary=computed(()=>summaries.value.find(row=>row.id===study.value?.id))
const scope=computed(()=>axis.value==='duration'?'按目标视频时长拆分相关目标。每组保留拥有该组目标的用户，只以该组目标重算 Recall/NDCG，推荐列表和 Top-10 保持不变。同一用户可以出现在多个时长组，不能相加当作独立用户。':axis.value==='target_count'?'按测试中的相关目标数量查看难度差异。这是结果已知后的诊断分组，不能作为上线前可用特征；各用户只属于一个组，评价使用其全部固定目标。':'分位边界只拟合训练段全部用户的曝光次数，同分用户保留在同一组。固定测试用户按这些边界分组，每位用户仅出现一次；评价使用其全部固定目标。')
let sequence=0
async function detail(id,token){
  if(!id){study.value=null;return}
  const value=await request(`/robustness-studies/${encodeURIComponent(id)}`)
  if(token===sequence){study.value=value;seed.value=value.seeds?.[0]??42;axis.value='activity';metric.value='recall'}
}
async function refresh(preferredId){
  const token=++sequence,dataset=state.dataset
  loading.value=true;error.value='';study.value=null;exportError.value=''
  try{
    const values=await request(`/robustness-studies?${queryString({dataset_id:dataset})}`)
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
    const response=await fetch(`/api/robustness-studies/${encodeURIComponent(id)}/bundle`)
    if(!response.ok){const body=await response.json().catch(()=>({}));throw new Error(typeof body.detail==='string'?body.detail:'论文报告与分析凭证导出失败')}
    const url=URL.createObjectURL(await response.blob()),link=document.createElement('a')
    link.href=url;link.download=`PulseLens_robustness_${id}.zip`;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000)
  }catch(e){if(study.value?.id===id)exportError.value=e.message}
  finally{exporting.value=false}
}
function position(value){return intervalPosition(value,domain.value)}
function spread(value){return typeof value==='number'&&Number.isFinite(value)?`${(value*100).toFixed(3)} 个百分点`:'—'}
function axisTick(value){return `${value>0?'+':''}${(value*100).toFixed(3)}`}
function switchAxis(event,id){
  const index=robustnessAxes.findIndex(item=>item.id===id)
  const next=event.key==='ArrowRight'?(index+1)%robustnessAxes.length:event.key==='ArrowLeft'?(index+robustnessAxes.length-1)%robustnessAxes.length:event.key==='Home'?0:event.key==='End'?robustnessAxes.length-1:null
  if(next===null)return
  event.preventDefault();axis.value=robustnessAxes[next].id
  event.currentTarget.parentElement.querySelector(`#robustness-tab-${axis.value}`)?.focus()
}
function intervalLabel(row){return row.empty?'空组：指标未定义':`${row.label}，${metricLabel.value}重排减原排序${percentagePoints(row.interval?.difference)}，95%用户区间${percentagePoints(row.interval?.ci_lower)}至${percentagePoints(row.interval?.ci_upper)}`}
watch(()=>JSON.stringify([state.dataset,state.revision]),()=>{selectedId.value='';refresh()},{immediate:true})
onBeforeUnmount(()=>{sequence+=1})
</script>

<template>
  <section class="panel robustness-study" aria-label="分组稳健性与论文实验报告">
    <div class="panel-heading robustness-heading"><div><h2><ScanLine :size="19" class="purple-text"/>平均表现之外，哪些用户和目标不同？</h2><p>复用固定模型与排序结果，检查分组差异，整理可复核的论文实验材料。</p></div><button class="btn" :disabled="loading" @click="refresh()"><RefreshCw :size="14"/>读取分组分析</button></div>
    <StudyRunner endpoint="/robustness-study-jobs" storage-key="pulselens-active-robustness-study-job" title="建立分组稳健性分析" description="读取已完成的多样性重排研究；保持原模型、重排强度、推荐列表与测试目标，不重新训练或选参。" button-label="运行分组稳健性分析" completion-message="分组分析与论文报告已保存" footnote="后台从保存的逐用户凭证计算分组统计。日期、分类和完播阈值不改变本分析；切换页面不会停止任务，当前标签页刷新后可继续读取状态。取消后不会发布不完整报告。" @completed="finished"/>
    <DataState v-if="loading||error" :loading="loading" :error="error" @retry="refresh()"/>
    <div v-else-if="!summaries.length" class="robustness-empty"><FileText :size="28"/><h3>此数据源尚无已保存的分组报告</h3><p>先在推荐实验室完成多样性重排研究，再从固定结果建立分组分析。</p></div>
    <template v-else>
      <div class="robustness-controls"><label class="field-label">已保存分组报告<select v-model="selectedId" @change="choose"><option v-for="summary in summaries" :key="summary.id" :value="summary.id">{{shortDate(summary.created_at)}} · {{summary.dataset_version}} · #{{summary.id.slice(0,8)}}</option></select></label><div class="robustness-export"><div class="robustness-export-actions"><a v-if="study&&!issues.length" class="btn" :href="`/api/robustness-studies/${encodeURIComponent(study.id)}/report`" target="_blank" rel="noopener noreferrer"><FileText :size="14"/>阅读论文实验报告</a><button class="btn primary" :disabled="!study||exporting||issues.length>0" @click="exportStudy"><Download :size="14"/>{{exporting?'正在打包…':'论文报告与分析凭证 ZIP'}}</button></div><small>可阅读的报告、Markdown、CSV 表格与来源凭证</small></div></div>
      <p v-if="exportError" class="error-message robustness-error" role="alert">{{exportError}}</p>
      <template v-if="study">
        <div class="robustness-provenance"><span :class="['pill',current?'purple':'quiet']">{{current?'当前数据版本的分析':'历史数据版本的分析'}}</span><span>{{study.dataset_version}}</span><span>{{number(study.counts?.test_users)}} 位固定测试用户 · {{number(study.counts?.target_events)}} 个目标对</span></div>
        <ul v-if="issues.length" class="robustness-issues" role="alert"><li v-for="issue in issues" :key="issue">{{issue}}</li></ul>
        <template v-else>
          <div class="robustness-workbench">
            <div class="robustness-toolbar"><div class="robustness-tabs" role="tablist" aria-label="分组维度"><button v-for="item in robustnessAxes" :id="`robustness-tab-${item.id}`" :key="item.id" role="tab" :aria-selected="axis===item.id" aria-controls="robustness-analysis-pane" :tabindex="axis===item.id?0:-1" :class="{active:axis===item.id}" @click="axis=item.id" @keydown="switchAxis($event,item.id)">{{item.label}}</button></div><div class="robustness-view-options"><label class="field-label">查看指标<select v-model="metric"><option v-for="item in robustnessMetrics" :key="item.key" :value="item.key">{{item.label}}</option></select></label><label class="field-label">模型种子<select v-model.number="seed"><option v-for="item in study.seeds" :key="item" :value="item">{{item}}</option></select></label></div></div>
            <div id="robustness-analysis-pane" role="tabpanel" :aria-labelledby="`robustness-tab-${axis}`">
            <p class="robustness-scope"><Info :size="15"/><span>{{scope}}</span></p>
            <div class="robustness-forest" aria-label="分组配对差值区间">
              <div class="robustness-forest-heading"><div><h3>分组配对差值区间</h3><p>{{metricLabel}} · 模型种子 {{seed}} · 重排减原排序，单位为百分点</p></div><span class="pill quiet">95% 用户 bootstrap</span></div>
              <div class="robustness-axis"><span>分组与样本量</span><div><span>{{axisTick(domain.min)}}</span><span>0</span><span>{{axisTick(domain.max)}}</span></div><span>差值与区间</span></div>
              <div v-for="row in rows" :key="row.id" :class="['robustness-forest-row',{empty:row.empty}]"><div class="robustness-row-label"><strong>{{row.label}}</strong><small>{{number(row.users)}} 位用户 · {{number(row.targets)}} 个目标对</small><span :class="['pill',groupSupport({n_users:row.users},dimension?.unit).tone]">{{groupSupport({n_users:row.users},dimension?.unit).label}}</span><span v-if="row.noHits||row.degenerate" class="pill quiet robustness-degenerate">{{row.noHits?'本次未观察到命中':'差值区间退化'}}</span></div><svg v-if="!row.empty" class="robustness-strip" viewBox="0 0 100 24" role="img" :aria-label="intervalLabel(row)" preserveAspectRatio="none"><line x1="50" y1="0" x2="50" y2="24" class="robustness-zero"/><line :x1="position(row.interval.ci_lower)" y1="12" :x2="position(row.interval.ci_upper)" y2="12" :class="['robustness-ci',{sparse:row.lowSupport}]"/><line :x1="position(row.interval.ci_lower)" y1="8" :x2="position(row.interval.ci_lower)" y2="16" :class="['robustness-ci-cap',{sparse:row.lowSupport}]"/><line :x1="position(row.interval.ci_upper)" y1="8" :x2="position(row.interval.ci_upper)" y2="16" :class="['robustness-ci-cap',{sparse:row.lowSupport}]"/><circle :cx="position(row.interval.difference)" cy="12" r="1.7" :class="['robustness-estimate',{sparse:row.lowSupport}]"/></svg><div v-else class="robustness-no-interval">无支持样本，不绘制差值</div><div class="robustness-row-estimate"><strong>{{row.empty?'—':percentagePoints(row.interval?.difference)}}</strong><small>{{row.empty?'指标未定义':`${percentagePoints(row.interval?.ci_lower)} 至 ${percentagePoints(row.interval?.ci_upper)}`}}</small></div></div>
              <p class="robustness-forest-note">点为该种子的用户平均差值，线段为同一组用户的配对区间。少于 30 位用户标记为“样本较少”；未观察到命中或差值无波动时，区间可能退化，不能解释为总体没有差异。区间未作多重比较校正，不能据单组结果宣布模型胜出。</p>
            </div>
            <div class="table-scroll robustness-group-table"><table><thead><tr><th>分组</th><th class="numeric">用户 / 目标对</th><th class="numeric">原排序 {{metricLabel}}</th><th class="numeric">重排 {{metricLabel}}</th><th class="numeric">差值（百分点）</th></tr></thead><tbody><tr v-for="row in rows" :key="row.id"><td>{{row.label}}<small v-if="row.empty||row.lowSupport||row.noHits||row.degenerate" class="robustness-support-text">{{row.empty?'空组，保持未定义':row.noHits?'本次未观察到命中，不能推断总体无差异':row.degenerate?'差值无波动，不能推断总体无差异':'样本较少，仅作描述性诊断'}}</small></td><td class="numeric">{{number(row.users)}} / {{number(row.targets)}}</td><td class="numeric">{{rankingPercent(row.baseline)}}</td><td class="numeric">{{rankingPercent(row.reranked)}}</td><td class="numeric">{{percentagePoints(row.interval?.difference)}}</td></tr></tbody></table></div>
            </div>
          </div>
          <details class="robustness-detail"><summary>查看三种子的均值与波动</summary><p>每组固定相同用户和目标，分别列出三个模型种子的均值及样本标准差。标准差不等于置信区间；没有把三次模型运行当作三倍独立用户。</p><div class="table-scroll"><table><thead><tr><th>分组</th><th>指标</th><th class="numeric">原排序均值 ± 标准差</th><th class="numeric">重排均值 ± 标准差</th><th class="numeric">平均差值 ± 标准差</th></tr></thead><tbody><template v-for="group in dimension?.groups||[]" :key="group.id"><tr v-for="item in robustnessMetrics" :key="item.key"><td>{{group.label}}</td><td>{{item.label}}</td><td class="numeric">{{group.n_users?seedSummary(group.aggregate?.baseline?.[item.key]):'未定义'}}</td><td class="numeric">{{group.n_users?seedSummary(group.aggregate?.reranked?.[item.key]):'未定义'}}</td><td class="numeric">{{group.n_users?`${percentagePoints(group.aggregate?.difference?.[item.key]?.mean)} ± ${spread(group.aggregate?.difference?.[item.key]?.std)}`:'未定义'}}</td></tr></template></tbody></table></div></details>
          <details class="robustness-detail"><summary>查看分组边界、分母与诊断范围</summary><p>活跃度边界仅用训练用户，时长边界仅用训练目录中的视频时长中位数拟合；边界同值保留在同一组。时长维度按目标子集重新计算准确性，同一用户可能重复出现，目标对仍按组分开计数。目标数量是测试结果已知后的诊断分组，不参与模型或重排强度选择。</p><pre class="code-block">{{JSON.stringify(study.grouping,null,2)}}</pre></details>
          <details class="robustness-detail"><summary>查看报告来源与复现凭证</summary><p>报告绑定已保存的重排研究，不随本页普通报表筛选重新取样。下载包保留报告文字、CSV 数值表格、固定配方和逐用户分析凭证；请在论文引用时保留来源质量、研究范围与不确定性。</p><dl class="robustness-identities"><div><dt>源重排研究</dt><dd>{{study.source_study.id}}</dd></div><div><dt>源研究 SHA256</dt><dd>{{study.source_study.manifest_sha256}}</dd></div><div><dt><Fingerprint :size="13"/>共同评价协议</dt><dd>{{study.protocol_fingerprint}}</dd></div><div><dt>分组配方</dt><dd>{{study.recipe_fingerprint}}</dd></div><div><dt>固定输入快照</dt><dd>{{study.snapshot_sha256}}</dd></div><div><dt>完整清单 SHA256</dt><dd>{{savedSummary?.manifest_sha256||'未保存'}}</dd></div></dl></details>
          <div class="robustness-conclusion"><Info :size="18"/><div><h3>把分组差异留作可检验的问题</h3><p>这是全局结果之后的探索性诊断，不调整原模型或重排强度。样本量、目标难度与分组重叠会影响解读；来源仍待上游核验，离线差异不等于线上体验或因果收益。</p><ul v-if="study.limitations?.length"><li v-for="line in study.limitations" :key="line">{{line}}</li></ul></div></div>
        </template>
      </template>
    </template>
  </section>
</template>

<style scoped>
.robustness-heading h2{display:flex;align-items:center;gap:9px}.robustness-heading p{max-width:70ch}.robustness-study{overflow:hidden}.robustness-controls{padding:20px 24px;display:flex;justify-content:space-between;align-items:center;gap:20px;border-top:1px solid var(--border)}.robustness-controls .field-label{max-width:550px;min-width:0}.robustness-controls select{width:100%;min-width:260px;font-size:12px}.robustness-export{text-align:right;flex-shrink:0}.robustness-export small{display:block;font-size:12px;color:var(--muted);margin-top:8px}.robustness-provenance{display:flex;flex-wrap:wrap;gap:10px 16px;padding:0 24px;margin-bottom:20px;font-size:12px;color:var(--muted);overflow-wrap:anywhere}.robustness-workbench{border-top:1px solid var(--border)}.robustness-toolbar{display:flex;justify-content:space-between;align-items:center;gap:18px;padding:22px 24px 16px}.robustness-tabs{display:flex;flex-wrap:wrap;gap:6px}.robustness-tabs button{border:1px solid transparent;background:transparent;border-radius:6px;padding:10px 13px;font-size:12px;color:var(--muted)}.robustness-tabs button.active{background:var(--subtle);border-color:var(--border);color:var(--purple);font-weight:600}.robustness-view-options{display:flex;gap:13px;flex-shrink:0}.robustness-view-options .field-label{font-size:12px}.robustness-view-options select{font-size:12px;padding:8px 10px;min-width:85px}.robustness-scope{display:flex;align-items:flex-start;gap:10px;padding:13px 16px;margin:0 24px;background:var(--subtle);border-left:3px solid var(--purple);font-size:12px;line-height:1.9;max-width:100ch}.robustness-scope>svg{color:var(--purple);margin-top:3px}.robustness-forest{margin:25px 24px 0}.robustness-forest-heading{display:flex;justify-content:space-between;align-items:center;gap:15px;margin-bottom:22px}.robustness-forest-heading h3{font-size:14px;margin-bottom:6px}.robustness-forest-heading p{font-size:12px;color:var(--muted)}.robustness-axis,.robustness-forest-row{display:grid;grid-template-columns:minmax(120px,.8fr) minmax(160px,1.4fr) minmax(175px,1fr);gap:18px;align-items:center}.robustness-axis{font-size:12px;color:var(--muted);padding-bottom:9px;border-bottom:1px solid var(--border)}.robustness-axis>div{display:flex;justify-content:space-between;padding:0 5%}.robustness-axis>span:last-child{text-align:right}.robustness-forest-row{padding:17px 0;border-bottom:1px solid var(--border);min-height:90px}.robustness-row-label strong{display:block;font-size:12px;font-weight:500;line-height:1.8;overflow-wrap:anywhere}.robustness-row-label small{display:block;font-size:12px;color:var(--muted);line-height:1.9;margin:4px 0}.robustness-row-label .pill{font-size:12px}.robustness-strip{display:block;width:100%;height:40px;overflow:visible}.robustness-zero{stroke:var(--border);stroke-width:.3;stroke-dasharray:1.2 1.2}.robustness-ci{stroke:#6860ef;stroke-width:.65}.robustness-ci-cap{stroke:#6860ef;stroke-width:.4}.robustness-estimate{fill:#6860ef}.robustness-ci.sparse,.robustness-ci-cap.sparse{stroke:#c89539}.robustness-estimate.sparse{fill:#c89539}.robustness-row-estimate{text-align:right}.robustness-row-estimate strong{font-size:12px;font-weight:600}.robustness-row-estimate small{display:block;font-size:12px;color:var(--muted);line-height:1.8;margin-top:7px}.robustness-no-interval{font-size:12px;color:var(--muted);text-align:center}.robustness-forest-row.empty{background:var(--subtle)}.robustness-forest-note{font-size:12px;line-height:1.9;color:var(--muted);margin:15px 0 23px;max-width:95ch}.robustness-group-table{padding:0 24px 25px}.robustness-group-table table{min-width:650px}.robustness-group-table td{font-size:12px}.robustness-support-text{display:block;color:var(--muted);font-size:12px;margin-top:5px}.robustness-detail{padding:18px 24px;border-top:1px solid var(--border)}.robustness-detail summary{cursor:pointer;font-size:13px;font-weight:600}.robustness-detail>p{font-size:12px;line-height:1.9;color:var(--muted);margin-top:12px;max-width:95ch}.robustness-detail table{min-width:760px;margin-top:14px}.robustness-detail td{font-size:12px}.robustness-detail pre{font-size:12px;margin-top:15px;max-height:390px;overflow:auto}.robustness-identities{display:grid;grid-template-columns:1fr 1fr;gap:19px;margin-top:18px}.robustness-identities dt{font-size:12px;color:var(--muted);margin-bottom:6px;display:flex;align-items:center;gap:6px}.robustness-identities dd{font-size:12px;line-height:1.8;margin:0;overflow-wrap:anywhere}.robustness-conclusion{display:flex;gap:12px;margin:0 24px 24px;padding:17px;background:var(--subtle);border-radius:8px}.robustness-conclusion>svg{color:var(--purple);margin-top:2px}.robustness-conclusion h3{font-size:13px;margin-bottom:7px}.robustness-conclusion p,.robustness-conclusion li{font-size:12px;color:var(--muted);line-height:1.9}.robustness-conclusion ul{padding-left:18px;margin-bottom:0}.robustness-empty{text-align:center;padding:30px 24px;color:var(--muted)}.robustness-empty h3{font-size:14px;color:var(--text);margin-top:12px}.robustness-empty p{font-size:12px;line-height:1.8;margin-top:10px}.robustness-issues{font-size:12px;line-height:1.9;padding:13px 30px;margin:18px 24px;border:1px solid var(--border);background:var(--subtle);border-radius:8px}.robustness-error{margin:0 24px 16px}
.robustness-export-actions{display:flex;align-items:center;justify-content:flex-end;gap:8px;flex-wrap:wrap}.robustness-degenerate{margin-left:5px;margin-top:4px;white-space:normal}
@media(max-width:1050px){.robustness-toolbar{align-items:flex-start;flex-direction:column}.robustness-axis,.robustness-forest-row{grid-template-columns:minmax(110px,.8fr) minmax(130px,1fr) minmax(150px,1fr);gap:12px}.robustness-axis{font-size:12px}.robustness-controls{align-items:flex-start;flex-direction:column}.robustness-export{text-align:left}.robustness-export-actions{justify-content:flex-start}}
@media(max-width:760px){.robustness-heading,.robustness-controls{align-items:stretch;flex-direction:column;gap:13px}.robustness-controls,.robustness-toolbar,.robustness-detail{padding:17px}.robustness-controls select{min-width:0;width:100%}.robustness-export{text-align:left}.robustness-export .btn{align-self:flex-start}.robustness-provenance{padding:0 17px;font-size:12px}.robustness-tabs{gap:3px;width:100%}.robustness-tabs button{padding:9px 10px;font-size:12px}.robustness-view-options{width:100%;gap:13px}.robustness-view-options .field-label{flex:1}.robustness-view-options select{width:100%}.robustness-scope{margin:0 17px;padding:12px;font-size:12px}.robustness-forest{margin:22px 17px 0}.robustness-forest-heading{align-items:flex-start;gap:10px}.robustness-forest-heading h3{font-size:13px}.robustness-forest-heading p{font-size:12px}.robustness-forest-heading .pill{font-size:12px;white-space:normal;max-width:90px;text-align:center}.robustness-axis{grid-template-columns:1fr}.robustness-axis>span{display:none}.robustness-axis>div{padding:0 5%}.robustness-forest-row{grid-template-columns:1fr 1fr;gap:9px;padding:16px 0}.robustness-row-label{grid-column:1}.robustness-row-label strong{font-size:12px}.robustness-strip,.robustness-no-interval{grid-column:1/3;grid-row:2;height:36px}.robustness-row-estimate{grid-column:2;grid-row:1;align-self:start;padding-top:3px}.robustness-row-estimate strong{font-size:12px}.robustness-row-estimate small{font-size:12px}.robustness-forest-note{font-size:12px}.robustness-group-table{padding:0 17px 22px}.robustness-identities{grid-template-columns:1fr}.robustness-conclusion{margin:0 17px 20px;padding:14px}.robustness-issues{margin:17px}.robustness-error{margin-left:17px;margin-right:17px}}
</style>
