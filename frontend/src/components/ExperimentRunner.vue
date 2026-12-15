<script setup>
import { computed,onBeforeUnmount,onMounted,ref } from 'vue'
import { Play,LoaderCircle,Square,Check,TrendingUp,Network,Layers,Combine,Workflow,Shuffle } from 'lucide-vue-next'
import { state,notify,selectedDataset } from '../store'
import { request,algorithmLabel,number,operationId } from '../api'
import { evaluationAvailability } from '../quality'
import { rankingAlgorithms,reusable } from '../experiments'

const emit=defineEmits(['completed'])
const models=ref(['popularity']), topK=ref(10), seed=ref(42), origin=ref('')
const jobs=ref([]), starting=ref(false), error=ref(''), clock=ref(Date.now())
const modelIcons={popularity:TrendingUp,itemknn:Network,bpr:Layers,hybrid:Combine,lightgbm_rank:Workflow,diverse:Shuffle}
const storageKey='pulselens-active-experiment-job'
const status={queued:'排队中',running:'训练中',completed:'已完成',cancelled:'已取消',failed:'失败',missing:'记录已失效'}
const evaluation=computed(()=>evaluationAvailability(selectedDataset.value))
const pending=job=>['queued','running'].includes(job.status)
const active=computed(()=>starting.value||jobs.value.some(pending))
const successes=computed(()=>jobs.value.filter(j=>j.status==='completed'&&j.experiment_id))
let timer,disposed=false,restoring=false

function reuse(row) {
  if(active.value){notify('请等待当前批次结束后再复用参数');return false}
  if(!reusable(row))return false
  models.value=[row.algorithm]
  topK.value=row.config.top_k
  seed.value=row.config.seed
  origin.value='#'+row.id.slice(0,8)+' · '+(row.config.dataset_version||'历史版本')
  return true
}
defineExpose({reuse})
function seconds(job) {
  const start=Date.parse(job.started_at||job.created_at)
  const end=job.finished_at?Date.parse(job.finished_at):clock.value
  return Number.isFinite(start)?Math.max(0,Math.floor((end-start)/1000))+' 秒':''
}
function remember() {
  try {
    const ids=jobs.value.map(j=>j.id).filter(Boolean)
    if(ids.length&&active.value)sessionStorage.setItem(storageKey,JSON.stringify(ids))
    else sessionStorage.removeItem(storageKey)
  }catch{}
}
function view(open=true) {
  if(successes.value.length)emit('completed',successes.value.map(j=>j.experiment_id),successes.value[0].dataset_id,open)
}
async function poll() {
  if(disposed)return
  await Promise.all(jobs.value.filter(pending).map(async job=>{
    try {
      const updated=await request('/experiment-jobs/'+encodeURIComponent(job.id))
      if(!disposed)Object.assign(job,updated,{retry:''})
    }catch(e){
      if(e.status===404){job.status='missing';job.error='任务记录已不存在，请核对已保存的实验。';job.retry=''}
      else job.retry=e.message+' 正在重试…'
    }
  }))
  if(disposed)return
  if(restoring) {
    const restored=jobs.value.filter(j=>j.config)
    if(restored.length){
      models.value=restored.map(j=>j.algorithm)
      topK.value=restored[0].config.top_k
      seed.value=restored[0].config.seed
    }
    restoring=jobs.value.some(j=>pending(j)&&!j.config)
  }
  clock.value=Date.now()
  remember()
  if(active.value){timer=setTimeout(poll,1800);return}
  const complete=successes.value.length===jobs.value.length
  view(complete)
  if(complete)notify('已保存 '+successes.value.length+' 次实验和复现凭证')
}
async function run() {
  if(active.value||!evaluation.value.supported||!models.value.length)return
  const base={dataset_id:state.dataset,top_k:topK.value,seed:seed.value,expected_version:selectedDataset.value.version}
  starting.value=true
  error.value=''
  jobs.value=[]
  for(const algorithm of models.value) {
    if(disposed)break
    const submission_id=operationId()
    try {
      const job=await request('/experiment-jobs',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({...base,algorithm,submission_id})})
      jobs.value.push(job)
      remember()
    }catch(e){
      if(!e.status||e.status>=500){
        jobs.value.push({id:submission_id,algorithm,status:'queued',retry:e.message})
        remember()
      }else jobs.value.push({algorithm,status:'failed',error:e.message})
    }
  }
  starting.value=false
  await poll()
}
async function cancel(job) {
  job.cancelling=true
  try {
    const result=await request('/experiment-jobs/'+encodeURIComponent(job.id)+'/cancel',{method:'POST'})
    if(pending(job))Object.assign(job,result)
  }catch(e){error.value=e.message}
  finally{job.cancelling=false}
}
onMounted(()=>{
  let saved
  try{saved=sessionStorage.getItem(storageKey)}catch{}
  if(!saved)return
  try{
    const ids=saved.startsWith('[')?JSON.parse(saved):[saved]
    jobs.value=ids.slice(0,3).filter(id=>/^[a-f0-9]{32}$/.test(id)).map(id=>({id,status:'queued'}))
    if(jobs.value.length){restoring=true;poll()}
  }catch{error.value='本地任务编号无法恢复，请查看实验记录。'}
})
onBeforeUnmount(()=>{disposed=true;clearTimeout(timer)})
</script>

<template>
  <section class="panel lab-run">
    <div class="run-head">
      <div><h2>配置对照实验</h2><p>{{number(selectedDataset?.rows)}} 条事件 · {{selectedDataset?.version}}</p></div>
      <span class="pill quiet">已选 {{models.length}} / 3</span>
    </div>
    <p v-if="origin" class="note-box">沿用 {{origin}} 的算法、K 和种子。使用当前版本重新训练，其他参数按当前实现设置。</p>
    <form @submit.prevent="run">
      <fieldset :disabled="active || !evaluation.supported">
        <legend>选择算法，第一项作为对照</legend>
        <div class="model-grid">
          <label v-for="[key,name,hint] in rankingAlgorithms" :key="key" :class="{chosen:models.includes(key)}">
            <component :is="modelIcons[key]" :size="18" aria-hidden="true"/>
            <input type="checkbox" v-model="models" :value="key" :aria-label="name" :disabled="models.length>=3&&!models.includes(key)"/>
            <strong>{{name}}</strong><small v-if="models[0]===key">对照</small>
            <p>{{hint}}</p>
          </label>
        </div>
        <div class="lab-inputs">
          <label>榜单长度 K<input v-model.number="topK" type="number" required min="1" max="100"/></label>
          <label>随机种子<input v-model.number="seed" type="number" required min="0" max="2147483647"/></label>
          <button class="btn primary" :disabled="!models.length"><Play :size="15"/>运行实验{{models.length>1?' × '+models.length:''}}</button>
        </div>
      </fieldset>
      <p class="method">{{evaluation.supported?'按时间点切分 70% 训练、15% 验证、15% 测试。仅使用训练目录，排除已曝光视频。页面日期和分类筛选不参与训练。':evaluation.reason}}</p>
    </form>
    <p v-if="error" role="alert" class="error-message">{{error}}</p>
    <div v-if="jobs.length" class="tasks" aria-live="polite">
      <h3>本批进度 · {{jobs.filter(j=>!pending(j)).length}} / {{jobs.length}} 已结束</h3>
      <article v-for="job in jobs" :key="job.id||job.algorithm">
        <div class="run-head">
          <strong><LoaderCircle v-if="pending(job)" :size="15" class="spinning"/><Check v-if="job.status==='completed'" :size="15"/>{{algorithmLabel(job.algorithm)||'恢复任务'}} · {{status[job.status]}}</strong>
          <span>{{seconds(job)}}</span>
          <button v-if="pending(job)" class="text-btn" @click="cancel(job)" :disabled="job.cancelling||job.cancel_requested"><Square :size="12"/>{{job.cancel_requested?'正在取消':'取消任务'}}</button>
        </div>
        <p v-if="job.config">K={{job.config.top_k}} · seed={{job.config.seed}} · {{job.dataset_version}}</p>
        <details v-if="job.logs?.length"><summary>{{job.logs.at(-1)}}</summary><ol><li v-for="(log,index) in job.logs" :key="index">{{log}}</li></ol></details>
        <p v-if="job.error||job.retry" role="alert" class="error-message">{{job.error||job.retry}}</p>
      </article>
      <button v-if="!active&&successes.length" class="btn" @click="view()">查看已完成的 {{successes.length}} 项</button>
    </div>
  </section>
</template>

<style scoped>
.lab-run{padding:clamp(16px,3vw,30px);overflow-wrap:anywhere}
.run-head,.lab-inputs,.run-head strong{display:flex;align-items:center;gap:9px;flex-wrap:wrap}
.run-head{justify-content:space-between}
.run-head span,.lab-run p,.tasks details{font-size:13px;color:var(--muted);line-height:1.7}
.lab-run p{margin:6px 0 0}
fieldset{padding:0;margin:24px 0 12px;border:0;min-width:0}
legend{font-size:13px;margin-bottom:12px}
.model-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
.model-grid label{display:grid;grid-template-columns:auto minmax(0,1fr) auto auto;align-items:center;gap:6px 9px;border-radius:11px;padding:16px;border:1px solid var(--border);cursor:pointer}
.model-grid svg{color:var(--accent)}
.model-grid input{grid-column:4;grid-row:1}
.model-grid strong{grid-column:2;grid-row:1}
.model-grid small{grid-column:3;grid-row:1}
.model-grid p{grid-column:1/-1}
.model-grid label:hover:not(:has(input:disabled)){border-color:var(--accent)}
.model-grid label.chosen{background:var(--accent-soft);border-color:var(--accent)}
.model-grid label:has(input:disabled):not(.chosen){opacity:.78;cursor:default}
.model-grid small{color:var(--accent);margin-left:10px;font-weight:600}
.model-grid input{margin:0;width:16px;height:16px;accent-color:var(--accent)}
.lab-inputs{margin-top:22px;align-items:end;gap:16px}
.lab-inputs label{display:grid;gap:7px;font-size:13px;flex:1 1 120px;max-width:210px}
.lab-inputs input{width:100%;height:38px;background:var(--surface);color:var(--text);border:1px solid var(--border);padding:0 10px;border-radius:7px}
.lab-inputs button{min-height:38px;margin-left:auto}
@media(max-width:1130px){.model-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:660px){.model-grid{grid-template-columns:1fr}.lab-inputs button{width:100%}}
.tasks{display:grid;gap:15px;margin-top:24px}
.tasks article{background:var(--subtle);border-radius:10px;padding:16px}
.tasks summary{cursor:pointer;color:var(--accent);margin-top:6px}
.lab-run .error-message{color:var(--danger,#c44a52)}
</style>
