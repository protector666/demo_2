<script setup>
import { useSearch } from '../composables/useSearch'
import { ref,computed,watch,onBeforeUnmount } from 'vue'
import { Search, ChevronRight, ChevronLeft, X, Heart, Sparkles, LoaderCircle } from 'lucide-vue-next'
import { state,params,notify,selectedDataset,navigateWorkspace } from '../store'
import { request,queryString,number,percent } from '../api'
import { evaluationAvailability,exposureLabel,EXPOSURE_LABELS,KUAIRAND_DATASET,recordPeriod,recordSource } from '../quality'
import DataState from '../components/DataState.vue'
import ProfileInsights from '../components/ProfileInsights.vue'
import ResearchTabs from '../components/research/ResearchTabs.vue'
import AudienceSummary from '../components/AudienceSummary.vue'
import { segmentStyle } from '../cohorts'
import Pagination from '../components/Pagination.vue'
import { useDialogFocus } from '../components/dialog'
const emit=defineEmits(['segment'])
const {page,q,query,data,loading,error,reload} = useSearch('/users')
const detail=ref(null),detailLoading=ref(false),recommendations=ref(null),recommendLoading=ref(false);let detailToken=0,recommendToken=0
const hasCategory=computed(()=>!!selectedDataset.value?.capabilities?.category)
const weekly=computed(()=>selectedDataset.value?.time_granularity==='week')
const kuairand=computed(()=>state.dataset===KUAIRAND_DATASET)
const profileFeedback={followed:'已关注',commented:'已评论',shared:'已转发',disliked:'负反馈'}
const showAllCategories=ref(false)
const historyLimit = ref(10), section=ref('history')
const visibleRecords = computed(()=>detail.value?.history?.slice(0,historyLimit.value)||[])
const categoryPreviewSize=6
const profileDistribution=computed(()=>{
  if (hasCategory.value) return detail.value?.categories || []
  return detail.value?.duration_bands || []
})
const visibleDistribution=computed(()=>hasCategory.value && !showAllCategories.value
  ? profileDistribution.value.slice(0,categoryPreviewSize)
  : profileDistribution.value)
const distributionMax=computed(()=>weekly.value
  ? Math.max(detail.value?.views || 0, 1)
  : Math.max(...profileDistribution.value.map(row=>row.value), 1))
const evaluation=computed(()=>evaluationAvailability(selectedDataset.value))
function clearDetail(){historyLimit.value=10;detailToken++;recommendToken++;detail.value=null;recommendations.value=null;detailLoading.value=false;recommendLoading.value=false;showAllCategories.value=false}
function closeDetail(){state.profile='';clearDetail()}
useDialogFocus(() => !!detail.value||detailLoading.value, closeDetail)
onBeforeUnmount(clearDetail)
watch(()=>[state.profile,JSON.stringify(params()),state.revision],()=>{
  clearDetail()
  if (state.page==='users' && state.profile) open({user_id:state.profile})
},{immediate:true})
const currentIndex = computed(()=>data.value?.items.findIndex(user=>user.user_id===state.profile) ?? -1)
function viewProfile(user) {
  if (user) navigateWorkspace('users',state.dataset,{profile:user.user_id})
}
async function open(user){section.value='history';historyLimit.value=10;showAllCategories.value=false;const token=++detailToken,dataset=state.dataset;recommendToken++;recommendLoading.value=false;detailLoading.value=true;detail.value=null;recommendations.value=null;try{const result=await request(`/user-profile?${queryString(params({user_id:user.user_id}))}`);if(token===detailToken&&dataset===state.dataset)detail.value=result}catch(e){if(token===detailToken){state.profile="";notify(e.message,true)}}finally{if(token===detailToken)detailLoading.value=false}}
async function recommend(){if(!detail.value||!evaluation.value.supported||recommendLoading.value)return;const token=++recommendToken,dataset=state.dataset,user=detail.value.user_id;recommendLoading.value=true;try{const result=await request(`/recommendations?${queryString({dataset_id:dataset,user_id:user,top_k:6})}`);if(token===recommendToken&&dataset===state.dataset&&user===detail.value?.user_id)recommendations.value=result}catch(e){if(token===recommendToken)notify(e.message)}finally{if(token===recommendToken)recommendLoading.value=false}}
</script>
<template>
 <DataState v-if="error||!data" :loading="loading" :error="error" @retry="reload"/>
 <template v-else>
   <AudienceSummary :total="data.total" :segments="data.segments" :loading="loading"
     :search="query" @segment="emit('segment',$event)"/>
   <section class="panel people">
     <div class="panel-heading table-heading">
       <div><h2>匿名用户列表</h2><p>按交互量从高到低排列，{{evaluation.supported?'可查看观看轨迹与离线推荐':'可查看已观测交互与观看记录'}}</p></div>
       <label class="search-input"><Search :size="16"/><input v-model="q" type="search" maxlength="150" placeholder="搜索匿名用户 ID" aria-label="搜索用户"/></label>
     </div>
     <DataState v-if="loading" :loading="true"/>
     <div v-else class="table-scroll" tabindex="0" role="region" aria-label="匿名用户列表">
       <table>
         <thead><tr>
           <th>匿名用户</th><th>活跃度分群</th><th class="numeric" aria-sort="descending">交互量</th>
           <th class="numeric">平均观看</th><th class="numeric">近似完播率</th><th class="numeric">点赞率</th>
           <th v-if="hasCategory">主要已观测内容</th><th>操作</th>
         </tr></thead>
         <tbody>
           <tr v-for="user in data.items" :key="user.user_id">
             <td><span class="user-id"><span class="user-avatar" aria-hidden="true">{{String(user.user_id).slice(-2)}}</span>{{user.user_id}}</span></td>
             <td><span class="group-name"><i :style="{background:segmentStyle(user.segment).color}"/>{{user.segment}}</span></td>
             <td class="numeric"><b>{{number(user.views)}}</b></td>
             <td class="numeric">{{user.avg_watch_time==null?'—':number(user.avg_watch_time)+' s'}}</td>
             <td class="numeric"><span class="completion-value">
               <span v-if="user.completion_rate!=null" class="meter" aria-hidden="true"><i :style="{width:user.completion_rate*100+'%'}"/></span>
               {{percent(user.completion_rate)}}
             </span></td>
             <td class="numeric">{{percent(user.like_rate)}}</td>
             <td v-if="hasCategory">{{user.top_category||'未分类'}}</td>
             <td><button class="text-btn" @click="viewProfile(user)">查看画像 <ChevronRight :size="14"/></button></td>
           </tr>
           <tr v-if="!data.items.length">
             <td class="table-empty" :colspan="hasCategory?8:7">未找到符合条件的用户。
               <button v-if="q" class="text-btn" @click="q=''">清空搜索</button>
             </td>
           </tr>
         </tbody>
       </table>
     </div>
     <Pagination v-model:page="page" :total="data.total"/>
   </section>
 </template>
 <div v-if="detail || detailLoading" class="drawer-backdrop" @click.self="closeDetail">
   <section class="drawer wide-drawer profile-drawer" role="dialog" aria-modal="true" aria-label="用户画像">
     <div class="drawer-heading">
       <div class="identity" aria-live="polite"><span class="muted">匿名用户画像</span><h2>{{ detail?.user_id || state.profile }}</h2><span v-if="kuairand && state.exposurePolicy" class="pill quiet">{{ EXPOSURE_LABELS[state.exposurePolicy] }}</span></div>
       <template v-if="currentIndex>=0">
         <button class="icon-btn" :disabled="currentIndex===0" aria-label="上一位用户" @click="viewProfile(data.items[currentIndex-1])"><ChevronLeft :size="17"/></button>
         <span class="muted">本页 {{currentIndex+1}} / {{data.items.length}}</span>
         <button class="icon-btn" :disabled="currentIndex===data.items.length-1" aria-label="下一位用户" @click="viewProfile(data.items[currentIndex+1])"><ChevronRight :size="17"/></button>
       </template>
       <button class="icon-btn" @click="closeDetail" aria-label="关闭用户画像"><X :size="20"/></button>
     </div>
     <div v-if="detailLoading" class="inline-loading" role="status"><LoaderCircle class="spinning" :size="20"/>正在读取用户轨迹</div>
     <template v-if="detail">
       <div class="profile-stats">
         <div><strong>{{ number(detail.views) }}</strong><span>观看交互</span></div>
         <div><strong>{{ number(detail.avg_watch_time) }}s</strong><span>平均观看</span></div>
         <div><strong>{{ percent(detail.completion_rate) }}</strong><span>近似完播率</span></div>
       </div>
       <ResearchTabs v-model="section" :items="[['history','观看轨迹'],['analysis','兴趣与相似用户']]" label="画像分区"/>
       <ProfileInsights v-if="section==='analysis'" :user-id="detail.user_id" @open="viewProfile"/>
       <template v-else>
       <template v-if="hasCategory || profileDistribution.length">
         <h4>{{ hasCategory ? '已观测内容分布' : '所看视频时长分布' }}</h4>
         <p v-if="kuairand" class="field-help">按已观测记录的一级分类统计，分类来自快手发布的模型预测。</p>
         <p v-if="!hasCategory" class="field-help">按当前筛选的 {{ number(detail.views) }} 条观看记录统计视频原始时长，条形表示各组占比。VK-LSVD 未发布视频标题与内容分类。</p>
         <div class="interest-list profile-distribution">
           <div v-for="group in visibleDistribution" :key="group.name">
             <span>{{ group.name }}</span>
             <div aria-hidden="true"><i :style="{width:`${group.value / distributionMax * 100}%`}"></i></div>
             <strong>{{ number(group.value) }}</strong>
           </div>
         </div>
         <button v-if="hasCategory && profileDistribution.length>categoryPreviewSize" class="text-btn" :aria-expanded="showAllCategories" @click="showAllCategories=!showAllCategories">
           {{ showAllCategories ? '收起其余类别' : `展开其余 ${profileDistribution.length-categoryPreviewSize} 类` }}
         </button>
       </template>
       <p v-else class="field-help">当前数据未提供可用于画像的内容分类。</p>
       <h4>{{ weekly ? '已观测观看记录' : '近期观看轨迹' }}</h4>
       <p v-if="weekly" class="field-help">按周次从新到旧展示，周内没有精确曝光时间。</p>
       <div class="history-list">
         <article v-for="(row,index) in visibleRecords" :key="row.id || index">
           <span class="history-dot" aria-hidden="true"></span>
           <div class="profile-record">
             <strong>{{ row.title || `视频 ${row.video_id}` }}</strong>
             <p><template v-if="hasCategory">{{ kuairand && row.category_paths?.length ? row.category_paths.map(node=>node.category_name).join(' / ') : row.category }} · </template>观看 {{ number(row.watch_time) }}s / {{ row.duration==null ? '时长未知' : `${number(row.duration)}s` }}</p>
             <div class="profile-record-meta">
               <small>{{ recordPeriod(row, selectedDataset) }}</small>
               <small v-if="exposureLabel(row)" class="pill quiet">{{ exposureLabel(row) }}</small>
               <small v-if="weekly && row.author_id" class="pill quiet">作者 ID {{ row.author_id }}</small>
               <template v-if="kuairand">
                 <small v-for="(label,key) in profileFeedback" v-show="row[key] && row.known_fields?.[key]" :key="key" class="pill teal">{{ label }}</small>
               </template>
             </div>
             <small v-if="recordSource(row)" class="cell-subtitle">{{ recordSource(row) }}</small>
           </div>
           <Heart v-if="row.liked&&row.known_fields?.liked!==false" :size="15" class="rose-text" aria-label="已点赞"/>
         </article>
       </div>
       <div class="timeline-actions">
         <span>已显示 {{visibleRecords.length}} / {{detail.history?.length}} 条近期记录</span>
         <button class="text-btn" v-if="historyLimit<detail.history?.length" @click="historyLimit+=10">加载更多记录</button>
         <button class="text-btn" v-else-if="historyLimit>10" @click="historyLimit=10">收起记录</button>
       </div>
       </template>
       <button v-if="!kuairand" class="btn primary full-width" :disabled="recommendLoading || !evaluation.supported" @click="recommend"><Sparkles :size="16"/>{{ recommendLoading ? '正在生成推荐…' : '生成离线推荐' }}</button>
       <p v-if="!evaluation.supported && !kuairand" class="field-help">{{ evaluation.reason }}</p>
       <div v-if="recommendations" class="recommendations">
         <h4>{{ recommendations.algorithm }} · 候选视频</h4>
         <p class="muted">推荐使用当前版本完整训练段，过滤训练段已看视频，不受页面日期、分类和阈值筛选影响。</p>
         <article v-for="item in recommendations.items" :key="item.video_id">
           <strong>{{ item.title || `视频 ${item.video_id}` }}</strong>
           <span v-if="hasCategory" class="pill quiet">{{ item.category }}</span><p>{{ item.reason }}</p>
         </article>
         <p v-if="!recommendations.items?.length" class="inline-empty">当前用户没有足够的训练历史或可用候选视频。</p>
       </div>
     </template>
   </section>
 </div>
</template>

<style scoped>
.profile-distribution > div {
  display: grid;
  grid-template-columns: minmax(90px, auto) minmax(0, 1fr) minmax(36px, auto);
}
.profile-distribution > div > :is(span, strong) {width:auto}
.profile-distribution i {background:var(--accent)}
.profile-record {min-width:0;overflow-wrap:anywhere}
.profile-record-meta {display:flex;align-items:center;gap:6px 10px;flex-wrap:wrap}
.profile-record .cell-subtitle {display:block;margin-top:4px;white-space:normal;overflow-wrap:anywhere}
.timeline-actions {display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;margin:8px 0 22px;color:var(--muted);font-size:13px}
.history-list article {position:relative}
.history-list article:not(:last-child):before {content:"";position:absolute;left:4px;top:23px;bottom:-12px;width:1px;background:var(--border)}

.people .group-name,.people .completion-value {display:inline-flex;align-items:center;gap:8px}
.group-name i {width:8px;height:8px;border-radius:50%}
.people .user-avatar {color:var(--accent);background:var(--accent-soft);border-radius:8px}
.meter,.meter i {display:block;height:5px;border-radius:4px;background:var(--border)}
.meter {width:52px}
.meter i {background:var(--chart-2)}
.profile-drawer .identity {margin-right:auto}
.profile-drawer .drawer-heading {flex-wrap:wrap;font-size:13px}
.profile-drawer .profile-stats {background:var(--subtle);border-radius:10px;margin:0 0 16px}
.profile-drawer .profile-stats strong {font-size:23px;color:var(--text)}
.profile-drawer .interest-list i {background:var(--chart-1)}
@media(max-width:1310px){.people :is(td,th) {padding-inline:10px}.meter {display:none}}
</style>
