<script setup>
import { useSearch } from '../composables/useSearch'
import { ref,computed,watch,onBeforeUnmount } from 'vue'
import { Search, ChevronRight, UsersRound, X, Heart, Sparkles, LoaderCircle } from 'lucide-vue-next'
import { state,params,notify,selectedDataset,navigateWorkspace } from '../store'
import { request,queryString,number,percent } from '../api'
import { evaluationAvailability,exposureLabel,EXPOSURE_LABELS,KUAIRAND_DATASET,recordPeriod,recordSource } from '../quality'
import DataState from '../components/DataState.vue'
import ProfileInsights from '../components/ProfileInsights.vue'
import ResearchTabs from '../components/research/ResearchTabs.vue'
import Chart from '../components/Chart.vue'
import Pagination from '../components/Pagination.vue'
import { useDialogFocus } from '../components/dialog'
const emit=defineEmits(['segment'])
const {page,q,data,loading,error,reload} = useSearch('/users')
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
const visibleDistribution=computed(()=>kuairand.value && !showAllCategories.value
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
const segmentOption=computed(()=>({tooltip:{trigger:'item',renderMode:'richText'},series:[{type:'pie',radius:['63%','84%'],center:['50%','50%'],avoidLabelOverlap:true,label:{show:false},data:data.value?.segments||[],itemStyle:{borderWidth:4,borderColor:state.dark?'#1c253d':'#fff',borderRadius:5}}]}))
async function open(user){section.value='history';historyLimit.value=10;showAllCategories.value=false;const token=++detailToken,dataset=state.dataset;recommendToken++;recommendLoading.value=false;detailLoading.value=true;detail.value=null;recommendations.value=null;try{const result=await request(`/user-profile?${queryString(params({user_id:user.user_id}))}`);if(token===detailToken&&dataset===state.dataset)detail.value=result}catch(e){if(token===detailToken){state.profile="";notify(e.message,true)}}finally{if(token===detailToken)detailLoading.value=false}}
async function recommend(){if(!detail.value||!evaluation.value.supported||recommendLoading.value)return;const token=++recommendToken,dataset=state.dataset,user=detail.value.user_id;recommendLoading.value=true;try{const result=await request(`/recommendations?${queryString({dataset_id:dataset,user_id:user,top_k:6})}`);if(token===recommendToken&&dataset===state.dataset&&user===detail.value?.user_id)recommendations.value=result}catch(e){if(token===recommendToken)notify(e.message)}finally{if(token===recommendToken)recommendLoading.value=false}}
</script>
<template>
 <DataState v-if="error||!data" :loading="loading" :error="error" @retry="reload"/>
 <template v-else><section class="panel user-segments"><div><span class="metric-icon purple"><UsersRound :size="22"/></span><h2 v-if="loading">正在匹配用户…</h2><h2 v-else>{{number(data.total)}} <span class="user-count-label">位匿名用户</span></h2><p>分群结合当前样本的观看深度与频次，<br>不等同于平台完整用户画像。</p></div><Chart v-if="data.total&&!loading" :option="segmentOption" :height="180" label="当前样本的用户活跃度分群"/><div v-else class="inline-empty">{{loading?'读取分群中…':'没有匹配的用户'}}</div><div v-if="!loading" class="segment-legend"><div v-for="(segment,index) in data.segments" :key="segment.name"><span><i :style="{background:['var(--chart-1)','var(--chart-2)','var(--chart-3)','var(--chart-4)'][index%4]}"></i>{{segment.name}}</span><button class="text-btn" :aria-label="'创建群体 '+segment.name" @click="emit('segment',segment.name)">{{number(segment.value)}} <small>人 · {{percent(segment.value/data.total)}}</small><ChevronRight :size="14"/></button></div></div></section><section class="panel"><div class="panel-heading table-heading"><div><h2>匿名用户列表</h2><p>{{evaluation.supported?'查看已观测内容、观看轨迹与离线推荐':'查看已观测交互与观看记录'}}</p></div><label class="search-input"><Search :size="16"/><input v-model="q" maxlength="150" placeholder="搜索匿名用户 ID" aria-label="搜索用户"/></label></div><DataState v-if="loading" :loading="true"/><div v-else class="table-scroll"><table><thead><tr><th>匿名用户</th><th>活跃度分群</th><th class="numeric">交互量</th><th class="numeric">平均观看</th><th class="numeric">近似完播率</th><th class="numeric">点赞率</th><th v-if="hasCategory">主要已观测内容</th><th></th></tr></thead><tbody><tr v-for="user in data.items" :key="user.user_id"><td><span class="user-id"><span class="user-avatar">{{String(user.user_id).slice(-2)}}</span>{{user.user_id}}</span></td><td><span class="pill purple">{{user.segment}}</span></td><td class="numeric">{{number(user.views)}}</td><td class="numeric">{{number(user.avg_watch_time)}} s</td><td class="numeric">{{percent(user.completion_rate)}}</td><td class="numeric">{{percent(user.like_rate)}}</td><td v-if="hasCategory">{{user.top_category||'未分类'}}</td><td><button class="text-btn" @click="navigateWorkspace('users',state.dataset,{profile:user.user_id})">查看画像 <ChevronRight :size="14"/></button></td></tr><tr v-if="!data.items.length"><td class="table-empty" :colspan="hasCategory?8:7">未找到符合条件的用户。</td></tr></tbody></table></div><Pagination v-model:page="page" :total="data.total"/></section></template>
 <div v-if="detail || detailLoading" class="drawer-backdrop" @click.self="closeDetail">
   <section class="drawer wide-drawer" role="dialog" aria-modal="true" aria-label="用户画像">
     <div class="drawer-heading">
       <div><span class="muted">匿名用户画像</span><h2>{{ detail?.user_id || '读取中…' }}</h2><span v-if="kuairand && state.exposurePolicy" class="pill quiet">{{ EXPOSURE_LABELS[state.exposurePolicy] }}</span></div>
       <button class="icon-btn" @click="closeDetail" aria-label="关闭用户画像"><X :size="20"/></button>
     </div>
     <div v-if="detailLoading" class="inline-loading"><LoaderCircle class="spinning" :size="20"/>正在读取用户轨迹</div>
     <template v-if="detail">
       <div class="profile-stats">
         <div><strong>{{ number(detail.views) }}</strong><span>观看交互</span></div>
         <div><strong>{{ number(detail.avg_watch_time) }}s</strong><span>平均观看</span></div>
         <div><strong>{{ percent(detail.completion_rate) }}</strong><span>近似完播率</span></div>
       </div>
       <ResearchTabs v-model="section" :items="[['history','观看轨迹'],['analysis','兴趣与相似用户']]" label="画像分区"/>
       <ProfileInsights v-if="section==='analysis'" :user-id="detail.user_id" @open="open"/>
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
         <button v-if="kuairand && profileDistribution.length>categoryPreviewSize" class="text-btn" :aria-expanded="showAllCategories" @click="showAllCategories=!showAllCategories">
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
</style>

<style scoped>
.user-count-label{white-space:nowrap}
@media(max-width:520px){
  .user-segments .user-count-label{display:block;font-size:14px;color:var(--muted);font-weight:500}
  .user-segments p br{display:none}
}
</style>
