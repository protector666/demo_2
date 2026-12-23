<script setup>
import { computed, ref } from 'vue'
import { number } from '../../api'
import { auditRows } from '../../budget'

const props=defineProps({audit:{type:Object,required:true}})
const people=ref(false), group=ref('missed'), slice=ref(-1), focus=ref(0)
const scope=computed(()=>(slice.value<0?props.audit.pooled:props.audit.slices[slice.value])[group.value])
const rows=computed(()=>auditRows(scope.value,people.value))
const selected=computed(()=>rows.value[focus.value])
</script>

<template>
  <section class="miss-panel">
    <h2>目标视频在哪一步落选？</h2>
    <p>重放上一阶段的约束融合榜单。双侧未命中指全期所有有效窗口和种子里，约束热度与约束融合都没命中。</p>
    <div class="review-tools">
      <div class="review-choices">
        <select v-model="group" aria-label="归因人群">
          <option value="missed">双侧未命中</option><option value="all">全部评分用户</option>
        </select>
        <select v-model="slice" aria-label="归因窗口和种子">
          <option :value="-1">全期 · 全部种子</option>
          <option v-for="(s,i) in audit.slices" :value="i" :key="i">{{s.weeks.join('–')}} 周 · 种子 {{s.seed}}</option>
        </select>
      </div>
      <div class="review-switch" role="group" aria-label="归因单位">
        <button :aria-pressed="!people" @click="people=false">按目标次数</button>
        <button :aria-pressed="people" @click="people=true">按用户</button>
      </div>
    </div>
    <p>{{number(scope.users)}} 人，共 {{number(scope.events)}} 次目标判断。{{people?'每人只计一次，取所有所选目标中走得最远的一步。':'每位用户的每个未见正反馈视频按窗口、种子各计一次。'}}</p>
    <div class="miss-body">
      <div class="miss-flow">
        <button v-for="(row,i) in rows" :key="row.id" :aria-pressed="focus===i" @click="focus=i">
          <span>{{row.label}}</span>
          <i aria-hidden="true"><b :style="{width:100*row.fraction+'%'}"/></i>
          <strong>{{number(row.count)}}</strong>
          <span>{{row.fraction===null?'—':(100*row.fraction).toFixed(2)+'%'}}</span>
        </button>
      </div>
      <aside aria-live="polite">
        <h3>{{selected.label}}</h3>
        <p>{{selected.note}}</p>
        <p v-if="people">同一人若既有目录外目标又有召回失败目标，只计入后者。人数不能解释每条视频的去向。</p>
        <template v-else>
          <h3>分配前后</h3>
          <p>原前十命中 {{number(scope.stages.hit+scope.stages.displaced-scope.rescued)}} 次，移除 {{number(scope.stages.displaced)}} 次，从后排救回 {{number(scope.rescued)}} 次，最终命中 {{number(scope.stages.hit)}} 次。</p>
        </template>
      </aside>
    </div>
    <p>点击各行查看定义。切换单窗时仍沿用全期人群，仅计入该窗有评分目标的人。各环节记录榜单变化，不能据此断定用户偏好。</p>
  </section>
</template>
