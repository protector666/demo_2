<script setup>
import { computed, ref } from 'vue'
import { ChevronRight } from 'lucide-vue-next'
import { number, percent } from '../../api'
import { axes, points } from '../../diagnostics'
import { rankingPercent } from '../../experiments'
const props = defineProps({data:Object})
const axis = defineModel('axis',{type:String,required:true})
defineEmits(['cases'])
const metric = ref('recall')
const measures = { recall:'Recall', ndcg:'NDCG', hit_rate:'用户命中率', coverage:'目录覆盖率' }
const groups = computed(() => props.data.groups[axis.value])
const max = computed(() => Math.max(...groups.value.flatMap(g => g.metrics.map(m => m[metric.value] || 0))))
const paired = computed(() => props.data.experiment_ids.length===2)
</script>

<template>
  <section class="panel cohort-panel">
    <header class="dx-heading">
      <div><h2>不同用户群体的推荐表现</h2><p>仅使用训练期行为分组 · {{number(data.overall.users)}} 位测试用户</p></div>
      <select aria-label="群体指标" v-model="metric">
        <option v-for="(label,key) in measures" :key="key" :value="key">{{label}}{{['recall','ndcg'].includes(key)?'@'+data.top_k:''}}</option>
      </select>
    </header>
    <div class="axis-switch" role="group" aria-label="分群依据">
      <button v-for="([label],key) in axes" :key="key" :aria-pressed="axis===key" @click="axis=key">{{label}}</button>
    </div>
    <p>{{axes[axis][1]}}</p>
    <article v-for="group in groups" :key="axis+group.index" class="cohort-row">
      <div>
        <h3>{{group.label}}</h3>
        <p>{{number(group.users)}} 人 · {{number(group.targets)}} 个目标</p>
        <small v-if="group.users && group.users<data.minimum" class="small-group">少于 {{data.minimum}} 人，仅供观察</small>
      </div>
      <template v-if="group.users">
        <div>
          <div v-for="(m,i) in group.metrics" :key="i" class="group-bar">
            <b :class="['model-key',{'key-b':i}]">{{i?'B':'A'}}</b>
            <div><i :style="{width:percent(max?m[metric]/max:0),background:i?'var(--chart-2)':'var(--chart-1)'}"/></div>
            <strong>{{rankingPercent(m[metric])}}</strong>
          </div>
        </div>
        <div class="group-delta">
          <template v-if="group.paired[metric]">
            <span>B − A <b>{{points(group.paired[metric].delta)}}</b> 个百分点</span>
            <p v-if="group.paired[metric].interval">95% 区间 [{{group.paired[metric].interval.map(points).join(', ')}}]</p>
            <p v-else>{{group.users<data.minimum?'样本较少':'用户差值恒定'}}，不估计区间</p>
          </template>
          <template v-else-if="metric==='coverage'">去重视频 {{group.metrics.map(m=>number(m.distinct)).join(' / ')}}<p>训练目录 {{number(data.catalog)}} 个</p></template>
          <template v-else>命中 {{number(group.metrics[0].hit_users)}} 位用户</template>
        </div>
        <button class="text-btn" :aria-label="group.label+'查看案例'" @click="$emit('cases',{axis,group:group.index})">案例 <ChevronRight :size="15"/></button>
      </template>
      <p v-else>本组没有合格用户</p>
    </article>
    <div class="group-help">
      <p>条形从零开始，同一指标共用最大刻度 {{rankingPercent(max)}}。Recall 和 NDCG 按用户平均，命中率以本组用户为分母。覆盖率按组内不同推荐视频数除以完整训练目录。</p>
      <p v-if="paired">配对差值使用同组相同用户，重采样 2,000 次。目录覆盖率不做用户均值推断。区间仅反映用户抽样波动，分组比较未做多重校正。</p>
    </div>
  </section>
</template>
