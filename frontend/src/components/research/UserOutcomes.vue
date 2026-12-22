<script setup>
import { computed } from 'vue'
import { ArrowLeft, ChevronRight } from 'lucide-vue-next'
import { number } from '../../api'
import { points } from '../../diagnostics'
import { accuracyNames } from '../../strategy'

const props = defineProps({data:Object, models:Array})
defineEmits(['cases','strategy'])
const metric = defineModel('metric',{type:String,required:true})
const f = computed(()=>props.data.failures)
const groups = computed(()=>f.value.changes?.[metric.value])
const effect = computed(()=>props.data.overall.paired[metric.value])
const labels = {gain:'提高',loss:'下降',tie:'持平'}
const axis = computed(()=>Math.max(...Object.values(groups.value).map(g=>Math.abs(g.contribution))))
</script>

<template>
  <section class="panel outcomes">
    <header class="dx-heading">
      <div>
        <h2>{{groups?'哪些用户从换模型中获益？':'哪些目标有机会进入榜单？'}}</h2>
        <p v-if="groups">同一批 {{number(data.overall.users)}} 人，按每人的 B − A 分组。点击一组复核原始名次。</p>
        <p v-else>选择对比实验 B 后，可按个人指标变化查看收益与退化。</p>
      </div>
      <button class="text-btn" @click="$emit('strategy')"><ArrowLeft :size="14"/> 返回策略选择</button>
    </header>
    <template v-if="groups">
      <div class="outcome-summary" v-if="effect">
        <select v-model="metric" aria-label="用户收益指标">
          <option v-for="(name,key) in accuracyNames" :key="key" :value="key">{{name}}@{{data.top_k}}</option>
        </select>
        <span>平均变化 <strong>{{points(effect.delta)}}</strong> 个百分点</span>
        <span v-if="effect.interval">95% 配对区间 [{{effect.interval.map(points).join(', ')}}]{{effect.interval[0]<=0&&effect.interval[1]>=0?'，含零，方向不确定':''}}</span>
        <span v-else>不足 30 人或差值恒定，不估计区间</span>
      </div>
      <div class="outcome-set">
        <button v-for="(label,key) in labels" :key="key" :class="key" :disabled="!groups[key].users"
                @click="$emit('cases',{outcome:key,metric})">
          <span>{{label}} <strong>{{number(groups[key].users)}}</strong> 人</span>
          <ChevronRight :size="16"/>
          <span class="balance" aria-hidden="true"><i :style="{width:(axis?50*Math.abs(groups[key].contribution)/axis:0)+'%'}"/></span>
          <small>贡献 {{points(groups[key].contribution)}} 个百分点</small>
        </button>
      </div>
      <p>每组贡献为组内差值总和除以全部 {{number(data.overall.users)}} 人。持平只表示该指标相同。区间按用户配对重采样 2,000 次，无法证明线上收益。<b v-if="models[0].config.seed!==models[1].config.seed"> 两次训练种子不同，差值也可能来自随机性。</b></p>
      <p>按用户与目标视频配对，共同命中 {{number(f.targets.both)}} 个，B 新增 {{number(f.targets.gained)}} 个，丢失 {{number(f.targets.lost)}} 个，两者均未命中 {{number(f.targets.neither)}} 个。</p>
    </template>
    <div class="failure-ledger">
      <div>
        <h3>候选范围</h3>
        <p>{{number(f.positive_users)}} 位有相关事件的用户中，{{number(f.cold_users)}} 人训练历史不足，{{number(f.outside_only)}} 人的目标全在目录外，{{number(f.seen_only)}} 人的目录内目标全已看过。其余 {{number(data.overall.users)}} 人进入评估。</p>
        <p v-if="data.overall.users">过滤已见后，每人最少有 {{number(f.minimum_candidates)}} 个候选，{{number(f.short_lists)}} 人不足 {{data.top_k}} 个。</p>
      </div>
      <div>
        <h3>榜单容量与排序缺口</h3>
        <p>共 {{number(data.overall.targets)}} 个合格目标。受每人 {{data.top_k}} 个名额限制，即使理想排序也至少漏掉 {{number(f.capacity_loss)}} 个。其余未命中数记作排序缺口。</p>
        <button class="text-btn" v-for="(row,i) in f.ranking" :key="i" :disabled="!row.users"
                @click="$emit('cases',{outcome:i?'gap_b':'gap_a'})">{{i?'B':'A'}} 缺口 {{number(row.gap)}} 个 · {{number(row.users)}} 人 <ChevronRight :size="14"/></button>
      </div>
    </div>
  </section>
</template>

<style scoped>
.diagnosis .panel.outcomes {margin-bottom:18px}
.outcomes .dx-heading {margin-bottom:12px}
.outcome-summary,.outcome-set {display:flex;align-items:center;gap:10px 20px;flex-wrap:wrap}
.outcome-summary {font-size:13px;color:var(--muted)}
.outcome-summary strong {font-size:18px;color:var(--text)}
.outcome-set {margin:14px 0 10px;gap:10px}
.outcome-set button {flex:1 1 170px;text-align:left;display:grid;grid-template-columns:1fr auto;align-items:center;gap:8px;
  padding:12px 16px;border:1px solid var(--border);border-radius:9px;background:var(--surface);color:var(--muted)}
.outcome-set .gain {color:var(--teal)}
.outcome-set .loss {color:var(--rose)}
.outcome-set button:enabled:hover {background:var(--subtle);border-color:currentColor}
.outcome-set strong {font-size:21px;margin-left:6px}
.balance {grid-column:1/-1;position:relative;height:5px;background:var(--subtle);border-radius:4px}
.balance::before {content:"";position:absolute;left:50%;top:-3px;height:11px;border-left:1px solid var(--muted)}
.balance i {display:block;position:absolute;left:50%;height:100%;background:currentColor}
.loss i {left:auto;right:50%}
.outcome-set small {grid-column:1/-1}
.failure-ledger {display:grid;grid-template-columns:1fr 1fr;gap:26px;border-top:1px solid var(--border);margin-top:15px;padding-top:14px}
.failure-ledger h3 {font-size:15px;margin-bottom:6px}
.failure-ledger .text-btn {margin-right:15px;white-space:normal}
.failure-ledger .text-btn:disabled {color:var(--muted)}
@container (max-width:710px) {.failure-ledger {grid-template-columns:1fr;gap:10px}}
</style>
