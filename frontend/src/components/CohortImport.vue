<script setup>
import { computed,ref,watch } from 'vue'
import { UsersRound, Upload, Database, FileUp, CheckCircle2, LoaderCircle, ShieldAlert } from 'lucide-vue-next'
import { state,refreshAll,notify,useQuery } from '../store'
import { request,number } from '../api'
const props=defineProps({refreshKey:{type:Number,default:0}})
const {data:recovery,loading:recoveryLoading,reload:reloadRecovery}=useQuery('/source/recovery',()=>({}),false)
watch(()=>props.refreshKey,reloadRecovery)
const cohortUsers=ref(1000),seed=ref(42),maxEvents=ref(200000),limit=ref(100000)
const busy=ref(false),operation=ref(''),error=ref(''),result=ref(null),file=ref(null),fileInput=ref(null)
const recoveryReady=computed(()=>state.dataset==='shortvideo'&&recovery.value?.available)
watch(()=>state.dataset,()=>{result.value=null;error.value='';file.value=null})
function pickFile(){
  if(busy.value||!fileInput.value)return
  const form=fileInput.value.closest('details')
  form.open=true
  form.scrollIntoView({block:'center'})
  fileInput.value.click()
}
defineExpose({pickFile})
async function run(mode){
  const dataset=state.dataset
  busy.value=true;operation.value=mode;error.value='';result.value=null
  try{
    let path,options
    if(mode==='cohort'){
      path='/import/recovered'
      options={method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({dataset_id:dataset,cohort_users:Number(cohortUsers.value),seed:Number(seed.value),max_events:Number(maxEvents.value),chunk_size:10000})}
    }else if(mode==='upload'){
      if(!file.value)throw new Error('请先选择 CSV 或 Parquet 文件')
      const body=new FormData();body.append('file',file.value);body.append('dataset_id',dataset);body.append('limit',String(limit.value));path='/import/upload';options={method:'POST',body}
    }else{
      path='/import/local';options={method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({dataset_id:dataset,limit:Number(limit.value)})}
    }
    const imported=await request(path,options)
    await refreshAll()
    if(dataset===state.dataset){result.value=imported;state.start='';state.end='';state.category=''}
    notify(`${dataset} 已建立数据版本，原始源文件未覆盖`)
  }catch(e){if(dataset===state.dataset)error.value=e.message;else notify(`${dataset} 导入失败：${e.message}`)}
  finally{busy.value=false;operation.value=''}
}
</script>
<template>
  <section class="panel"><div class="panel-heading"><div><h2><UsersRound :size="18" class="purple-text"/>按用户建立观察样本</h2><p>从重建产物中稳定选择用户，保留这些用户的完整观察窗口。</p></div><span class="pill purple">固定种子</span></div><div class="cohort-body">
    <p v-if="state.dataset!=='shortvideo'" class="cohort-unavailable">当前用户 cohort 导入适用于本地 ShortVideo 重建产物。其他来源可使用下方文件导入，并保留未核验状态。</p>
    <p v-else-if="recoveryLoading" class="cohort-unavailable">正在检查重建产物是否就绪…</p>
    <p v-else-if="!recoveryReady" class="cohort-unavailable"><ShieldAlert :size="16"/>完整重建产物尚未就绪，暂不能建立 cohort。读取到恢复清单后，导入操作才可用。</p>
    <form class="cohort-form" @submit.prevent="run('cohort')"><label class="field-label">选择用户数<input v-model.number="cohortUsers" type="number" min="1" max="10000" required :disabled="busy||!recoveryReady"/></label><label class="field-label">随机种子<input v-model.number="seed" type="number" min="0" max="2147483647" required :disabled="busy||!recoveryReady"/></label><label class="field-label">事件数安全上限<input v-model.number="maxEvents" type="number" min="100" max="200000" step="100" required :disabled="busy||!recoveryReady"/></label><button class="btn primary" :disabled="busy||!recoveryReady"><UsersRound :size="15"/>{{busy&&operation==='cohort'?'正在建立观察样本…':'建立并激活 cohort 版本'}}</button></form>
    <p class="field-help cohort-explanation">用户按 ID 与种子生成的稳定哈希选择，再扫描完整重建观察窗口。超过安全上限时导入会失败，不截断选中用户历史。请减少用户数后重试。隔离记录不会补回，结果不代表平台完整曝光。</p>
    <div v-if="busy" class="real-operation-status" role="status"><LoaderCircle :size="17" class="spinning"/><span>{{operation==='cohort'?'正在扫描重建产物并建立不可变版本':'正在读取、检查并导入文件'}}。完成前保留页面；此处不推算处理进度。</span></div>
    <p v-if="error" class="error-message" role="alert">{{error}}</p>
    <div v-if="result" class="success-box"><CheckCircle2 :size="18"/><div><strong>数据版本已建立</strong><p>{{number(result.clean_rows??result.rows)}} 条事件 · {{result.version}}</p><p v-if="result.sampling">{{result.sampling.selected_users}} 位用户 · {{result.sampling.window_complete?'重建观察窗口保留完整':'请检查观察窗口完整性'}}</p><p>{{result.message}}</p></div></div>
    <details class="compatibility-import"><summary>上传 CSV / Parquet 或导入本地前缀</summary><p class="field-help">前缀样本可能集中于少量用户，不能替代完整观察窗口的 cohort。上传文件默认按来源未核验处理。</p><div class="compatibility-form"><label class="field-label">原始读取行数上限<input v-model.number="limit" type="number" min="100" max="1000000" step="1000" :disabled="busy"/></label><button class="btn" :disabled="busy||state.dataset!=='shortvideo'" @click="run('local')"><Database :size="15"/>导入本地前缀样本</button></div><input ref="fileInput" type="file" accept=".csv,.parquet" class="visually-hidden" aria-label="选择外部行为日志文件" @change="file=$event.target.files?.[0]||null"/><div class="external-import"><button class="btn" :disabled="busy" @click="fileInput.click()"><FileUp :size="15"/>选择 CSV / Parquet</button><span>{{file?.name||'尚未选择文件'}}</span><button v-if="file" class="btn" :disabled="busy" @click="run('upload')"><Upload :size="15"/>上传并建立版本</button></div></details>
  </div></section>
</template>
