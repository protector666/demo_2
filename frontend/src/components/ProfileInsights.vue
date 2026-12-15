<script setup>
import { computed } from 'vue'
import { ArrowUpRight, UsersRound } from 'lucide-vue-next'
import { useQuery } from '../store'
import { number, percent } from '../api'
import DataState from './DataState.vue'

const props=defineProps({userId:{type:String,required:true}})
defineEmits(['open'])
const {data,loading,error,reload}=useQuery('/profile-insights',()=>({user_id:props.userId}))
const group=computed(()=>data.value?.peers)
</script>
<template>
  <DataState v-if="loading||error||!data" :loading="loading" :error="error" @retry="reload"/>
  <section v-else class="profile-pulse">
    <h4>活跃与互动</h4>
    <p>{{data.first}} 至 {{data.last}} · 活跃 {{number(data.active)}} {{data.weekly?'周':'天'}}
      <template v-if="data.peak"> · {{data.peak.hour}} 时最活跃（UTC+8，{{number(data.peak.count)}} 条）</template>
      <template v-else> · 没有小时级信息</template>
    </p>
    <div class="feedback" v-for="v in [{...data.effective,name:'有效观看'},...data.feedback]" :key="v.name">
      <span>{{v.name}}</span><div class="track"><i :style="{width:v.rate*100+'%'}"/></div>
      <small>{{number(v.count)}} / {{number(v.base)}}</small><strong>{{percent(v.rate)}}</strong>
    </div>
    <p>有效观看按超过 3 秒的记录计算，互动只展示有已知标记的项目，分母为各自已知行数。</p>
    <h4>{{data.has_category?'内容兴趣变化':'所看视频时长变化'}}</h4>
    <div v-if="data.changes.length" class="windows">
      <div v-for="(period,i) in data.changes" :key="period.first">
        <b>{{i?'后段':'前段'}} · {{number(period.rows)}} 条</b>
        <p>{{period.first}} — {{period.last}}</p>
        <div class="pair" v-for="v in period.top" :key="v.name">
          <span>{{v.name}}</span><strong>{{percent(v.rate)}}</strong>
        </div>
      </div>
    </div>
    <p v-else>只有一个观测周期，暂时无法比较前后变化。</p>
    <p v-if="data.changes.length">按首末观测{{data.weekly?'周':'日'}}的中点分段，列出各段观测占比最高的三组。内容供给也会影响占比。</p>
    <h4><UsersRound :size="16"/> 行为聚类与相似用户</h4>
    <p v-if="group.reason" class="cluster">{{group.reason}}</p>
    <template v-else>
      <div class="cluster">
        <b>所在群组 {{number(group.members)}} 人</b> · 共 {{number(group.eligible)}} 人，{{group.clusters}} 组
        <p>组内人均 {{number(group.avg_views)}} 条，个人有效观看率均值 {{percent(group.avg_effective)}}。</p>
      </div>
      <details>
        <summary>查看分群与距离口径</summary>
        <p>同一筛选中至少有 3 条观测的用户参与 K-means 聚类，最多 3 组。用观测数、活跃周期数（两项取对数）、有效观看率、完播率、点赞率和非首次视频观测占比进行标准化。缺失率项用总体均值，常量项不影响比较。</p>
        <p>按相同特征的欧氏距离取最近三位，距离越小越相似。点击可查看对方轨迹。分组随筛选变化。</p>
      </details>
      <button class="neighbor" v-for="other in group.neighbors" :key="other.user_id" @click="$emit('open',other)">
        <span><b>{{other.user_id}}</b><small>{{number(other.views)}} 条 · 有效观看 {{percent(other.effective)}}</small></span>
        <span>{{other.same_cluster?'同组':'其他组'}} · 距离 {{other.distance.toFixed(2)}}</span><ArrowUpRight :size="15"/>
      </button>
    </template>
  </section>
</template>
<style scoped>
.profile-pulse {font-size:13px;margin-bottom:24px;font-variant-numeric:tabular-nums}
.profile-pulse h4 {display:flex;align-items:center;gap:6px;margin:22px 0 12px}
p,small,details {font-size:12px;color:var(--muted);line-height:1.7;margin:8px 0}
.feedback,.pair,.neighbor {display:flex;align-items:center;gap:12px;justify-content:space-between;padding:6px 0}
.feedback span {width:54px}
.feedback strong {min-width:50px;text-align:right}
.feedback small {margin:0}
.track {flex:1;height:6px;border-radius:6px;background:var(--subtle);overflow:hidden}
.track i {display:block;height:100%;background:var(--teal);border-radius:inherit}
.windows {display:grid;grid-template-columns:1fr 1fr;gap:10px}
.windows>div,.cluster {padding:14px;background:var(--subtle);border:1px solid var(--border);border-radius:10px;overflow-wrap:anywhere}
.cluster p {margin-bottom:0}
.pair strong {color:var(--teal)}
summary {cursor:pointer}
.neighbor {background:transparent;color:var(--text);border:0;border-bottom:1px solid var(--border);width:100%;text-align:left;cursor:pointer;padding:10px 2px;font-size:13px}
.neighbor span:first-child {margin-right:auto;overflow-wrap:anywhere;min-width:0}
.neighbor small {display:block;margin:0}
.neighbor:hover {color:var(--teal)}
@media(max-width:540px){.windows{grid-template-columns:1fr}.feedback,.neighbor {gap:6px}.neighbor span:last-of-type{max-width:100px}}
</style>
