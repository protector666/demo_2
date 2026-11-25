<script setup>
import { computed } from 'vue'
import { UserPlus, Bookmark, ThumbsDown } from 'lucide-vue-next'
import { useQuery,state,selectedDataset } from '../store'
import { number,percent } from '../api'
const {data,loading,error}=useQuery('/actions')
const additions={followed:{icon:UserPlus,capability:'follow',tone:'blue'},collected:{icon:Bookmark,capability:'collect',tone:'purple'},disliked:{icon:ThumbsDown,capability:'dislike',tone:'amber'}}
const rows=computed(()=>data.value?.actions?.filter(action=>additions[action.key])||[])
function feedbackRate(rate){if(rate==null)return '—';if(rate>0&&rate<0.001)return rate*100<0.001?'<0.001%':`${(rate*100).toFixed(3)}%`;return percent(rate)}
function explain(action){state.metric={key:`${action.key}_rate`,name:`${action.label}率`,label:`${action.label}率`,formula:'已知标签中的正例事件数 / 标签已知事件数',description:`正例 ${number(action.positive)}；已知 ${number(action.known)}；未知 ${number(action.unknown)}。未知标签不按否定行为计算。`,numerator:action.positive,denominator:action.known,required_fields:[action.key]}}
</script>
<template>
  <div v-if="!loading&&!error&&rows.length" class="action-summary" aria-label="扩展行为反馈"><button v-for="action in rows" :key="action.key" class="action-stat" @click="explain(action)"><span :class="['metric-icon',additions[action.key].tone]"><component :is="additions[action.key].icon" :size="19"/></span><div><h3>{{action.label}}率</h3><strong>{{feedbackRate(action.rate)}}</strong><small>{{number(action.positive)}} 正例 / {{number(action.known)}} 已知</small><span v-if="action.unknown" class="feedback-known">{{number(action.unknown)}} 条标签未知</span><span v-else-if="!selectedDataset?.capabilities?.[additions[action.key].capability]" class="feedback-known">字段不可用</span></div></button></div>
</template>
