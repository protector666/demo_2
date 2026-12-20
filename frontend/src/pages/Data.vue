<script setup>
import ResearchTabs from '../components/research/ResearchTabs.vue'
import { computed,ref,nextTick } from 'vue'
import { Database, CheckCircle2, AlertTriangle, ArrowRight, Layers, ShieldCheck } from 'lucide-vue-next'
import { state,selectedDataset,resetFilters,navigateWorkspace } from '../store'
import { number } from '../api'
import { KUAIRAND_DATASET,sourceQuality,samplingDescription,deduplicationDescription } from '../quality'
import RecoveryPanel from '../components/RecoveryPanel.vue'
import DatasetVersions from '../components/DatasetVersions.vue'
import ImportReview from '../components/ImportReview.vue'
import CohortImport from '../components/CohortImport.vue'
import VkImport from '../components/VkImport.vue'
import GeminiSource from '../components/GeminiSource.vue'
import ParquetAnalysis from '../components/ParquetAnalysis.vue'
const quality=computed(()=>sourceQuality(selectedDataset.value))
const sampling=computed(()=>selectedDataset.value?.quality?.sampling_config||{})
const provenance=computed(()=>selectedDataset.value?.quality?.provenance||{})
const kuairand=computed(()=>state.dataset===KUAIRAND_DATASET)
const metadataJoin=computed(()=>selectedDataset.value?.quality?.metadata_join)
const recoveryRefresh=ref(0)
const section=ref(selectedDataset.value?.status==='unavailable'?'source':'versions')
const sections=computed(()=>[
  ['versions','版本与质量'],['source','来源与导入'],
  ...(state.dataset==='shortvideo'?[['parquet','全量分析']]:[]),['schema','治理约定'],
])

const importer=ref(null)
async function openUpload(){
  section.value='source'
  await nextTick()
  importer.value?.pickFile()
}
function selectSource(id){
  if (id === state.dataset) resetFilters()
  else navigateWorkspace('data',id)
}
</script>
<template>
  <div v-if="selectedDataset?.status==='unavailable'&&state.dataset==='shortvideo'" class="note-box">
    <Database :size="18"/><span>当前没有行为日志。可直接上传 CSV 或 Parquet 建立第一个数据版本。</span>
    <button class="btn primary" @click="openUpload">选择文件</button>
  </div>
  <div class="section-title"><div><h2>数据源与核验状态</h2><p>来源状态、结构恢复与分析版本分别记录，重建结果不自动升级为已验证原件。</p></div><span class="pill quiet">{{state.datasets.length}} 个数据源</span></div>
  <div class="source-grid"><button v-for="source in state.datasets" :key="source.id" :class="['source-card',{selected:state.dataset===source.id}]" :aria-pressed="state.dataset===source.id" @click="selectSource(source.id)"><div class="source-card-top"><span :class="['source-logo',source.id==='shortvideo'?'purple':'blue']"><Database :size="23"/></span><span :class="['pill',sourceQuality(source).tone]">{{sourceQuality(source).label}}</span></div><h3>{{source.name}}</h3><p>{{sourceQuality(source).detail}}</p><div class="source-counts"><div><strong>{{number(source.rows)}}</strong><small>已导入事件</small></div><div><strong>{{number(source.users)}}</strong><small>匿名用户</small></div><div><strong>{{number(source.items)}}</strong><small>视频</small></div></div><div class="source-card-foot"><span class="source-card-version" :title="source.version">{{source.version||'等待数据'}}</span><span v-if="state.dataset===source.id"><CheckCircle2 :size="15"/>当前数据源</span><span v-else>选择数据源 <ArrowRight :size="14"/></span></div></button></div>
  <ResearchTabs v-model="section" :items="sections" label="数据管理分区"/>
  <div v-show="section==='source'">
  <ImportReview v-if="!kuairand" ref="importer" :key="state.dataset"/>
  <GeminiSource v-if="state.dataset==='shortvideo'"/>
  <RecoveryPanel v-if="state.dataset==='shortvideo'" @refresh="recoveryRefresh++"/>
  <CohortImport v-if="state.dataset==='shortvideo'" :refresh-key="recoveryRefresh"/>
  <VkImport v-else-if="state.dataset==='vk_lsvd'"/>
  <section v-if="kuairand" class="panel compact-panel">
    <div class="panel-heading">
      <div><h2>快手样本与元数据覆盖</h2><p>以快手视频 ID 关联日志、中文文案与模型分类。</p></div>
      <Database :size="20" class="muted"/>
    </div>
    <div v-if="metadataJoin" class="governance-grid">
      <article><strong>中文分类</strong><p>{{number(metadataJoin.category_items)}} / {{number(metadataJoin.items)}} 个视频，覆盖 {{number(metadataJoin.category_rows)}} 条记录</p></article>
      <article><strong>视频文案</strong><p>{{number(metadataJoin.caption_items)}} / {{number(metadataJoin.items)}} 个视频，覆盖 {{number(metadataJoin.caption_rows)}} 条记录</p></article>
      <article><strong>曝光来源</strong><p>常规推荐 {{number(sampling.policy_counts.standard)}} 条<br>随机曝光 {{number(sampling.policy_counts.random)}} 条</p></article>
    </div>
    <div v-else class="panel-footnote">使用本地命令 <code>python -m app.cli import-kuairand --source-root 目录</code> 导入三份官方文件。</div>
  </section>
  </div>
  <ParquetAnalysis v-if="section==='parquet'"/>
  <template v-if="section==='versions'">
  <DatasetVersions/>
  <section class="panel"><div class="panel-heading"><div><h2>当前版本的质量与采样凭证</h2><p>{{selectedDataset?.version||'尚无数据版本'}} · {{quality.label}}</p></div><ShieldCheck :size="20" class="muted"/></div><div class="version-quality-grid"><div><dl class="definition-list"><div><dt>{{state.dataset!=='shortvideo'?'所选用户原始观测行':'读取的展开记录'}}</dt><dd>{{number(selectedDataset?.quality?.raw_rows)}}</dd></div><div><dt>保留的事件行</dt><dd>{{number(selectedDataset?.quality?.clean_rows??selectedDataset?.rows)}}</dd></div><div><dt>{{state.dataset!=='shortvideo'?'合并行数（逐行保留）':'合并的重复展开行'}}</dt><dd>{{number(selectedDataset?.quality?.duplicates)}}</dd></div><div><dt>无效记录</dt><dd>{{number(selectedDataset?.quality?.invalid_rows)}}</dd></div><div v-if="kuairand"><dt>视频时长未知</dt><dd>{{number(selectedDataset?.quality?.unknown_duration_rows)}}</dd></div><div v-else><dt>全源恢复隔离行</dt><dd>{{number(quality.recovery_quarantined_rows)}}</dd></div><div><dt>{{['user_hash_cohort','training_user_sha256_cohort','kuairand_user_sha256_cohort'].includes(sampling.method)?'本 cohort':'本版本'}}清洗隔离行 / 事件</dt><dd>{{number(quality.quarantine_rows)}} / {{number(quality.quarantine_events)}}</dd></div></dl><h4>数据源能力</h4><div class="capabilities"><span v-for="(label,key) in {watch_time:'观看时长',like:'点赞',comment:'评论',forward:'转发',follow:'关注',collect:'收藏',dislike:'负反馈',category:'内容分类',precise_time:'精确时间',click:'点击口径',open_comments:'打开评论区',author_click:'作者主页点击',official_splits:'官方数据划分'}" :key="key" :class="{supported:selectedDataset?.capabilities?.[key]}"><CheckCircle2 v-if="selectedDataset?.capabilities?.[key]" :size="13"/><AlertTriangle v-else :size="13"/>{{label}}</span></div><div v-if="quality.unknown_fields?.length" class="unknown-field-list"><span>来源中未确认的字段</span><code v-for="field in quality.unknown_fields" :key="field">{{field}}</code></div></div><div><dl class="provenance-list"><div><dt>采样方式</dt><dd>{{samplingDescription(selectedDataset)}}</dd></div><div v-if="['user_hash_cohort','training_user_sha256_cohort','kuairand_user_sha256_cohort'].includes(sampling.method)"><dt>请求 / 入选用户</dt><dd>{{number(sampling.requested_users)}} / {{number(sampling.selected_users)}}</dd></div><div><dt>去重策略</dt><dd>{{deduplicationDescription(selectedDataset)}}</dd></div><div><dt>{{state.dataset==='vk_lsvd'?'核验报告 SHA256':'源文件 SHA256'}}</dt><dd class="hash-value">{{(state.dataset==='vk_lsvd'?provenance.manifest_sha256:quality.source_sha256||provenance.source_sha256)||'未记录，不能回核原件'}}</dd></div><div v-if="quality.recovery_id"><dt>恢复凭证</dt><dd class="hash-value">{{quality.recovery_id}}</dd></div></dl><details v-if="provenance.files?.length" class="compatibility-import vk-source-manifest"><summary>查看 {{provenance.files.length}} 个来源文件与 SHA256</summary><p>固定官方 revision：<code>{{provenance.revision}}</code>；行号从 0 开始。</p><dl class="provenance-list"><div v-for="file in provenance.files" :key="file.path"><dt>{{file.path}}</dt><dd class="hash-value">{{file.sha256}}</dd></div></dl></details><p class="note-box">原始文件不覆盖。缺少精确时间或事件标识时，保留每一行，并明确无法可靠去重。观看比例保留可能的重播，不将它视为真实 CTR。</p><ul v-if="quality.warnings?.length" class="evidence-warnings"><li v-for="(warning,index) in quality.warnings" :key="index">{{warning}}</li></ul></div></div></section>
  </template>
  <section v-if="section==='schema'" class="panel compact-panel"><div class="panel-heading"><div><h2>数据治理约定</h2><p>可追溯的结构检查，不能替代上游真实性核验。</p></div><Layers :size="19" class="muted"/></div><div class="governance-grid"><article><strong>原件与版本分离</strong><p>原始源文件、重建产物与分析快照分别保存。切换快照不改写原件或历史实验。</p></article><article><strong>观察窗口如实呈现</strong><p>用户 cohort 保留重建观察窗口中的全部记录；隔离样本和来源缺陷单独报告。</p></article><article><strong>点击率仍需验证</strong><p>点击字段语义与完整曝光分母未确认，不能将观看、互动或作者页点击代替视频 CTR。</p></article></div></section>
</template>

<style scoped>
.source-grid {grid-template-columns:repeat(auto-fit,minmax(min(100%, 290px),1fr))}
.vk-source-manifest .provenance-list>div{display:block}
.vk-source-manifest dt,.vk-source-manifest p{overflow-wrap:anywhere;word-break:break-all}
.vk-source-manifest dd{margin-top:6px}
.vk-source-manifest code{white-space:normal;word-break:break-all}
</style>
