<script setup>
import { ref, watch } from 'vue'
import { ShieldCheck, LoaderCircle } from 'lucide-vue-next'
import { state, useQuery, refreshAll, notify } from '../store'
import { request, number } from '../api'
const {data:source, loading, error:sourceError, reload} = useQuery('/source/vk',()=>({}),false)
const users=ref(1000), seed=ref(42), busy=ref(false), error=ref(''), result=ref(null)
watch(()=>state.dataset,()=>{result.value=null;error.value=''})
async function run(){
  if(busy.value)return
  busy.value=true;error.value='';result.value=null
  try{
    const imported=await request('/import/vk',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({cohort_users:Number(users.value),seed:Number(seed.value),max_events:200000})})
    await refreshAll();await reload()
    if(state.dataset==='vk_lsvd'){result.value=imported;state.week='';state.category=''}
    notify('VK-LSVD 独立数据版本已激活')
  }catch(e){error.value=e.message}
  finally{busy.value=false}
}
</script>
<template>
  <section class="panel"><div class="panel-heading"><div><h2>VK-LSVD 官方小子集</h2><p>逐文件核对固定官方版本，按训练用户选择独立观察样本。</p></div><ShieldCheck :size="20" class="muted"/></div>
    <div class="cohort-body">
      <p v-if="loading">正在检查本地文件…</p><p v-else-if="sourceError" class="error-message">{{sourceError}}</p>
      <template v-else-if="source"><p><strong>{{source.present_files}} / {{source.expected_files}} 个文件就绪</strong></p><p class="field-help">{{source.root}}</p><p class="note-box">train 的 25 个周分片、validation/week_25、test/week_26，以及两份用户和视频元数据。无需下载 embeddings。官方字节匹配不代表平台曝光完整或观测无偏。</p></template>
      <form class="cohort-form" @submit.prevent="run"><label class="field-label">训练用户数<input v-model.number="users" type="number" min="1" max="10000" required :disabled="busy"/></label><label class="field-label">固定种子<input v-model.number="seed" type="number" min="0" max="2147483647" required :disabled="busy"/></label><button class="btn primary" :disabled="busy||!source?.available">{{busy?'正在核验并建立版本…':'核验并激活 VK 用户样本'}}</button></form>
      <p class="field-help">从训练分片用户按 SHA256(seed:user_id) 选择，保留入选用户在全部 27 周的记录。超过 200,000 行时拒绝发布，请减少用户数；不会截断历史。再次导入相同样本复用不可变版本。</p>
      <div v-if="busy" class="real-operation-status" role="status"><LoaderCircle :size="17" class="spinning"/>正在重新检查 29 文件 SHA256、扫描用户窗口并关联元数据，请保留页面。</div>
      <p v-if="error" role="alert" class="error-message">{{error}}</p>
      <div v-if="result" class="success-box"><ShieldCheck :size="18"/><div><strong>独立版本已建立</strong><p>{{number(result.clean_rows)}} 条观测 · {{result.version}}</p></div></div>
    </div>
  </section>
</template>
