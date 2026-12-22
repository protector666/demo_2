<script setup>
import { computed, ref, watch } from 'vue'
import { ArrowLeft, Download, Save, FileCheck2 } from 'lucide-vue-next'
import { params, state, useQuery, notify, selectedDataset } from '../../store'
import { request, queryString, shortDate } from '../../api'
import DataState from '../DataState.vue'
import ChangeFilters from './ChangeFilters.vue'
import ReportSheet from './ReportSheet.vue'
import { metrics, templates } from './format'
import { settings, switchPage } from './scope'
import paperCss from './paper.css?inline'

const key = ref(''), title = ref(''), template = ref('brief'), busy = ref(false)
const verification = ref(null), sheet = ref(null)
const api = '/analysis-reports'
const source = () => ({dataset_id:state.dataset})
const library = useQuery(api,source,false)
const {data,loading,error,reload} = useQuery(
  ()=>key.value ? api+'/'+key.value : '/change-analysis',
  ()=>key.value ? source() : params(settings()),false)
const defaultTitle = computed(()=>metrics[state.changeMetric]+'变化分析')
const report = computed(()=>key.value ? data.value : {
  analysis:data.value, template:template.value, title:title.value.trim()||defaultTitle.value,
})
const labels = {source:'数据来源',snapshot:'快照',filters:'筛选',windows:'区间指标',groups:'分组贡献',trend:'逐期波动',diagnostics:'分解与同用户对比'}
watch(loading,()=>{verification.value=null})

async function save() {
  const expected = data.value.fingerprint
  const draft = {expected, title:report.value.title, template:template.value}
  busy.value = true
  try {
    const saved = await request(api+'?'+queryString(params(settings())), {
      method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(draft),
    })
    library.reload()
    if (!loading.value && data.value?.fingerprint===expected && !key.value) key.value = saved.id
    notify('已保存分析报告')
  } catch(e) { notify(e.message,true) }
  finally { busy.value=false }
}
async function verify() {
  busy.value=true
  verification.value=null
  const id = key.value
  try {
    const result = await request(api+'/'+id+'/verify?'+queryString(source()))
    if (key.value===id) verification.value=result
  } catch(e) { notify(e.message,true) }
  finally { busy.value=false }
}
function download(format) {
  // All dynamic text is escaped by Vue. Export only the static report, without the workspace.
  const html = format==='html'
  const content = html
    ? '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'"><title>PulseLens 分析报告</title><style>'+
      paperCss+'</style></head><body>'+sheet.value.innerHTML+'</body></html>'
    : JSON.stringify(report.value,null,2)
  const url = URL.createObjectURL(new Blob([content],{type:html?'text/html;charset=utf-8':'application/json'}))
  const link = document.createElement('a')
  link.href=url
  link.download=['PulseLens',state.dataset,report.value.template,key.value.slice(0,10)||'preview'].join('-')+'.'+format
  link.click()
  setTimeout(()=>URL.revokeObjectURL(url),30000)
}
</script>
<template>
  <section class="panel report-studio">
    <div class="report-tools">
      <label>报告库<select v-model="key" aria-label="选择分析报告" :disabled="busy">
        <option value="">新建报告 · 当前筛选</option>
        <option v-for="item in library.data.value?.items" :key="item.id" :value="item.id">
          {{ item.title }} · {{ templates[item.template] }} · {{ shortDate(item.saved_at) }}
        </option>
      </select></label>
      <span v-if="library.data.value?.damaged" role="alert">{{ library.data.value.damaged }} 份存档校验失败，未列出。</span>
      <button v-if="library.error.value" class="text-btn" @click="library.reload">报告库读取失败，重试</button>
      <button v-if="key" class="btn" :disabled="busy" @click="key=''">回到预览</button>
      <button v-else class="text-btn" @click="switchPage(false)"><ArrowLeft :size="15"/>查看变化分析</button>
    </div>
    <template v-if="!key">
      <ChangeFilters>
        <label>模板<select v-model="template" :disabled="busy" aria-label="报告模板">
          <option v-for="(label,id) in templates" :key="id" :value="id">{{ label }}</option>
        </select></label>
      </ChangeFilters>
    </template>
    <DataState v-if="loading||error" :loading="loading" :error="error" @retry="reload"/>
    <div v-else-if="!report?.analysis?.rows" class="empty-state"><h3>没有可用于报告的观测记录</h3><p>请调整时间或筛选条件。</p></div>
    <template v-else>
      <div class="report-tools">
        <span v-if="key">{{ report.analysis.source.version!==selectedDataset?.version?'历史版本':'已保存' }} · 仅显示存档条件，不随顶部筛选改变</span>
        <label class="report-name" v-else>标题<input maxlength="80" v-model="title" :disabled="busy" :placeholder="defaultTitle" aria-label="报告标题"/></label>
        <div class="actions">
          <button class="btn" @click="download('html')"><Download :size="15"/>HTML</button>
          <button class="btn" @click="download('json')"><Download :size="15"/>JSON</button>
          <button class="btn primary" :disabled="busy" v-if="!key" @click="save"><Save :size="15"/>{{ busy?'保存中…':'保存报告' }}</button>
          <button class="btn primary" :disabled="busy" v-else @click="verify"><FileCheck2 :size="15"/>{{ busy?'核对中…':'逐项复算' }}</button>
        </div>
      </div>
      <div class="report-tools verification" v-if="verification" role="status">
        <strong v-if="verification.reason">{{ verification.reason }}</strong>
        <span v-for="(name,id) in labels" :key="id" v-show="id in verification.checks" :class="{matched:verification.checks[id]}">
          {{ name }} · {{ verification.checks[id]===null?'未核对':verification.checks[id]?'一致':'有差异' }}
        </span>
      </div>
      <div class="sheet-note">{{ report.template==='brief'?'简报列出贡献前五组与异常期':'详表列出全部分组与观测期' }} · HTML 与预览一致 · JSON 含完整计算结果</div>
      <div class="sheet" ref="sheet"><ReportSheet :report="report"/></div>
    </template>
  </section>
</template>

<style scoped>
.report-tools,.report-tools label{display:flex;flex-wrap:wrap;gap:10px;align-items:center}
.report-tools{padding:13px var(--panel-pad);border-bottom:1px solid var(--border);font-size:13px;color:var(--muted);justify-content:space-between;gap:15px 25px}
.report-tools select{max-width:min(44vw,480px);text-overflow:ellipsis;color:var(--text)}
.report-tools input{flex:1;min-width:100px;color:var(--text)}
.report-name{flex:1 1 320px}
.report-tools .actions{flex-wrap:wrap}
.sheet-note{text-align:center;padding:14px 12px 0;background:var(--subtle);color:var(--muted);font-size:12px}
.sheet{padding:14px 24px 24px;background:var(--subtle)}
.sheet :deep(.analysis-paper){border:1px solid var(--border);box-shadow:0 6px 16px #14264108}
.verification{justify-content:flex-start;color:var(--amber)}
.matched{color:var(--teal)}
</style>
