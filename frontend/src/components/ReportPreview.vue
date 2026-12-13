<script setup>
import { computed } from 'vue'
import { Download, FileSpreadsheet } from 'lucide-vue-next'
import { useQuery, state, selectedDataset, download } from '../store'
import { number, percent } from '../api'
import { experimentPreview } from '../experiments'
import { recordPeriod, EXPOSURE_LABELS } from '../quality'
import DataState from './DataState.vue'

const props = defineProps({kind:{type:String,required:true}})
const format = defineModel('format',{type:String,required:true})
const experiments = props.kind==='experiments'
const logs = props.kind==='behaviors'
const {data,error,loading,reload} = useQuery('/'+props.kind,
  ()=>experiments ? {dataset_id:state.dataset} : logs ? {page_size:5} : {}, !experiments)
const count = computed(()=>experiments ? data.value?.length : logs ? data.value?.total : data.value?.total_rows)
const columns = experiments ? ['算法与标签','种子','数据版本','NDCG @K'] : logs ? ['用户 ID','视频 ID','观看时长','时段'] : ['指标','当前值','分母']
const rows = computed(()=>{
  if (!data.value) return []
  if (experiments) return data.value.slice(0,5).map(experimentPreview)
  if (logs) return data.value.items.map(row=>[row.user_id,row.video_id,number(row.watch_time)+' s',recordPeriod(row,selectedDataset.value)])
  return data.value.kpis.map(k=>[k.label,k.key.endsWith('_rate')?percent(k.value):number(k.value)+(k.key==='avg_watch_time'?' s':''),number(k.denominator)])
})
const scope = computed(()=>{
  if (experiments) return '全部已存实验 · 每项使用自身快照和协议'
  const period = state.week!=='' ? 'week_'+String(state.week).padStart(2,'0') : state.start||state.end ? (state.start||'起始')+' 至 '+(state.end||'末尾') : '全部时段'
  return [period,state.category,EXPOSURE_LABELS[state.exposurePolicy],logs?'全部匹配页':'完播阈值 '+Math.round(state.threshold*100)+'%'].filter(Boolean).join(' · ')
})
</script>
<template>
  <section class="panel preview">
    <div class="panel-heading table-heading">
      <div><h2><FileSpreadsheet :size="18" class="teal-text"/>报表预览</h2><p>{{scope}}</p></div>
      <label class="format-select">文件格式
        <select v-model="format" aria-label="报表文件格式"><option value="xlsx">Excel (.xlsx)</option><option value="csv">CSV (.csv)</option></select>
      </label>
    </div>
    <DataState v-if="loading||error||!data" :loading="loading" :error="error" @retry="reload"/>
    <template v-else>
      <div class="summary"><strong>{{number(count)}} {{experiments?'次实验':'条观测'}}</strong>
        <span v-if="experiments||logs">预览 {{rows.length}} 行</span><span v-else>汇总为 {{rows.length}} 项指标</span></div>
      <div v-if="count" class="table-scroll" tabindex="0" aria-label="报表样本">
        <table><thead><tr><th v-for="c in columns" :key="c">{{c}}</th></tr></thead>
          <tbody>
            <tr v-for="(row,index) in rows" :key="index">
              <td v-for="(v,i) in row" :key="i" :class="{version:experiments&&i===2}">{{v??'—'}}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="inline-empty" v-else>当前范围内没有可导出的记录。</p>
      <div class="export-foot"><span>{{experiments?'按创建时间倒序，包含历史版本':selectedDataset?.version}}</span>
        <button class="btn primary" :disabled="!count||!selectedDataset?.version||state.exporting" @click="download(kind,format)">
          <Download :size="16"/>导出 {{format.toUpperCase()}}
        </button>
      </div>
    </template>
  </section>
</template>
<style scoped>
.preview {min-width:0;overflow:hidden}
.preview .table-heading {flex-wrap:wrap;gap:10px;padding-bottom:15px}
.summary,.export-foot {display:flex;align-items:center;flex-wrap:wrap;gap:10px;font-size:13px;color:var(--muted);padding:16px 21px;overflow-wrap:anywhere}
.summary strong {font-size:18px;color:var(--text)}
.export-foot {justify-content:space-between;border-top:1px solid var(--border)}
.preview .table-scroll .version {font:12px Consolas,monospace;white-space:normal;overflow-wrap:anywhere;min-width:125px}
.preview .table-scroll table {min-width:100%;white-space:nowrap}
</style>
