<script setup>
import { computed } from 'vue'
import { FileCheck2, RotateCw, Download, ShieldAlert } from 'lucide-vue-next'
import { useQuery } from '../store'
import { number } from '../api'
const {data,loading,error,reload}=useQuery('/source/recovery',()=>({}),false)
const emit=defineEmits(['refresh'])
const manifest=computed(()=>data.value?.available?data.value.manifest:null)
const reasons=computed(()=>Object.entries(manifest.value?.counts?.quarantine_reasons||{}))
function evidence(value){return typeof value==='string'?value:JSON.stringify(value,null,2)}
function downloadManifest(){if(!manifest.value)return;const url=URL.createObjectURL(new Blob([JSON.stringify(manifest.value,null,2)],{type:'application/json'}));const link=document.createElement('a');link.href=url;link.download=`source-recovery-${(manifest.value.source_sha256||'manifest').slice(0,12)}.json`;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
async function refresh(){await reload();emit('refresh')}
</script>
<template>
  <section class="panel recovery-panel"><div class="panel-heading"><div><h2><FileCheck2 :size="18" class="blue-text"/>保守重建与隔离报告</h2><p>保留原件，记录重建规则；重建完成不等于上游数据已核验。</p></div><button class="btn" :disabled="loading" @click="refresh"><RotateCw :size="14" :class="{spinning:loading}"/>读取报告</button></div>
    <div v-if="loading" class="evidence-empty" role="status">正在读取重建报告…</div>
    <div v-else-if="error" class="evidence-empty error-message" role="alert">{{error}}</div>
    <div v-else-if="!manifest" class="evidence-empty"><ShieldAlert :size="25"/><strong>重建产物尚未就绪</strong><p>当前没有完整的恢复清单。已有样本仍应按来源待核验处理；原始文件保持保留。</p></div>
    <template v-else><div class="recovery-stats"><div><strong>{{number(manifest.counts?.physical_data_lines)}}</strong><span>原始物理数据行</span></div><div><strong>{{number(manifest.counts?.retained_rows??manifest.row_count)}}</strong><span>保留展开记录</span></div><div><strong>{{number(manifest.counts?.quarantined_rows)}}</strong><span>隔离记录</span></div><div><strong>{{number(manifest.unique_events)}}</strong><span>重建事件键</span></div></div><div class="recovery-content"><div><h4>结构恢复凭证</h4><dl class="provenance-list"><div><dt>核验状态</dt><dd><span class="pill blue">重建待源文件核验</span></dd></div><div><dt>报告日期范围</dt><dd>{{manifest.time_window?.min_date||'—'}} 至 {{manifest.time_window?.max_date||'—'}}</dd></div><div><dt>原件 SHA256</dt><dd class="hash-value">{{manifest.source_sha256||'未记录'}}</dd></div><div><dt>重建文件 SHA256</dt><dd class="hash-value">{{manifest.recovered_sha256||'未记录'}}</dd></div></dl><details class="recovery-details"><summary>查看重建配方</summary><pre class="code-block">{{evidence(manifest.recipe)}}</pre></details></div><div><h4>隔离原因与限制</h4><div v-if="reasons.length" class="quarantine-reasons"><div v-for="[reason,count] in reasons" :key="reason"><span>{{reason}}</span><strong>{{number(count)}}</strong></div></div><p v-else class="muted">报告未列出隔离原因统计。</p><ul class="evidence-warnings"><li v-for="(warning,index) in manifest.warnings||[]" :key="index">{{warning}}</li></ul><button class="btn" @click="downloadManifest"><Download :size="14"/>导出恢复清单 JSON</button></div></div><div class="panel-footnote">此清单描述本地结构恢复与隔离结果，不能证明上游字段含义、完整曝光分母或平台总体分布。</div></template>
  </section>
</template>
