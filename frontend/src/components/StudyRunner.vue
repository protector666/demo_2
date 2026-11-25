<script setup>
import { computed,onBeforeUnmount,onMounted,ref } from 'vue'
import { Play,LoaderCircle,Square } from 'lucide-vue-next'
import { state,selectedDataset,notify } from '../store'
import { request,shortDate,number } from '../api'
import { vkBenchmarkAvailability } from '../quality'

const props=defineProps({
  endpoint:{type:String,default:'/study-jobs'},storageKey:{type:String,default:'pulselens-active-study-job'},
  title:{type:String,default:'建立一组受控研究'},
  description:{type:String,default:'同一快照、Top-10、固定种子 42 / 7 / 2026；只改变训练标签中的两个因素。'},
  buttonLabel:{type:String,default:'运行四组消融研究'},
  completionMessage:{type:String,default:'研究已完成，四组结果与复现凭证已保存'},
  footnote:{type:String,default:'后台完成训练、验证选参和固定目标的最终评价。切换页面不会停止任务，当前标签页刷新后可继续读取状态；研究中的评价目标不随本页完播滑块改变。取消后已完成的子实验仍保留，未完成整组研究不会发布为完整结果。'},
  officialWeeks:{type:Boolean,default:false},
})
const emit=defineEmits(['completed'])
const job=ref(null),starting=ref(false),cancelling=ref(false),error=ref(''),pollError=ref('')
const clock=ref(Date.now())
const labels={queued:'研究已排队',running:'研究正在运行',completed:'研究已完成',failed:'研究执行失败',cancelled:'研究已取消',unavailable:'研究任务记录不可用'}
const active=computed(()=>starting.value||['queued','running'].includes(job.value?.status))
const available=computed(()=>props.officialWeeks?vkBenchmarkAvailability(selectedDataset.value):!!selectedDataset.value?.rows&&!!selectedDataset.value?.capabilities?.precise_time)
const elapsed=computed(()=>{
  const from=Date.parse(job.value?.started_at||job.value?.created_at||'')
  const until=job.value?.finished_at?Date.parse(job.value.finished_at):clock.value
  return Number.isFinite(from)&&Number.isFinite(until)?Math.max(0,(until-from)/1000):null
})
let timer,disposed=false,completedId=''
function remember(value){try{if(['queued','running'].includes(value.status))sessionStorage.setItem(props.storageKey,value.id);else sessionStorage.removeItem(props.storageKey)}catch{}}
function schedule(){clearTimeout(timer);if(!disposed&&['queued','running'].includes(job.value?.status))timer=setTimeout(poll,2000)}
function update(value){
  clock.value=Date.now();job.value=value;remember(value)
  if(!['queued','running'].includes(value.status))pollError.value=''
  if(value.status==='completed'&&value.study_id&&completedId!==value.study_id){completedId=value.study_id;emit('completed',value.study_id,value.dataset_id);notify(props.completionMessage)}
  schedule()
}
async function poll(){
  const id=job.value?.id
  if(!id)return
  try{
    const response=await fetch(`/api${props.endpoint}/${encodeURIComponent(id)}`)
    const value=await response.json().catch(()=>({}))
    if(response.status===404){if(!disposed&&job.value?.id===id)update({...job.value,status:'unavailable',error:'任务记录不存在。请检查已有研究结果后再决定是否重跑。'});return}
    if(!response.ok)throw new Error(typeof value.detail==='string'?value.detail:'读取研究任务失败')
    if(!disposed&&job.value?.id===id){pollError.value='';update(value)}
  }catch(e){if(!disposed&&job.value?.id===id){pollError.value=e.message;schedule()}}
}
async function run(){
  if(active.value||!available.value)return
  starting.value=true;error.value='';pollError.value=''
  try{const value=await request(props.endpoint,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({dataset_id:state.dataset,top_k:10})});remember(value);if(!disposed)update(value)}
  catch(e){if(!disposed)error.value=e.message}
  finally{starting.value=false}
}
async function cancel(){
  if(!job.value?.id||cancelling.value)return
  cancelling.value=true;error.value=''
  try{const value=await request(`${props.endpoint}/${encodeURIComponent(job.value.id)}/cancel`,{method:'POST'});if(!disposed)update(value)}
  catch(e){if(!disposed)error.value=e.message}
  finally{cancelling.value=false}
}
onMounted(async()=>{let id;try{id=sessionStorage.getItem(props.storageKey)}catch{}if(id){job.value={id,status:'running'};await poll()}})
onBeforeUnmount(()=>{disposed=true;clearTimeout(timer)})
</script>

<template>
  <div class="study-runner">
    <div class="study-runner-heading"><div><h3>{{title}}</h3><p>{{description}}</p></div><button class="btn primary" :disabled="active||!available" @click="run"><Play :size="15"/>{{starting?'正在提交…':active?'研究任务执行中':buttonLabel}}</button></div>
    <p class="field-help">{{footnote}}</p>
    <p v-if="error" class="error-message" role="alert">{{error}}</p>
    <div v-if="job" class="study-job" :role="active?'status':undefined"><div class="study-job-title"><LoaderCircle v-if="active" :size="16" class="spinning"/><strong>{{labels[job.status]||job.status}}</strong><span v-if="job.dataset_id">{{job.dataset_id}}</span><span v-if="elapsed!=null">{{job.started_at?'运行耗时':'等待时间'}} {{number(elapsed)}} 秒</span><button v-if="active&&!starting" class="text-btn" :disabled="cancelling||job.cancel_requested" @click="cancel"><Square :size="12"/>{{job.cancel_requested?'已请求取消':cancelling?'正在请求…':'取消研究任务'}}</button></div><p v-if="job.dataset_version" class="hash-value">{{job.dataset_version}}<span v-if="job.created_at"> · {{shortDate(job.created_at)}}</span></p><p v-if="job.error" class="error-message" role="alert">{{job.error}}</p><p v-if="pollError" class="error-message" role="alert">研究状态暂未读到：{{pollError}}。正在重试；这不代表研究已失败。</p><details v-if="job.logs?.length"><summary>查看研究任务日志</summary><pre class="code-block">{{job.logs.join('\n')}}</pre></details></div>
  </div>
</template>

<style scoped>
.study-runner{padding:20px 24px;border-bottom:1px solid var(--border,var(--border))}
.study-runner-heading{display:flex;align-items:center;justify-content:space-between;gap:20px}
h3{font-size:14px;margin:0 0 6px}p{line-height:1.7;color:var(--muted);margin:6px 0}
.study-job{margin-top:14px;padding:14px 16px;background:var(--subtle,var(--subtle));border-radius:10px;overflow-wrap:anywhere}
.study-job-title{display:flex;align-items:center;gap:12px;flex-wrap:wrap}.study-job-title span{color:var(--muted);font-size:12px}
.hash-value{overflow-wrap:anywhere}
@media(max-width:760px){.study-runner{padding:17px}.study-runner-heading{align-items:stretch;flex-direction:column}.study-job-title{gap:10px}}
</style>
