<script setup>
import { computed,ref } from 'vue'
import { FolderOpen, FileText, Download, RotateCw, Search, ArrowRight } from 'lucide-vue-next'
import { useQuery,selectedDataset } from '../store'
import { number,shortDate } from '../api'
import { catalogFreshness,fieldStatus,searchFields,fileSize } from '../gemini-source'
const {data,loading,error,reload}=useQuery('/source/gemini',()=>({}),false)
const audit=computed(()=>data.value?.audit)
const freshness=computed(()=>catalogFreshness(data.value))
const query=ref('')
const fields=computed(()=>searchFields(audit.value?.dictionary?.fields||[],query.value))
const active=computed(()=>data.value?.active)
const activeMatches=computed(()=>active.value?.version===selectedDataset.value?.version && active.value?.lineage_matches===true)
</script>
<template>
  <section class="panel gemini-source" aria-labelledby="gemini-title">
    <div class="panel-heading"><div><h2 id="gemini-title"><FolderOpen :size="19"/>Gemini_job 文件怎么用</h2><p>这三个文件共同组成 ShortVideo 数据源；文件夹中的 VK-LSVD 按官方周次独立处理。</p></div><button class="btn" :disabled="loading" @click="reload"><RotateCw :size="14"/>刷新目录</button></div>
    <p v-if="loading" role="status">正在读取文件目录…</p>
    <p v-else-if="error" class="error-message" role="alert">{{error}}</p>
    <p v-else-if="!data?.available">{{data?.reason||'文件目录尚未就绪。'}}</p>
    <template v-else>
      <div class="catalog-check"><span :class="['pill',freshness.tone]">{{freshness.label}}</span><span>审计时间 {{shortDate(audit.created_at)}}</span></div>
      <p v-if="!freshness.matches" class="note-box" role="alert">下列为历史审计结果。输入已变化或缺失，重新生成并核对审计后再用于当前文件判断。</p>
      <div class="file-list"><article v-for="file in audit.files" :key="file.key"><FileText :size="19" class="muted"/><div><h3>{{file.name}}</h3><p>{{file.role}} · {{fileSize(file.bytes)}}</p></div><p class="file-purpose">{{file.processing}}</p></article></div>
      <div class="catalog-flow" aria-label="ShortVideo 处理流程"><div><strong>原始日志</strong><span>保留下载原件</span></div><ArrowRight :size="17"/><div><strong>{{number(audit.recovery.retained_expanded_rows)}}</strong><span>全量重建展开记录</span></div><ArrowRight :size="17"/><div><strong>{{number(audit.recovery.provisional_event_keys)}}</strong><span>暂定事件键，尚待源核验</span></div><ArrowRight :size="17"/><div><strong>{{number(active?.rows)}}</strong><span>当前版本的分析事件</span></div></div>
      <p v-if="activeMatches" class="catalog-lineage">当前 {{number(active.users)}} 位用户、{{number(active.items)}} 个视频的版本凭证与本次审计的原件、重建文件及恢复清单 SHA256 对应。全源隔离 {{number(audit.recovery.quarantined_rows)}} 行。</p>
      <p v-else class="note-box">当前版本未绑定这份完整重建凭证；请在下方导入区选择完整用户 cohort，或查看版本的具体来源。</p>
      <div class="catalog-findings"><article><h3>全量分类结构核对</h3><p>{{number(audit.taxonomy.unique_ids)}} 个分类 ID；全量保留记录中 {{number(audit.taxonomy.counts.hierarchy_matching_rows)}} 行层级匹配，{{number(audit.taxonomy.counts.unknown_category_rows)}} 行 ID 未知，{{number(audit.taxonomy.counts.hierarchy_mismatch_rows)}} 行层级不匹配。计数单位为展开行。</p><details><summary>{{audit.taxonomy.conflicts.length}} 个分类 ID 的字典冲突</summary><ul><li v-for="conflict in audit.taxonomy.conflicts" :key="conflict.category_id"><strong>{{conflict.category_id}} · {{conflict.entries[0].category_name_cn}}</strong><span>{{[...new Set(conflict.entries.map(row=>row.category_name_en))].join(' / ')}}</span></li></ul><p>保留来源译名，不自动纠正或改写历史分类。</p></details></article><article><h3>字段说明与原件有差异</h3><p><code>click</code> 有原始值但缺少业务定义，CTR 继续禁用。</p><p><code>effective_view</code> 原件无此列；项目以观看超过 3 秒派生，不能作为点击。</p><p>分类说明称第三层 ID，原始记录实际包含多个层级，以逐行核对为准。</p></article></div>
      <details class="catalog-dictionary"><summary>查阅 {{audit.dictionary.source_columns}} 个原始字段与配套说明</summary><label class="catalog-search"><Search :size="16"/><input v-model="query" aria-label="搜索字段说明" placeholder="搜索字段、中文含义或注意事项"/></label><div class="table-scroll"><table><thead><tr><th>字段</th><th>来源状态</th><th>说明与注意事项</th></tr></thead><tbody><tr v-for="field in fields" :key="field.name"><td><code>{{field.name}}</code></td><td>{{fieldStatus(field)}}</td><td>{{field.description}}<p v-if="field.note" class="field-note">{{field.note}}</p></td></tr><tr v-if="!fields.length"><td colspan="3">没有匹配字段，请调整关键词。</td></tr></tbody></table></div></details>
      <details class="catalog-hashes"><summary>查看审计时的文件 SHA256</summary><dl class="provenance-list"><div v-for="file in audit.files" :key="file.key"><dt>{{file.name}}</dt><dd class="hash-value">{{file.sha256}}</dd></div></dl><p>目录 SHA256：<span class="hash-value">{{data.audit_sha256}}</span></p></details>
      <div class="catalog-footer"><p>{{data.freshness.note}}</p><a class="btn" href="/api/source/gemini/download" download="Gemini_job_source_catalog.json"><Download :size="14"/>导出文件目录 JSON</a></div>
    </template>
  </section>
</template>
<style scoped>
.gemini-source h2{display:flex;align-items:center;gap:8px}.catalog-check{display:flex;align-items:center;gap:12px;flex-wrap:wrap;font-size:12px;color:var(--muted)}
.gemini-source p{color:var(--text);opacity:.85}.catalog-check,.catalog-flow span,.catalog-findings li span{color:var(--text);opacity:.8}
.file-list{margin:18px 0;border-top:1px solid var(--border)}.file-list article{display:grid;grid-template-columns:24px minmax(230px,1fr) minmax(180px,1fr);gap:12px;padding:16px 0;border-bottom:1px solid var(--border);align-items:center}.file-list h3{overflow-wrap:anywhere}.file-list p{font-size:12px}.file-purpose{color:var(--text)}
.catalog-flow{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:20px;background:var(--subtle);border-left:3px solid var(--purple)}.catalog-flow div{display:flex;flex-direction:column;gap:6px}.catalog-flow strong{font-size:19px}.catalog-flow span{font-size:12px;color:var(--muted)}.catalog-flow>svg{color:var(--muted)}.catalog-lineage{font-size:12px;margin-top:12px}
.catalog-findings{display:grid;grid-template-columns:1fr 1fr;gap:28px;margin:24px 0}.catalog-findings article+article{border-left:1px solid var(--border);padding-left:28px}.catalog-findings p{font-size:12px;margin-top:8px}.catalog-findings details{margin-top:12px}.catalog-findings ul{padding-left:18px}.catalog-findings li{margin:10px 0;font-size:12px}.catalog-findings li span{display:block;color:var(--muted);overflow-wrap:anywhere}
summary{cursor:pointer;font-size:13px;line-height:1.7}details+details{margin-top:16px}.catalog-dictionary{padding-top:16px;border-top:1px solid var(--border)}.catalog-search{display:flex;align-items:center;gap:10px;margin:16px 0;color:var(--muted)}.catalog-search input{width:100%;background:var(--subtle);color:var(--text);padding:10px;border:1px solid var(--border);border-radius:6px}.catalog-dictionary table{min-width:640px;width:100%}.catalog-dictionary td{white-space:normal;vertical-align:top;font-size:12px;line-height:1.7}.catalog-dictionary td:first-child{width:165px}.catalog-dictionary td:nth-child(2){width:150px}.field-note{color:var(--amber);margin-top:5px}.catalog-hashes .provenance-list>div{display:block}.catalog-hashes dd{margin-top:8px}.catalog-hashes dt{overflow-wrap:anywhere}.catalog-footer{display:flex;align-items:center;gap:20px;justify-content:space-between;border-top:1px solid var(--border);padding-top:16px;margin-top:20px}.catalog-footer p{font-size:12px;max-width:580px}.catalog-footer button{flex-shrink:0}
@media(max-width:900px){.file-list article{grid-template-columns:24px 1fr}.file-purpose{grid-column:2}.catalog-flow{display:grid;grid-template-columns:1fr 20px 1fr}.catalog-flow>svg:nth-of-type(2){display:none}.catalog-findings{grid-template-columns:1fr;gap:20px}.catalog-findings article+article{border-left:0;border-top:1px solid var(--border);padding:20px 0 0}.catalog-footer{align-items:flex-start;flex-direction:column}.catalog-flow strong{font-size:17px}}
</style>
