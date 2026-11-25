<script setup>
import { reactive, ref, watch, onBeforeUnmount } from 'vue'
import { state, useQuery } from '../store'
import { queryString, number, percent } from '../api'
import DataState from './DataState.vue'

const {data:status, loading:statusLoading, error:statusError, reload:reloadStatus} = useQuery('/analysis/parquet/status', () => ({dataset_id:'shortvideo'}), false)
const result = ref(null), loading = ref(false), error = ref('')
const filters = reactive({start:state.start, end:state.end, category:state.category, completion_threshold:state.threshold})
let sequence = 0, controller
function invalidate() {sequence++; controller?.abort(); result.value=null; loading.value=false; error.value=''}
watch(() => JSON.stringify(filters), invalidate)
onBeforeUnmount(invalidate)
async function queryFull() {
  const current = ++sequence
  controller?.abort(); controller=new AbortController()
  const query = {dataset_id:'shortvideo', ...filters, version:status.value.version}
  loading.value=true; error.value=''; result.value=null
  try {
    const response=await fetch(`/api/analysis/parquet/query?${queryString(query)}`,{signal:controller.signal})
    const value=await response.json()
    if(!response.ok) throw new Error(typeof value.detail==='string'?value.detail:'全量查询失败')
    if(current===sequence) result.value=value
  } catch(e) {if(current===sequence && e.name!=='AbortError')error.value=e.message}
  finally {if(current===sequence)loading.value=false}
}
</script>

<template>
  <section class="panel parquet-panel" aria-label="独立全量 Parquet 分析层">
    <div class="panel-heading"><div><h2>全量 Parquet 分析层 <span class="pill quiet">只读 · 独立于在线样本</span></h2><p>按曝光时间派生东八区日期，原始日期、小时与来源定位保留。</p></div><button class="text-btn" @click="reloadStatus">刷新分析层状态</button></div>
    <div class="parquet-body">
      <DataState v-if="statusLoading || statusError || !status" :loading="statusLoading" :error="statusError" @retry="reloadStatus"/>
      <template v-else-if="status.available">
        <div class="parquet-counts"><span>恢复展开行 <strong>{{number(status.counts.expanded_rows)}}</strong></span><span>清洗去重事件 <strong>{{number(status.counts.events)}}</strong></span><span>原始隔离行 <strong>{{number(status.source_quarantined_rows)}}</strong></span><span>新增清洗拒绝行 <strong>{{number(status.counts.rejected_expanded_rows)}}</strong></span></div>
        <p class="note-box">这份全量事件层描述保守恢复来源中的可用事件。在线库仍是当前用户 cohort，原有概览和实验保持各自版本；展开行数不能当作独立曝光数。</p>
        <p>以下筛选仅作用于独立全量事件层，不改变在线样本或研究。日期按东八区曝光时间解释。</p>
        <div class="parquet-filters"><label>开始日期<input v-model="filters.start" type="date" aria-label="全量分析开始日期"/></label><label>结束日期<input v-model="filters.end" type="date" aria-label="全量分析结束日期"/></label><label>主分类<input v-model.trim="filters.category" aria-label="全量分析主分类" placeholder="留空为全部，如生活" maxlength="150"/></label><label>近似完播阈值<input v-model.number="filters.completion_threshold" type="number" min="0.5" max="1" step="0.05" aria-label="全量分析完播阈值"/></label></div>
        <div class="parquet-actions"><button class="btn primary" :disabled="loading" @click="queryFull">{{loading?'正在扫描分区…':'查询全量事件'}}</button><small>查询前核对所选事件文件 SHA256；筛选变化后请重新查询。</small></div>
        <DataState v-if="error" :error="error" @retry="queryFull"/>
        <template v-if="result">
          <h3>全量事件查询结果</h3><div class="parquet-counts"><span>事件 <strong>{{number(result.summary.events)}}</strong></span><span>用户 <strong>{{number(result.summary.users)}}</strong></span><span>视频 <strong>{{number(result.summary.videos)}}</strong></span><span>有效观看率 <strong>{{percent(result.summary.effective_rate)}}</strong></span><span>近似完播率 <strong>{{percent(result.summary.completion_rate)}}</strong></span></div>
          <div class="parquet-table"><table><thead><tr><th>反馈</th><th>正例 / 已知事件</th><th>未知事件</th><th>率</th></tr></thead><tbody><tr v-for="(label,key) in {liked:'点赞',commented:'评论',shared:'转发',followed:'关注',collected:'收藏',disliked:'负反馈'}" :key="key"><td>{{label}}</td><td>{{number(result.feedback[key].positive)}} / {{number(result.feedback[key].known)}}</td><td>{{number(result.feedback[key].unknown)}}</td><td>{{percent(result.feedback[key].rate)}}</td></tr></tbody></table></div>
          <p>根分类覆盖合计 {{number(result.summary.membership_count)}}；1/m 分摊贡献合计 {{number(result.summary.contribution_sum)}}；含未知关系 {{number(result.summary.unresolved_events)}} 个事件。</p>
          <p v-if="!result.summary.events" class="inline-empty">当前筛选没有全量事件，空分母保持未知。</p>
          <details><summary>查看全部根分类贡献</summary><div class="parquet-table"><table><thead><tr><th>根分类</th><th>涉及事件数</th><th>分摊贡献</th></tr></thead><tbody><tr v-for="row in result.categories" :key="row.category_id"><td>{{row.name}}</td><td>{{number(row.event_count)}}</td><td>{{number(row.contribution)}}</td></tr></tbody></table></div></details>
        </template>
        <details class="parquet-evidence"><summary>分析版本与统计范围</summary><p>版本：<code>{{status.version}}</code></p><p>状态页仅检查输出文件大小；查询对所选事件文件做完整SHA256核对，不等同于重新认证上游原件。</p><p>分区时间：曝光 epoch → Asia/Shanghai；主分类筛选先选事件，再统计全部根分类关系。CTR仍不可计算。</p><p>恢复CSV SHA256：<code>{{status.inputs.recovered}}</code></p><p>清单 SHA256：<code>{{status.manifest_sha256}}</code></p><p>最大规范化批次 {{number(status.peak_buffer_rows)}} 行；最大事件展开 {{number(status.peak_event_rows)}} 行。</p></details>
      </template>
      <p v-else class="note-box">{{status.reason}} 构建入口：<code>.venv\Scripts\python.exe scripts/build_parquet.py</code>；此操作建立独立版本，不导入在线库。</p>
    </div>
  </section>
</template>

<style scoped>
.parquet-panel .panel-heading{flex-wrap:wrap}.parquet-body{padding:20px 23px;font-size:12px;line-height:1.8}
.parquet-panel h2{flex-wrap:wrap}.parquet-filters{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;margin:12px 0}.parquet-filters label{display:flex;flex-direction:column;gap:5px;min-width:0}.parquet-filters input{width:100%;min-width:0;box-sizing:border-box}
.parquet-counts,.parquet-actions{display:flex;flex-wrap:wrap;gap:14px 24px;align-items:center;margin:10px 0 18px}.parquet-counts strong{margin-left:6px}
.parquet-actions small{color:var(--muted)}.parquet-evidence{margin-top:18px}code{overflow-wrap:anywhere;white-space:normal}
.parquet-table{overflow:auto;max-height:400px;margin:12px 0}.parquet-table table{min-width:480px;width:100%;border-collapse:collapse;text-align:left}
th,td{padding:9px 12px;border-bottom:1px solid var(--border)}summary{cursor:pointer}h3{margin-top:20px}
</style>
