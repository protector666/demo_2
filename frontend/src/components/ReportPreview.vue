<script setup>
import { computed,ref,watch,toRef } from 'vue'
import { Download,FileSpreadsheet,SlidersHorizontal,Bookmark,Trash2,ImageDown } from 'lucide-vue-next'
import { useQuery,state,selectedDataset,download,notify,params } from '../store'
import { number } from '../api'
import { describeScope,fieldNames,readPresets,restoreFilters,settingsIssue } from '../reports'
import DataState from './DataState.vue'
import Chart from './Chart.vue'

const props=defineProps({kind:{type:String,required:true},restored:Object})
const format=defineModel('format',{type:String,required:true})
const numericFields = ['numerator','denominator','value']
const experiments=props.kind==='experiments', logs=props.kind==='behaviors'
const initial=props.restored
const q=logs ? toRef(state,'query') : ref('')
const draft=ref(q.value)
const sort=logs ? toRef(state,'orderBy') : ref('time')
const direction=logs ? toRef(state,'direction') : ref('desc')
watch(q,value=>{draft.value=value})
const fields=ref(initial?.fields?.slice()??null), chart=ref(null)
const expected=ref(initial?.experiment_signature||'')
const key=computed(()=>['pulselens-report-v1',state.dataset,selectedDataset.value?.version,props.kind].join('/'))
const presets=ref([]),presetName=ref(''),selected=ref('')
watch(key,()=>{
  selected.value=''
  try{presets.value=readPresets(localStorage,key.value)}catch{presets.value=[]}
},{immediate:true})
const settings=computed(()=>{
  const base={kind:props.kind,dataset_id:state.dataset,dataset_version:selectedDataset.value?.version}
  if(experiments)return base
  return params({...base,...(logs?{q:q.value,sort:sort.value,direction:direction.value}:{})})
})
const {data,error,loading,reload}=useQuery('/reports/preview',()=>settings.value,false)
const available=computed(()=>data.value?.fields||[])
const chosen=computed(()=>fields.value??available.value)
const stale=computed(()=>expected.value && expected.value!==data.value?.experiment_signature)
const invalid=computed(()=>!chosen.value.length||chosen.value.some(k=>!available.value.includes(k)))
const scope=computed(()=>describeScope(settings.value))
const trend=computed(()=>({
  animation:false,grid:{top:16,bottom:38,left:62,right:28},
  xAxis:{type:'category',data:data.value?.trend.map(r=>r.period),axisLabel:{hideOverlap:true}},
  yAxis:{type:'value',minInterval:1},
  series:[{name:'观测数',type:'bar',barMaxWidth:38,itemStyle:{borderRadius:[4,4,0,0]},data:data.value?.trend.map(r=>r.views)}],
}))
function toggle(k){
  fields.value=chosen.value.includes(k)?chosen.value.filter(f=>f!==k):[...chosen.value,k]
}
function display(v,key,row){
  if(v!=null && key==='value' && row.unit==='%')return (v*100).toFixed(2)+'%'

  if(v==null)return '—'
  if(typeof v==='object')return JSON.stringify(v)
  if(typeof v==='number'&&!Number.isInteger(v))return Number(v.toFixed(6))
  return String(v)
}
function updatePresets(items){
  try{localStorage.setItem(key.value,JSON.stringify(items));presets.value=items;return true}
  catch{notify('无法写入浏览器存储，请检查站点设置。');return false}
}
function save(){
  const name=presetName.value.trim()
  if(!name||invalid.value||draft.value!==q.value)return
  if(presets.value.some(p=>p.name===name)){notify('名称已存在，请使用其他名称。');return}
  if(presets.value.length>=20){notify('已保存 20 个方案，请先移除不需要的方案。');return}
  const item={name,settings:{...settings.value,fields:chosen.value.slice(),format:format.value}}
  if(updatePresets([item,...presets.value])){presetName.value='';selected.value=name;notify('方案已保存到本机浏览器')}
}
function apply(){
  const s=presets.value.find(p=>p.name===selected.value)?.settings
  const issue=settingsIssue(s,selectedDataset.value)
  if(issue||s.kind!==props.kind){notify(issue||'方案类型不匹配');return}
  if (s.kind!=='experiments') Object.assign(state,{cohort:''},restoreFilters(s))
  fields.value=s.fields.slice()
  format.value=s.format
  draft.value=q.value=s.q||''
  sort.value=s.sort||'time'
  direction.value=s.direction||'desc'
  expected.value=''
}
function remove(){
  if(updatePresets(presets.value.filter(p=>p.name!==selected.value)))selected.value=''
}
function run(){
  download(props.kind,format.value,q.value,{
    fields:chosen.value.join(','),...(logs?{sort:sort.value,direction:direction.value}:{}),
    experiment_signature:data.value.experiment_signature,
  })
}
</script>
<template>
  <section class="panel preview">
    <header><div><h2><FileSpreadsheet :size="18" class="teal-text"/>报表预览</h2><p>{{scope}}</p></div>
      <select v-model="format" aria-label="报表文件格式"><option value="xlsx">Excel (.xlsx)</option><option value="csv">CSV (.csv)</option></select>
    </header>
    <div class="controls">
      <form v-if="logs" @submit.prevent="q=draft">
        <input type="search" v-model="draft" maxlength="150" aria-label="明细关键词" placeholder="用户、视频 ID 或标题"/>
        <button class="btn">查询</button>
        <select v-model="sort" aria-label="明细排序"><option value="time">时间</option><option value="watch_time">观看时长</option><option value="duration">视频时长</option><option value="watch_ratio">观看比例</option></select>
        <select v-model="direction" aria-label="排列方向"><option value="desc">降序</option><option value="asc">升序</option></select>
      </form>
      <details class="presets">
        <summary><Bookmark :size="15"/>保存与调用筛选方案 <b>{{presets.length}}</b></summary>
        <p>保存在本机浏览器，按来源、版本和报表类型区分。包含关键词和所选字段。</p>
        <form @submit.prevent="save">
          <input v-model="presetName" placeholder="方案名称" aria-label="方案名称" maxlength="32" required/>
          <button class="btn" :disabled="loading||invalid||draft!==q||!presetName.trim()">保存方案</button>
        </form>
        <form v-if="presets.length" @submit.prevent="apply">
          <select v-model="selected" aria-label="已保存方案"><option value="">选择已保存方案</option><option v-for="p in presets" :key="p.name">{{p.name}}</option></select>
          <button class="btn" :disabled="!selected">应用方案</button>
          <button class="icon-btn" type="button" aria-label="移除所选方案" :disabled="!selected" @click="remove"><Trash2 :size="16"/></button>
        </form>
      </details>
      <details v-if="available.length" class="fields">
        <summary><SlidersHorizontal :size="15"/>选择导出字段 <b>{{chosen.length}} / {{available.length}}</b></summary>
        <p>按勾选顺序导出主表。CSV 另附来源列，Excel 保留口径页及分析报告的汇总页。</p>
        <div class="field-actions"><button class="text-btn" @click="fields=null">全部字段</button><button class="text-btn" @click="fields=[]">清空字段</button></div>
        <div class="choices"><label v-for="key in available" :key="key" :title="key">
          <input type="checkbox" :checked="chosen.includes(key)" @change="toggle(key)"/>{{fieldNames[key]||key}}
        </label></div>
      </details>
    </div>
    <DataState v-if="loading||error||!data" :loading="loading" :error="error" @retry="reload"/>
    <template v-else>
      <div v-if="stale" class="notice" role="alert">保存实验的集合发生了变化，无法原样复现。<button class="text-btn" @click="expected=''">改用最新实验</button></div>
      <div v-if="draft!==q" class="notice">关键词已修改，请先点击查询。</div>
      <div v-if="invalid" class="notice">至少选择一个当前可用的字段。<button class="text-btn" @click="fields=null">恢复全部字段</button></div>
      <div class="summary"><strong>{{number(data.total)}} {{experiments?'次实验':'条观测'}}</strong>
        <span v-if="data.total">{{experiments||logs?'预览前 '+data.items.length+' 行':'汇总为 '+data.items.length+' 项指标'}}</span>
      </div>
      <div v-if="data.total&&!invalid" class="table-scroll" :class="{metrics:kind==='overview'}" tabindex="0" role="region" aria-label="报表样本">
        <table><thead><tr><th v-for="k in chosen" :key="k" :class="{numeric:numericFields.includes(k)}" :title="k">{{fieldNames[k]||k}}</th></tr></thead>
          <tbody><tr v-for="(row,index) in data.items" :key="index">
            <td v-for="k in chosen" :key="k" :class="{definition:k==='description',numeric:numericFields.includes(k)}" :title="String(row[k]??'—')">{{display(row[k],k,row)}}</td>
          </tr></tbody>
        </table>
      </div>
      <p class="inline-empty" v-if="!data.total">当前范围内没有可导出的记录。</p>
      <p v-if="kind==='overview'&&format==='csv'" class="csv-note">CSV 中比率保留原值，例如 0.75 表示 75%。</p>
      <div v-if="data.trend.length" class="trend">
        <div><strong>各时段观测量</strong>
          <button class="text-btn" @click="chart.savePNG(selectedDataset.name+' · 各时段观测量',scope,data.dataset_version)"><ImageDown :size="16"/>导出 PNG</button></div>
        <Chart ref="chart" :height="190" :option="trend" label="各时段观测量"/>
      </div>
      <footer><span>{{data.dataset_version}}</span>
        <button class="btn primary" :disabled="!data.total||invalid||stale||draft!==q||state.exporting" @click="run">
          <Download :size="16"/>导出 {{format.toUpperCase()}}
        </button>
      </footer>
    </template>
  </section>
</template>
<style scoped>
.preview{min-width:0;overflow:hidden;font-size:13px}
header,.summary,footer,.trend>div:first-child,form,.field-actions{display:flex;align-items:center;flex-wrap:wrap;gap:10px}
header,.summary,footer,.controls,.trend,.notice{padding:16px 21px;overflow-wrap:anywhere}
header,footer,.trend>div:first-child{justify-content:space-between}
header h2,summary{display:flex;align-items:center;gap:8px}
header p,details p{margin:6px 0 0;color:var(--muted);line-height:1.65}
input:not([type=checkbox]),select{color:var(--text);background:var(--surface);border:1px solid var(--border);border-radius:8px;min-width:0;padding:9px 11px;max-width:100%}
form input{flex:1 1 155px}
.controls,.trend,footer{border-top:1px solid var(--border)}
.controls{background:var(--subtle)}
.controls>form{margin-bottom:12px}
details+details{margin-top:14px}
summary{cursor:pointer;color:var(--accent);font-weight:600}
summary::after{content:'＋';margin-left:auto}details[open] summary::after{content:'−'}
summary b{font-variant-numeric:tabular-nums;font-size:12px;color:var(--muted)}
details form,.field-actions{margin-top:11px}
.choices{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,156px),1fr));gap:10px;margin-top:14px}
.choices label{display:flex;gap:6px;align-items:center;cursor:pointer;overflow-wrap:anywhere}
.choices input{accent-color:var(--accent)}
.summary,footer{color:var(--muted)}
.summary strong{font-size:18px;color:var(--text)}
.table-scroll table{min-width:100%;white-space:nowrap}
.preview .metrics :is(td,th) {padding:12px 14px}
.preview .metrics td.definition {min-width:180px;max-width:46ch;white-space:normal;line-height:1.55;color:var(--muted)}
@media(max-width:1320px){.preview .metrics :is(td,th) {padding:10px 8px}}
.preview td{max-width:245px;overflow:hidden;text-overflow:ellipsis}
.csv-note{margin:10px 20px;color:var(--muted)}
.notice{background:var(--accent-soft);color:var(--text)}
@media(max-width:600px){header,.summary,footer,.controls,.trend{padding:14px}.choices{grid-template-columns:1fr 1fr}}
</style>
