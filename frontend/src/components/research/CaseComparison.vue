<script setup>
import { computed, ref, watch } from 'vue'
import { ChevronLeft, ChevronRight, Search, X } from 'lucide-vue-next'
import { number, percent, shortDate } from '../../api'
import { rankingPercent } from '../../experiments'
import { axes, caseReason, experimentTitle } from '../../diagnostics'
import { accuracyNames } from '../../strategy'
import { useDiagnosis } from '../../composables/useDiagnosis'
import DataState from '../DataState.vue'

const props = defineProps({query:Object, data:Object, models:Array, focus:Object})
const emit = defineEmits(['clear','back'])
const draft = ref(''), q = ref(''), page = ref(1), outcome = ref(props.focus?.outcome || 'all')
const metric = computed(() => props.focus?.metric || 'ndcg')
const body = computed(() => ({...props.query,focus:{...props.focus, metric:metric.value, q:q.value, page:page.value, outcome:outcome.value}}))
const { data:results, loading, error, reload } = useDiagnosis(body)
const display = ref('all')
const lists = computed(() => item.value?.lists.map(list => list.entries
  .map((entry,index) => ({...entry, position:index+1}))
  .filter(row => display.value==='all' || (display.value==='hits' && row.hit)
    || (display.value==='shared' && row.other_rank) || (display.value==='unique' && !row.other_rank))))
const item = computed(() => results.value?.item)
const group = computed(() => props.focus?.axis && props.data.groups[props.focus.axis][props.focus.group])
function search() {
  q.value = draft.value.trim()
  page.value = 1
}
function reset() {
  display.value = 'all'
  draft.value = ''
  outcome.value = 'all'
  search()
}
watch(() => props.focus, reset)
</script>

<template>
  <section class="panel case-finder">
    <div class="dx-heading">
      <h2>同一用户的测试榜单</h2>
      <button class="text-btn" @click="emit('back')">返回{{group?'群体分析':'效果诊断'}}</button>
    </div>
    <form @submit.prevent="search">
      <button type="button" v-if="group" class="clear-group" @click="emit('clear')">{{axes[focus.axis][0]}} · {{group.label}} <X :size="13"/></button>
      <select v-model="outcome" aria-label="命中情况" @change="page=1">
        <option value="all">全部用户</option>
        <option value="hit">至少一组命中</option>
        <option value="miss">均未命中</option>
        <option v-if="models.length===2" value="different">仅一组命中</option>
        <template v-if="models.length===2">
          <option value="gain">{{accuracyNames[metric]}} 提高</option>
          <option value="loss">{{accuracyNames[metric]}} 下降</option>
          <option value="tie">{{accuracyNames[metric]}} 持平</option>
          <option value="gap_b">B 有排序缺口</option>
        </template>
        <option value="gap_a">A 有排序缺口</option>
      </select>
      <input type="search" aria-label="查找用户编号" v-model="draft" maxlength="150" placeholder="输入用户编号" @search="search"/>
      <button class="btn" type="submit"><Search :size="14"/>查找</button>
      <div v-if="results?.total" class="case-pager">
        <button type="button" class="icon-btn" :disabled="page===1" aria-label="上一位用户" @click="page--"><ChevronLeft :size="16"/></button>
        {{number(page)}} / {{number(results.total)}}
        <button type="button" class="icon-btn" :disabled="page>=results.total" aria-label="下一位用户" @click="page++"><ChevronRight :size="16"/></button>
      </div>
    </form>
    <DataState v-if="loading||error" :loading="loading" :error="error" @retry="reload"/>
    <div v-else-if="!item" class="dx-empty" role="status">没有匹配的用户。<button class="text-btn" @click="reset">清除搜索和命中条件</button></div>
    <template v-else>
      <div class="case-user" aria-live="polite">
        <h3>用户 #{{item.user_id}}</h3>
        <span>活跃 {{number(item.profile.days)}} 天</span>
        <span>看过 {{number(item.profile.items)}} 个视频</span>
        <span v-if="item.profile.known">偏好 {{item.profile.leading}} · {{percent(item.profile.share)}}（{{number(item.profile.known)}} 条已知分类相关记录）</span>
        <span v-else>训练期主分类未知</span>
      </div>
      <div class="target-tags">
        <strong>合格目标 {{number(item.targets.length)}}</strong>
        <span v-for="target in item.targets" :key="target.video_id" :class="{matched:target.ranks.some(Boolean)}">
          #{{target.video_id}}<b v-for="(rank,i) in target.ranks" :key="i">{{rank?(i?'B':'A')+' 第'+rank+'位':''}}</b>
        </span>
      </div>
      <details class="flow-audit" :key="'target'+item.user_id">
        <summary>核对目标视频与榜单名次</summary>
        <div v-for="target in item.targets" :key="target.video_id">
          <span>#{{target.video_id}} · {{target.category||'分类未知'}} · {{target.duration==null?'时长未知':number(target.duration)+' 秒'}} · 训练相关 {{number(target.positive_events)}} 次</span>
          <b>{{target.ranks.map((rank,i)=>(i?'B ':'A ')+(rank?'第'+rank+'位':'未命中')).join(' / ')}}</b>
        </div>
      </details>
      <details class="flow-audit" :key="item.user_id">
        <summary>查看训练期最近 {{item.profile.recent.length}} 条相关行为</summary>
        <div v-for="(event,i) in item.profile.recent" :key="i"><span>{{shortDate(event.time*1000)}}</span><b>#{{event.video_id}} · {{event.category||'分类未知'}}</b></div>
      </details>
    </template>
  </section>
  <template v-if="item">
    <div class="list-toolbar">
      <h3>推荐明细 · Top {{data.top_k}}</h3>
      <select aria-label="筛选榜单" v-model="display">
        <option value="all">全部名次</option><option value="hits">只看命中</option>
        <option v-if="models.length===2" value="shared">共同推荐</option>
        <option v-if="models.length===2" value="unique">各自独有</option>
      </select>
    </div>
    <div class="rank-pair" :class="{solo:models.length===1}">
      <section v-for="(list,i) in item.lists" :key="models[i].id" class="panel case-ranking">
        <h3><b :class="['model-key',{'key-b':i}]">{{i?'B':'A'}}</b>{{experimentTitle(models[i])}}</h3>
        <p>命中 {{list.hit_count}} / {{item.targets.length}} · 排序缺口 {{list.ranking_gap}} · Precision {{rankingPercent(list.precision)}} · Recall {{rankingPercent(list.recall)}} · NDCG {{rankingPercent(list.ndcg)}}</p>
        <p v-if="!lists[i].length" class="dx-empty">榜单中没有符合条件的视频</p>
        <ol v-else>
          <li v-for="entry in lists[i]" :key="entry.video_id" :class="{matched:entry.hit}">
            <b>{{entry.position}}</b>
            <div>
              <strong>#{{entry.video_id}}</strong>
              <span v-if="entry.hit" class="match-tag">命中</span>
              <span v-if="entry.other_rank" class="common-tag">共同推荐 · {{i?'A':'B'}} 第 {{entry.other_rank}} 位</span>
              <p>{{entry.category||'分类未知'}} · {{entry.duration==null?'时长未知':number(entry.duration)+' 秒'}} · 训练相关 {{number(entry.positive_events)}} 次</p>
              <small>{{caseReason(entry.reason)}}</small>
            </div>
          </li>
        </ol>
      </section>
    </div>
    <p class="case-note">榜单取自已校验的测试凭证。分类与时长来自训练期最后一次记录。热度按训练期相关事件计数。ItemKNN 仅在复算榜单完全一致时显示相似来源或热度补位。BPR-MF 复算成功后显示用户与视频向量内积及视频偏置，总分仅用于模型内排序。其他模型展示排序规则。</p>
  </template>
</template>
