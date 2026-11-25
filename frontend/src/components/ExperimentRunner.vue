<script setup>
import { computed,onBeforeUnmount,onMounted,ref } from 'vue'
import { FlaskConical, Play, LoaderCircle, Square } from 'lucide-vue-next'
import { state,notify,selectedDataset } from '../store'
import { request,algorithmLabel,shortDate,number } from '../api'
import { evaluationAvailability } from '../quality'

const emit=defineEmits(['completed'])
const algorithm=ref('popularity'),topK=ref(10),seed=ref(42)
const job=ref(null),starting=ref(false),cancelling=ref(false),error=ref(''),pollError=ref('')
const clockNow=ref(Date.now())
const storageKey='pulselens-active-experiment-job'
const active=computed(()=>starting.value||['queued','running'].includes(job.value?.status))
const evaluation=computed(()=>evaluationAvailability(selectedDataset.value))
const elapsed=computed(()=>{
  const from=Date.parse(job.value?.started_at||job.value?.created_at||'')
  const until=job.value?.finished_at?Date.parse(job.value.finished_at):clockNow.value
  return Number.isFinite(from)&&Number.isFinite(until)?Math.max(0,(until-from)/1000):null
})
const statusLabels={queued:'已排队',running:'正在运行',completed:'已完成',failed:'执行失败',cancelled:'已取消',unavailable:'任务记录不可用'}
let timer,disposed=false,completedId=''
function remember(value){try{if(['queued','running'].includes(value.status))sessionStorage.setItem(storageKey,value.id);else sessionStorage.removeItem(storageKey)}catch{}}
function schedule(){clearTimeout(timer);if(!disposed&&['queued','running'].includes(job.value?.status))timer=setTimeout(poll,2000)}
function update(value){clockNow.value=Date.now();job.value=value;remember(value);if(!['queued','running'].includes(value.status))pollError.value='';if(value.status==='completed'&&value.experiment_id&&completedId!==value.experiment_id){completedId=value.experiment_id;emit('completed',value.experiment_id,value.dataset_id);notify('实验已完成，结果与复现凭证已保存')}schedule()}
async function poll(){
  const id=job.value?.id
  if(!id)return
  try{
    const response=await fetch(`/api/experiment-jobs/${encodeURIComponent(id)}`)
    const value=await response.json().catch(()=>({}))
    if(response.status===404){if(!disposed&&job.value?.id===id)update({...job.value,status:'unavailable',error:'此任务记录已不存在。请检查已保存的实验记录后再决定是否重跑。'});return}
    if(!response.ok)throw new Error(typeof value.detail==='string'?value.detail:'读取任务状态失败')
    if(!disposed&&job.value?.id===id){pollError.value='';update(value)}
  }
  catch(e){if(!disposed&&job.value?.id===id){pollError.value=e.message;schedule()}}
}
async function run(){
  if(active.value||!evaluation.value.supported)return
  starting.value=true;error.value='';pollError.value=''
  try{const value=await request('/experiment-jobs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({dataset_id:state.dataset,algorithm:algorithm.value,top_k:Number(topK.value),seed:Number(seed.value)})});remember(value);if(!disposed)update(value)}
  catch(e){if(!disposed)error.value=e.message}
  finally{starting.value=false}
}
async function cancel(){
  if(!job.value?.id||cancelling.value)return
  cancelling.value=true;error.value=''
  try{const value=await request(`/experiment-jobs/${encodeURIComponent(job.value.id)}/cancel`,{method:'POST'});if(!disposed)update(value)}
  catch(e){if(!disposed)error.value=e.message}
  finally{cancelling.value=false}
}
onMounted(async()=>{
  let id
  try{id=sessionStorage.getItem(storageKey)}catch{}
  if(id){job.value={id,status:'running'};await poll()}
})
onBeforeUnmount(()=>{disposed=true;clearTimeout(timer)})
</script>

<template>
  <section class="panel experiment-builder"><div class="experiment-intro"><span class="metric-icon purple"><FlaskConical :size="24"/></span><h2>创建一次可复现实验</h2><p>冻结训练历史和可见目录，<br>在同一用户队列上比较模型。</p></div><form class="experiment-form" @submit.prevent="run"><label class="field-label">推荐算法<select v-model="algorithm" :disabled="active||!evaluation.supported"><option value="popularity">Popularity · 热门推荐基线</option><option value="itemknn">ItemKNN · 物品协同过滤</option><option value="bpr">BPR-MF · 隐式反馈矩阵分解</option></select></label><label class="field-label small-field">Top-K<select v-model.number="topK" :disabled="active||!evaluation.supported"><option :value="5">5</option><option :value="10">10</option><option :value="20">20</option></select></label><label class="field-label small-field">训练随机种子<input type="number" v-model.number="seed" min="0" max="2147483647" required :disabled="active||!evaluation.supported"/></label><button class="btn primary run-button" :disabled="active||!evaluation.supported"><Play :size="16"/>{{starting?'正在提交…':active?'实验任务执行中':evaluation.supported?'运行实验':'评估协议待接入'}}</button><p v-if="evaluation.supported" class="field-help">约 70 / 15 / 15 严格时间划分 · 训练期候选与已见过滤 · 全部合格用户、多个未见目标。验证集选参数，测试集仅做最终评估；页面日期与分类筛选不适用。</p><p v-else class="field-help">{{evaluation.reason}}</p><p v-if="error" class="error-message" role="alert">{{error}}</p></form>
    <div v-if="job" class="experiment-job" :role="active?'status':undefined"><div class="job-title"><LoaderCircle v-if="active" :size="16" class="spinning"/><strong>{{statusLabels[job.status]||job.status}}</strong><span>{{job.algorithm?algorithmLabel(job.algorithm):'正在恢复任务状态'}} · {{job.dataset_id||'读取中'}}</span><span v-if="elapsed!=null">{{job.started_at?'运行耗时':'等待时间'}} {{number(elapsed)}} 秒</span><button v-if="active&&!starting" class="text-btn" type="button" :disabled="cancelling||job.cancel_requested" @click="cancel"><Square :size="12"/>{{job.cancel_requested?'已请求取消':cancelling?'正在请求…':'取消任务'}}</button></div><p v-if="job.dataset_version" class="job-version">{{job.dataset_version}}<span v-if="job.created_at"> · {{shortDate(job.created_at)}}</span></p><p v-if="active" class="job-help">切换页面不会停止后台任务；当前标签页刷新后会继续读取状态。取消会在安全检查点生效，已保存的历史实验不受影响。</p><p v-if="job.error" class="error-message" role="alert">{{job.error}}</p><p v-if="pollError" class="error-message" role="alert">任务状态暂未读到：{{pollError}}。正在重试；这不代表任务已失败。</p><details v-if="job.logs?.length"><summary>查看任务日志</summary><pre class="code-block">{{job.logs.join('\n')}}</pre></details></div>
  </section>
</template>
