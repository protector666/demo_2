<script setup>
import { computed, onBeforeUnmount, ref } from 'vue'
import { FileUp, ArrowRight, Download, CheckCircle2 } from 'lucide-vue-next'
import TaskProgress from './TaskProgress.vue'
import { followTask } from '../task-poll'
import { validateMapping, required } from '../import-mapping.js'
import { number, request } from '../api'
import { state, resetFilters, refreshAll, notify, selectedDataset } from '../store'

const source = state.dataset
const key = 'pulselens-import-' + source
const input = ref(), file = ref(), sample = ref(), fields = ref({})
const policy = ref('isolate'), limit = ref(100000), draft = ref(), error = ref(''), busy = ref(''), completed = ref()
const summary = computed(() => draft.value?.summary)
const labels = {user_id:'用户 ID', video_id:'视频 ID', watch_time:'观看秒数', duration:'视频秒数',
  period:source==='vk_lsvd'?'周次':'日期', event_time:'时间戳', category:'分类', title:'标题', tags:'标签',
  liked:'点赞', commented:'评论', shared:'转发', followed:'关注', collected:'收藏', disliked:'负反馈'}
const stages = {reading:'读取文件', checking:'校验字段与时间', merging:'合并事件并检查反馈', fingerprint:'核对来源指纹', publishing:'写入新版本'}
const phases = {prepare:'准备版本快照', snapshot:'保存版本快照', activate:'写入并核对事件'}
const publishing = computed(() => draft.value?.stage === 'publishing')
const progressLabel = computed(() => publishing.value ? phases[draft.value.phase] || stages.publishing :
  busy.value || stages[draft.value?.stage])
const mappingError = computed(() => validateMapping(fields.value, source))
const flagLabels = {date_epoch_mismatch:'日期与时间戳不符',hour_epoch_mismatch:'小时与时间戳不符',
  unverified_event_order:'缺少精确事件顺序',multiple_root_categories:'多个一级分类',
  author_fans_time_unverified:'作者粉丝数采样时间未核验'}
let timer, stopTracking, alive = true
onBeforeUnmount(() => { alive = false; clearTimeout(timer); stopTracking?.() })
function pickFile() { input.value?.click() }
defineExpose({ pickFile })
async function inspect(event) {
  const selected = event.target.files[0]
  if (!selected) return
  input.value.value = ''
  completed.value = null
  sample.value = null
  file.value = selected
  error.value = ''
  if (selected.size > 100*1024*1024) { error.value='文件超过 100 MiB，请拆分后重试。'; return }
  const body = new FormData()
  body.append('file', selected)
  busy.value = '检查表头'
  try {
    sample.value = await request('/import/inspect', {method:'POST',body})
    fields.value = {...sample.value.suggested}
  } catch (e) { error.value=e.message }
  finally { busy.value='' }
}
function accept(job) {
  draft.value=job
  if (!alive) return
  if (job.stage==='failed') error.value=job.error
  if (stages[job.stage]) timer=setTimeout(()=>poll(job.id), 450)
}
async function poll(id) {
  try {
    const job=await request('/import/drafts/'+id)
    if (sessionStorage.getItem(key)===id && alive && !busy.value) {error.value='';accept(job)}
  } catch(e) {
    if (sessionStorage.getItem(key)!==id || !alive) return
    if (e.message.includes('过期')) {
      sessionStorage.removeItem(key)
      draft.value=null
      await refreshAll().catch(()=>{})
    }
    error.value=e.message
  }
}
const saved=sessionStorage.getItem(key)
if (saved) { draft.value={id:saved,stage:'reading'}; poll(saved) }

async function review() {
  if (!file.value || mappingError.value || busy.value) return
  busy.value='上传并排队'
  error.value=''
  const body=new FormData()
  for (const [k,v] of Object.entries({file:file.value,dataset_id:source,mapping:JSON.stringify(fields.value),
    policy:policy.value,limit:limit.value})) body.append(k,v)
  try {
    const job=await request('/import/drafts',{method:'POST',body})
    sessionStorage.setItem(key,job.id)
    accept(job)
  } catch(e) { error.value=e.message }
  finally { busy.value='' }
}
async function finish(action) {
  if(busy.value||!draft.value)return
  clearTimeout(timer)
  const id=draft.value.id
  error.value=''
  busy.value=action==='cancel'?'取消检查':'写入新版本'
  if (action==='publish') {
    draft.value={...draft.value,stage:'publishing',phase:'prepare',processed:0,total:0,elapsed_ms:0,server_rss_mib:null}
    stopTracking=followTask(
      signal=>request('/import/drafts/'+id,{signal,timeoutMs:3000}),
      job=>{if(job.stage==='publishing') draft.value=job},
    )
  }
  try {
    const data=await request('/import/drafts/'+id+'/'+action,{method:'POST'})
    sessionStorage.removeItem(key)
    draft.value=null
    if (action==='publish') {
      completed.value=data
      file.value=null
      sample.value=null
      if (source===state.dataset) resetFilters()
      notify(source+' 已激活 '+data.version)
      await refreshAll()
    }
  } catch(e) {
    error.value=e.message
    if (e.status===404 || e.status===410 || e.message.includes('过期') ||
        (action==='publish' && [409,422,500].includes(e.status))) {
      sessionStorage.removeItem(key)
      draft.value=null
      await refreshAll().catch(()=>{})
    }
    else if (action==='publish') {
      timer=setTimeout(()=>poll(id), 650)
    }
  } finally {
    stopTracking?.()
    stopTracking=undefined
    busy.value=''
  }
}
</script>

<template>
  <section class="panel import-review" aria-label="文件导入">
    <div class="panel-heading">
      <div><h2><FileUp :size="18"/>文件导入</h2><p>CSV / Parquet · 上限 100 MiB · 仅确认后激活，原版本可恢复</p></div>
      <input ref="input" hidden type="file" accept=".csv,.parquet" aria-label="选择外部行为日志文件" @change="inspect"/>
      <button v-if="!draft" class="btn primary" :disabled="!!busy" @click="pickFile">{{file?'更换文件':'选择文件'}}</button>
    </div>
    <div v-if="file||draft||error||completed" class="review-body">
      <div v-if="file||draft" class="review-steps">
        <strong>{{ draft?.filename||file?.name }}</strong>
        <span class="pill quiet">{{ summary?'3 / 3　确认版本':draft?'2 / 3　质量检查':'1 / 3　字段映射' }}</span>
      </div>
      <form v-if="sample&&!draft" @submit.prevent="review">
        <div class="table-scroll"><table><thead><tr><th v-for="col in sample.columns" :key="col">{{col}}</th></tr></thead>
          <tbody><tr v-for="(row,i) in sample.rows" :key="i"><td v-for="(cell,j) in row" :key="j">{{cell}}</td></tr></tbody></table></div>
        <p class="field-help">预览前 5 条。标识符按文本读取。重复曝光按用户、视频、精确时间合并，仅有日期或周次时逐行保留。</p>
        <fieldset :disabled="!!busy" class="review-form">
          <label v-for="(label,k) in labels" :key="k" class="field-label">{{label}}{{required.includes(k)?' *':''}}
            <select v-model="fields[k]"><option value="">未映射</option><option v-for="col in sample.columns" :key="col" :value="col">{{col}}</option></select>
          </label>
          <label class="field-label">最多读取行数<input type="number" min="1" max="200000" v-model.number="limit" required/></label>
          <label class="field-label">异常处理<select v-model="policy"><option value="isolate">隔离异常行</option><option value="strict">严格 · 有异常则停止</option></select></label>
        </fieldset>
        <div class="review-steps"><span class="field-help">{{mappingError||'按文件顺序取样，普通上传不会获得官方核验标记。'}}</span>
          <button class="btn primary" :disabled="!!busy||!!mappingError">检查数据 <ArrowRight :size="15"/></button></div>
      </form>
      <TaskProgress v-if="progressLabel && !error" class="review-progress" :label="progressLabel" :job="draft">
        <button v-if="!busy&&!publishing" class="btn" @click="finish('cancel')">取消检查</button>
      </TaskProgress>
      <template v-if="summary&&!publishing">
        <p v-if="draft.elapsed_ms!=null" class="review-complete">
          <CheckCircle2 :size="16"/>检查完成 · 用时 {{ (draft.elapsed_ms / 1000).toFixed(1) }} 秒
        </p>
        <div class="review-stats">
          <div v-for="(label,k) in {raw_rows:'读取记录',clean_rows:'有效事件',duplicates:'合并行',invalid_rows:'无效行',quarantine_rows:'隔离行',replayed_rows:'超时长观看'}" :key="k">
            <span>{{label}}</span><strong>{{number(summary[k])}}</strong></div>
        </div>
        <p v-if="summary.truncated" class="note-box">文件还有其他记录，本次只处理前 {{number(summary.raw_rows)}} 条。</p>
        <p class="field-help">观看时长允许 0 至 604,800 秒，视频时长须大于 0 且不超过 86,400 秒。保留重播，{{summary.deduplication}}。</p>
        <details v-if="Object.keys(summary.row_level_flags).length">
          <summary>保留事件的质量标记</summary>
          <p class="field-help" v-for="(n,flag) in summary.row_level_flags" :key="flag">{{flagLabels[flag]||flag}} · {{number(n)}} 条</p>
        </details>
        <p v-if="summary.missing_fields.length" class="field-help">缺失字段　{{summary.missing_fields.map(k=>labels[k]||k).join('、')}}</p>
        <div v-if="summary.excluded" class="review-steps">
          <div><p v-for="(n,label) in summary.excluded_by_reason" :key="label">{{label}} · {{number(n)}} 行</p>
            <small>异常记录序号（不含表头）　{{summary.examples.map(v=>v.record).join('、')}}{{summary.excluded>5?' 等':''}}</small></div>
          <a class="btn" :href="'/api/import/drafts/'+draft.id+'/issues.csv'"><Download :size="15"/>下载异常行 CSV</a>
        </div>
        <p v-if="summary.blocked" class="error-message">{{summary.blocked}}</p>
        <p v-else class="field-help">将替换 {{selectedDataset?.name}} 的当前版本 {{draft.base_version||'空版本'}}。预览保留 30 分钟，开始写入后不可中止。</p>
      </template>
      <p v-if="error" class="error-message" role="alert">{{error}}</p>
      <div v-if="draft&&!busy&&(error||!progressLabel)" class="actions wrap">
        <button v-if="!publishing" class="btn" @click="finish('cancel')">{{summary||draft.stage==='failed'?'返回调整':'取消检查'}}</button>
        <button v-if="error&&stages[draft.stage]" class="btn" @click="error='';poll(draft.id)">重试</button>
        <button v-if="summary&&!summary.blocked&&!publishing" class="btn primary" @click="finish('publish')">确认并激活 {{number(summary.clean_rows)}} 条事件</button>
      </div>
      <p v-if="completed" role="status"><CheckCircle2 :size="16"/> 已激活 {{completed.version}} · {{number(completed.clean_rows)}} 条事件
        <template v-if="completed.publication"> · 写入用时 {{ (completed.publication.elapsed_ms / 1000).toFixed(1) }} 秒</template></p>
    </div>
  </section>
</template>
<style scoped>
.import-review {margin-bottom:18px}
.panel-heading,.review-steps {display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:12px}
.review-body {padding:0 22px 22px;overflow-wrap:anywhere}
.review-steps {margin:14px 0}
.review-steps strong {min-width:0}
.review-form,.review-stats {display:grid;grid-template-columns:repeat(auto-fit,minmax(min(155px,100%),1fr));gap:12px;padding:16px 0;border:0;margin:0;min-width:0}
.review-form :is(input,select,label) {width:100%;min-width:0}
.review-stats {background:var(--subtle);border-radius:10px;padding:16px;grid-template-columns:repeat(6,1fr)}
.review-stats span,small {font-size:12px;color:var(--muted)}
.review-stats strong {display:block;font-size:21px;margin-top:4px;font-variant-numeric:tabular-nums}
td,th {max-width:200px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.review-progress {background:var(--subtle);border:1px solid var(--border);border-radius:10px;padding:16px 18px;margin-top:14px}
.review-complete {display:flex;gap:6px;align-items:center;color:var(--accent);font-size:13px;margin:12px 0}
@media(max-width:780px){.review-stats{grid-template-columns:repeat(2,1fr)}.review-body{padding:0 14px 16px}}
</style>
