<script setup>
import ChangeExplorer from '../components/changes/ChangeExplorer.vue'
import BehaviorInsights from '../components/BehaviorInsights.vue'
import ResearchTabs from '../components/research/ResearchTabs.vue'
import { useDialogFocus } from "../components/dialog"
import { computed, ref, watch, toRef } from 'vue'
import { useSearch } from '../composables/useSearch'
import { X, ArrowDown, ArrowUp, Columns3, ChevronRight, Search, Download, Heart, MessageCircle, Share2, SlidersHorizontal, UserPlus, Bookmark, ThumbsDown } from 'lucide-vue-next'
import { state,download,selectedDataset,navigateWorkspace } from '../store'
import { number,percent } from '../api'
import { exposureLabel,KUAIRAND_DATASET,recordPeriod,recordSource } from '../quality'
import DataState from '../components/DataState.vue'
import Pagination from '../components/Pagination.vue'
const feedbacks=[{key:'liked',capability:'like',label:'点赞',icon:Heart},{key:'commented',capability:'comment',label:'评论',icon:MessageCircle},{key:'shared',capability:'forward',label:'转发',icon:Share2},{key:'followed',capability:'follow',label:'关注',icon:UserPlus},{key:'collected',capability:'collect',label:'收藏',icon:Bookmark},{key:'disliked',capability:'dislike',label:'负反馈',icon:ThumbsDown}]
const hasCategory=computed(()=>!!selectedDataset.value?.capabilities?.category)
const kuairand=computed(()=>state.dataset===KUAIRAND_DATASET)
const weekly=computed(()=>selectedDataset.value?.time_granularity==='week')
function flagText(value){return value===true?'是':value===false?'否':'未知'}
function feedbackLabel(row,feedback){if(!selectedDataset.value?.capabilities?.[feedback.capability])return `${feedback.label}字段不可用`;if(row[feedback.key]==null||row.known_fields?.[feedback.key]===false)return `${feedback.label}标签未知`;return `${row[feedback.key]?'有':'无'}${feedback.label}标记`}
const sort = toRef(state,'orderBy'), direction = toRef(state,'direction')
const scope = () => ({sort:sort.value, direction:direction.value})
const {page,q,query,data,loading,error,reload} = useSearch('/behaviors', scope)
const options = {duration:'视频时长', watch_ratio:'观看比例', feedback:'互动行为', time:'曝光时间 / 周次'}
const columns = ref(Object.keys(options))
const columnTrigger = ref(null)
function closeColumns() {showColumns.value=false;columnTrigger.value?.focus()}
const showColumns = ref(false), detail = ref(null)
useDialogFocus(()=>!!detail.value, ()=>{detail.value=null})
watch(loading,()=>{detail.value=null})
function known(row, feedback) {
  return !!selectedDataset.value?.capabilities?.[feedback.capability] && row[feedback.key]!=null && row.known_fields?.[feedback.key]!==false
}

const section = toRef(state,'behaviorTab')
const pending = computed(() => loading.value || q.value !== query.value || !data.value || !!error.value)
</script>
<template>
 <ResearchTabs v-model="section" :items="[['logs','行为日志'],['insights','行为洞察'],['changes','变化分析']]" label="行为探索分区"/>
 <BehaviorInsights v-if="section==='insights'"/>
 <ChangeExplorer v-else-if="section==='changes'"/>
 <template v-else>
 <section class="panel"><div class="panel-heading table-heading"><div><h2>行为日志</h2><p>{{pending ? "按用户 ID、视频 ID 或标题搜索" : "共 " + number(data.total) + " 条匹配记录，导出包含全部匹配页"}}</p></div><div class="actions"><label class="search-input"><Search :size="16"/><input v-model="q" type="search" maxlength="150" placeholder="搜索用户、视频或标题" aria-label="搜索行为日志"/></label><button v-for="fmt in ['csv','xlsx']" :key="fmt" class="btn" :disabled="pending||state.exporting||!data?.total||!selectedDataset?.version" @click="download('behaviors',fmt,query,scope())"><Download :size="15"/>{{fmt.toUpperCase()}}</button></div></div>
 <div class="list-controls">
   <label>排序
     <select v-model="sort" aria-label="行为排序">
       <option value="time">{{weekly?'周次':'曝光时间'}}</option>
       <option value="watch_time">观看时长</option><option value="duration">视频时长</option>
       <option value="watch_ratio">观看比例</option>
     </select>
   </label>
   <button class="text-btn" @click="direction=direction==='asc'?'desc':'asc'">
     <ArrowDown v-if="direction==='desc'" :size="15"/><ArrowUp v-else :size="15"/>
     {{direction==='desc'?'降序':'升序'}}
   </button>
   <button ref="columnTrigger" class="text-btn choose-columns" :aria-expanded="showColumns" @click="showColumns=!showColumns">
     <Columns3 :size="15"/>显示列
   </button>
 </div>
 <div class="list-controls visible-columns" v-if="showColumns" role="group" aria-label="选择显示列" @keydown.esc="closeColumns">
   <button class="text-btn" :disabled="columns.length===Object.keys(options).length" @click="columns=Object.keys(options)">全部显示</button>
   <label v-for="(label,key) in options" :key="key"><input type="checkbox" v-model="columns" :value="key"/>{{label}}</label>
   <small>只改变页面显示，导出保留所有字段。</small>
 </div>
 <DataState v-if="loading||error||!data" :loading="loading" :error="error" @retry="reload"/>
 <template v-else>
   <div class="table-scroll log-table" tabindex="0" aria-label="行为记录，可横向滚动">
    <table>
      <thead><tr>
        <th>视频 / 内容</th><th>匿名用户</th><th v-if="hasCategory">主分类</th>
        <th class="numeric">观看时长</th>
        <th v-if="columns.includes('duration')" class="numeric">视频时长</th>
        <th v-if="columns.includes('watch_ratio')">观看比例</th>
        <th v-if="columns.includes('feedback')">互动行为</th>
        <th v-if="columns.includes('time')">{{weekly?'周次':kuairand?'曝光时间 (UTC+8)':'曝光时间'}}</th>
      </tr></thead>
      <tbody>
        <tr v-for="row in data.items" :key="row.id">
          <td><button class="open-log" @click="detail=row" :aria-label="'查看行为详情 '+row.video_id">
            <span><strong :title="row.title">{{row.title||'视频 '+row.video_id}}</strong>
              <small>{{row.title?row.video_id:'查看行为详情'}}</small></span><ChevronRight :size="15"/>
          </button></td>
          <td class="id-text"><button class="text-btn profile-link" :data-return-key="'log-'+row.id" :aria-label="'查看用户画像 '+row.user_id"
            @click="navigateWorkspace('users',state.dataset,{profile:row.user_id})">{{ row.user_id }} <ChevronRight :size="13"/></button></td>
          <td v-if="hasCategory"><span class="pill quiet category-pill" :title="row.category">{{row.category||'未分类'}}</span></td>
          <td class="numeric">{{number(row.watch_time)}} s</td>
          <td v-if="columns.includes('duration')" class="numeric">{{row.duration==null?'未知':number(row.duration)+' s'}}</td>
          <td v-if="columns.includes('watch_ratio')">
            <div class="ratio-cell"><span>{{percent(row.watch_ratio)}}</span>
              <i v-if="row.watch_ratio!=null"><b :style="{width:Math.min(100,row.watch_ratio*100)+'%'}"/></i>
            </div>
          </td>
          <td v-if="columns.includes('feedback')">
            <div class="interaction-icons"><component v-for="feedback in feedbacks" :key="feedback.key" :is="feedback.icon"
              :size="15" :class="{activated:known(row,feedback)&&row[feedback.key]===true,unavailable:!known(row,feedback)}"
              :aria-label="feedbackLabel(row,feedback)" :title="feedbackLabel(row,feedback)"/></div>
          </td>
          <td class="date-text" v-if="columns.includes('time')">{{recordPeriod(row,selectedDataset)}}
            <small v-if="exposureLabel(row)" class="cell-subtitle">{{exposureLabel(row)}}</small>
          </td>
        </tr>
        <tr v-if="!data.items.length"><td :colspan="(hasCategory?4:3)+columns.length" class="table-empty">
          没有匹配记录。<button v-if="q" class="text-btn" @click="q=''">清空搜索</button><span v-else>请调整筛选条件。</span>
        </td></tr>
      </tbody>
    </table>
   </div>
   <Pagination v-model:page="page" :total="data.total"/>
 </template></section>
 <div v-if="detail" class="drawer-backdrop" @click.self="detail=null">
   <section class="drawer" role="dialog" aria-modal="true" aria-label="行为详情">
     <div class="drawer-heading">
       <div><span class="muted">{{selectedDataset?.name}} · 行为详情</span><h2>{{detail.title||'视频 '+detail.video_id}}</h2></div>
       <button class="icon-btn" aria-label="关闭详情" @click="detail=null"><X :size="18"/></button>
     </div>
     <dl class="definition-list">
       <div><dt>视频 ID</dt><dd>{{detail.video_id}}</dd></div>
       <div><dt>用户 ID</dt><dd>{{detail.user_id}}</dd></div>
       <div><dt>{{weekly?'周次':'曝光时间'}}</dt><dd>{{recordPeriod(detail,selectedDataset)}} {{exposureLabel(detail)}}</dd></div>
       <div><dt>观看 / 视频时长</dt><dd>{{number(detail.watch_time)}} s / {{detail.duration==null?'未知':number(detail.duration)+' s'}}</dd></div>
       <div><dt>观看比例</dt><dd>{{percent(detail.watch_ratio)}}</dd></div>
       <div v-if="hasCategory"><dt>主分类</dt><dd>{{detail.category||'未分类'}}</dd></div>
     </dl>
     <h4>互动记录</h4>
     <div class="actions wrap"><span v-for="f in feedbacks" :key="f.key" :class="['pill',known(detail,f)&&detail[f.key]?'teal':'quiet']">{{feedbackLabel(detail,f)}}</span></div>
     <p v-if="detail.opened_comments!=null">打开评论区 {{flagText(detail.opened_comments)}}</p>
     <p v-if="detail.clicked_author!=null">点击作者主页 {{flagText(detail.clicked_author)}}</p>
     <template v-if="detail.category_paths?.length">
       <h4>分类路径</h4>
       <ul class="category-path-list"><li v-for="(path,index) in detail.category_paths" :key="index">
         <template v-if="kuairand"><span>{{path.category_level}} 级 · {{path.category_name}}</span><small>置信度 {{percent(path.prediction_probability)}}</small></template>
         <template v-else><span>层级 {{path.category_level}} · 类目 {{path.category_id}}</span><small>父类 {{path.parent_id}} / 根类 {{path.root_id}}</small></template>
       </li></ul>
     </template>
     <h4>数据来源</h4><p v-if="recordSource(detail)">{{recordSource(detail)}}</p><code>{{selectedDataset?.version}}</code>
   </section>
 </div>
 <div class="note-box"><SlidersHorizontal :size="16"/><span>观看比例进度条最高展示 100%，数值保留重播比例；观看秒数保留可能的重播行为。字段缺失的互动不会被当作真实的否定行为推断。<template v-if="kuairand"> 时长未知的记录保留观看与互动，观看比例留空。</template><template v-if="weekly && selectedDataset?.capabilities?.official_splits"> 官方周次与零基文件行号用于追溯来源，不能当作精确曝光时间；打开评论区、点击作者分别保留，不计作评论或视频点击。</template><template v-else-if="weekly"> 兼容上传使用文件提供的周次，无法核验官方划分或周内顺序。</template></span></div>
 </template>
</template>

<style scoped>
.list-controls,.list-controls label {display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.list-controls {padding:8px var(--panel-pad);font-size:13px;color:var(--muted);border-top:1px solid var(--border)}
.list-controls label {gap:6px}
.list-controls select {color:var(--text);background:var(--surface);border:1px solid var(--border);border-radius:7px;padding:7px}
.choose-columns {margin-left:auto;min-height:32px}
.visible-columns {background:var(--accent-soft)}
.visible-columns label {color:var(--text);cursor:pointer;min-height:30px}
.visible-columns input {accent-color:var(--accent)}
.visible-columns small {margin-left:auto;font-size:12px}
.visible-columns button:disabled {color:var(--muted);cursor:default}
.log-table tbody td {padding-block:12px}
.log-table .open-log strong {color:var(--text)}
.log-table .open-log:hover strong {color:var(--accent)}
.open-log {border:0;background:transparent;display:flex;align-items:center;justify-content:space-between;gap:6px;
 width:100%;padding:0;text-align:left;color:var(--accent)}
.open-log strong,.open-log small {display:block;max-width:clamp(120px,13vw,230px);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.open-log strong {font-size:13px;font-weight:550}
.open-log small {margin-top:4px;color:var(--muted)}
.open-log:hover strong {text-decoration:underline}
.log-table .ratio-cell b {background:var(--chart-1)}
@media(max-width:650px){.list-controls{padding:10px 12px;gap:8px}}
</style>
