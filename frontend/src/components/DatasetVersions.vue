<script setup>
import { ref,watch,computed } from 'vue'
import { History, RotateCcw, CheckCircle2, X, ShieldAlert } from 'lucide-vue-next'
import { state,useQuery,refreshAll,notify,resetFilters } from '../store'
import { request,number,shortDate } from '../api'
import { sourceQuality } from '../quality'
import { useDialogFocus } from './dialog'
const {data,loading,error,reload}=useQuery(()=>`/datasets/${encodeURIComponent(state.dataset)}/versions`,()=>({}),false)
const candidate=ref(null),busy=ref(false),restoreError=ref('')
watch(()=>state.dataset,()=>{candidate.value=null;restoreError.value=''})
useDialogFocus(()=>!!candidate.value,()=>{if(!busy.value)candidate.value=null})
const current = computed(()=>data.value?.find(v=>v.current))
const previous = computed(()=>data.value?.filter(v=>!v.current)||[])
const target = ref('')
const compare = computed(()=>previous.value.find(v=>v.version===target.value)||previous.value[0])
function delta(key){
  const a=current.value[key], b=compare.value[key]
  if(a==null||b==null) return '—'
  return (a>b?'+':'')+number(a-b)
}
function choose(version){candidate.value={...version,dataset_id:state.dataset};restoreError.value=''}
async function restore(){
  if(!candidate.value||busy.value)return
  const version=candidate.value.version,dataset=candidate.value.dataset_id
  busy.value=true;restoreError.value=''
  try{await request(`/datasets/${encodeURIComponent(dataset)}/versions/${encodeURIComponent(version)}/restore`,{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});await refreshAll();if(dataset===state.dataset)resetFilters();candidate.value=null;notify(`已切换至已有快照 ${version}`)}
  catch(e){if(candidate.value?.version===version)restoreError.value=e.message;else notify(e.message)}
  finally{busy.value=false}
}
</script>
<template>
  <section class="panel"><div class="panel-heading table-heading"><div><h2><History :size="18" class="purple-text"/>不可变数据版本</h2><p>恢复已有快照会切换当前分析版本；历史实验继续关联其原来的版本。</p></div><button class="text-btn" :disabled="loading||busy" @click="reload">刷新版本列表</button></div>
    <div v-if="loading" class="evidence-empty" role="status">正在读取版本清单…</div><div v-else-if="error" class="evidence-empty error-message" role="alert">{{error}}</div>
    <template v-else>
    <div v-if="current && compare" class="version-compare">
      <label>当前版本对比
        <select aria-label="选择对比版本" :value="compare.version" @change="target=$event.target.value">
          <option v-for="v in previous" :key="v.version" :value="v.version">{{v.version}}</option>
        </select>
      </label>
      <span>事件 <b>{{delta('rows')}}</b></span><span>用户 <b>{{delta('users')}}</b></span>
      <small>仅比较数量差，不切换数据。</small>
    </div>
    <div class="table-scroll"><table class="version-table"><thead><tr><th>数据版本</th><th>来源状态</th><th class="numeric">事件 / 用户</th><th>创建时间 (UTC+8)</th><th>快照凭证</th><th>操作</th></tr></thead><tbody><tr v-for="version in data||[]" :key="version.version"><td><strong class="version-name" :title="version.version">{{version.version}}</strong><small class="cell-subtitle">{{version.source}}</small></td><td><span :class="['pill',sourceQuality(version).tone]">{{sourceQuality(version).label}}</span></td><td class="numeric">{{number(version.rows)}} / {{number(version.users)}}</td><td class="date-text">{{shortDate(version.created_at)}}</td><td><code :title="version.snapshot_sha256">{{version.snapshot_sha256?version.snapshot_sha256.slice(0,12)+'…':'未记录'}}</code></td><td><span v-if="version.current" class="pill teal"><CheckCircle2 :size="12"/>当前版本</span><button v-else-if="version.restorable" class="text-btn" :disabled="busy" @click="choose(version)"><RotateCcw :size="13"/>切换此版本</button><span v-else class="muted">无可恢复快照</span></td></tr><tr v-if="!data?.length"><td colspan="6" class="table-empty">暂无已登记快照。建立新版本后，可在此查看来源凭证并切换。</td></tr></tbody></table></div></template>
  </section>
  <div v-if="candidate" class="drawer-backdrop" @click.self="!busy&&(candidate=null)"><section class="drawer" role="dialog" aria-modal="true" aria-label="切换数据版本"><div class="drawer-heading"><div><span class="muted">切换已存在的快照</span><h2>恢复数据版本</h2></div><button class="icon-btn" :disabled="busy" @click="candidate=null" aria-label="关闭版本切换"><X :size="20"/></button></div><p>将当前分析数据切换为以下已登记版本。此操作保留原件与历史快照，不会将来源状态升级为上游已核验。</p><dl class="definition-list"><div><dt>目标版本</dt><dd class="version-target">{{candidate.version}}</dd></div><div><dt>事件数</dt><dd>{{number(candidate.rows)}}</dd></div><div><dt>匿名用户</dt><dd>{{number(candidate.users)}}</dd></div><div><dt>来源状态</dt><dd>{{sourceQuality(candidate).label}}</dd></div></dl><div class="note-box"><ShieldAlert :size="16"/><span>恢复后，请根据数据版本重新选择实验与筛选条件。旧实验不会被改写为新版本结果。</span></div><p v-if="restoreError" class="error-message" role="alert">{{restoreError}}</p><button class="btn primary full-width" :disabled="busy" @click="restore"><RotateCcw :size="15"/>{{busy?'正在恢复快照…':'切换至上述版本'}}</button><button class="btn full-width restore-cancel" :disabled="busy" @click="candidate=null">取消</button></section></div>
</template>

<style scoped>
.version-compare {display:flex;flex-wrap:wrap;align-items:center;gap:12px 24px;font-size:13px;padding:14px 20px;color:var(--muted)}
.version-compare label {max-width:100%;display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.version-compare select {min-width:0;max-width:100%;padding:7px 9px;border-radius:7px;color:var(--text);background:var(--surface);border:1px solid var(--border)}
.version-compare b {color:var(--text);margin-left:5px}
</style>
