<script setup>
import { computed } from 'vue'
import { ArrowUpRight } from 'lucide-vue-next'
import { fraction, value } from './format'
import { coverageText, intervalText, pairedValue, splitNote, supportText, waterfall } from './diagnostics'

const props = defineProps({data:{type:Object,required:true}})
defineEmits(['paired'])
const split = computed(()=>props.data.diagnostics.decomposition)
const pair = computed(()=>props.data.diagnostics.paired)
const steps = computed(()=>split.value ? waterfall(split.value,props.data.delta) : [])
</script>

<template>
  <section class="panel diagnostics" aria-label="变化分解与可比性">
    <div class="columns" :class="{counts:!split}">
      <div class="breakdown" v-if="split">
        <h2>变化分解 <span v-if="split.reversal" class="reversal">总体与分组方向相反</span></h2>
        <p>按两期平均占比分解，显示值分别四舍五入。</p>
        <div class="waterfall" role="list" aria-label="各项贡献从零开始累计">
          <div class="step" role="listitem" v-for="(step,i) in steps" :key="step.label">
            <span>{{ step.label }}</span>
            <div class="scale" aria-hidden="true">
              <i class="origin" :style="{left:step.origin+'%'}"></i>
              <i class="bar" :class="{loss:step.amount<0}" :style="{left:step.left+'%',width:step.width+'%'}"></i>
              <i v-if="i<steps.length-1" class="connector" :style="{left:step.connector+'%'}"></i>
            </div>
            <strong>{{ value(step.amount,data.metric,true) }}</strong>
          </div>
        </div>
        <p>{{ splitNote(split,data.metric) }}</p>
      </div>
      <div class="paired">
        <h2>同用户对比</h2>
        <p>{{ coverageText(pair) }}</p>
        <div class="paired-values" v-if="pair.shared">
          <button v-for="(item,i) in pair.records" :key="i" @click="$emit('paired',i)">
            <span>{{ i?'对比期':'基准期' }} · 按记录 <ArrowUpRight :size="14"/></span>
            <strong>{{ value(item.value,data.metric) }}</strong>
            <small>{{ fraction(item,data.metric) }}</small>
          </button>
        </div>
        <p v-if="pair.shared" class="effect">用户等权变化 <b>{{ pairedValue(pair.delta,data.metric,true) }}</b></p>
        <p>{{ intervalText(pair,data.metric) }}</p>
      </div>
    </div>
    <p class="support" v-if="data.diagnostics.exposure_days.length">{{ supportText(data.diagnostics.exposure_days) }}</p>
    <details class="explain">
      <summary>计算方法与适用范围</summary>
      <p v-if="split">按有效分母占比加权。组内贡献等于两期平均占比乘以组内指标差，结构贡献等于两期平均指标乘以占比差。下表按组列出两项贡献。</p>
      <p>仅纳入两期都有有效记录的用户。点击两期数值可查看这些用户的有效日志。等权变化先计算每人的指标差，再对用户取平均。区间按用户配对重采样 {{ pair.samples }} 次，随机种子 {{ pair.seed }}，取 2.5% 和 97.5% 分位。结果仅描述样本，无法排除选择偏差或证明因果关系。</p>
    </details>
  </section>
</template>

<style scoped>
.diagnostics{container-type:inline-size;font-variant-numeric:tabular-nums}
.columns{display:grid;grid-template-columns:1.1fr 1fr;padding:22px 0}
.columns>div{padding:0 var(--panel-pad);min-width:0}
.breakdown{border-right:1px solid var(--border)}
h2{display:flex;align-items:center;gap:12px;flex-wrap:wrap;font-size:17px;margin:0 0 6px}
p,small,.paired-values span,.explain{font-size:13px;line-height:1.65;color:var(--muted);margin:0}
.reversal{font-size:12px;font-weight:550;color:var(--amber);padding:4px 9px;background:color-mix(in srgb,currentColor 9%,transparent);border-radius:5px}
.waterfall{margin:15px 0}
.step{display:grid;grid-template-columns:62px 1fr minmax(124px,auto);gap:12px;align-items:center;min-height:36px;font-size:13px}
.step strong{text-align:right;font-size:14px}
.scale{position:relative;height:36px}
.scale i{position:absolute}
.origin{height:100%;border-left:1px solid var(--border)}
.bar{top:12px;height:12px;background:var(--chart-2);border-radius:3px}
.loss{background:var(--chart-1)}
.connector{height:24px;top:24px;border-left:1px dashed var(--muted)}
.step:last-child .bar{background:var(--accent)}
.step:last-child{font-weight:650;color:var(--accent)}
.paired-values{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin:13px 0}
.paired-values button{background:none;border:0;padding:0;display:grid;gap:1px;text-align:left;color:var(--text)}
.paired-values button:hover strong{color:var(--accent);text-decoration:underline}
.paired-values span{display:flex;align-items:center;gap:5px}
.paired-values strong{font-size:22px;line-height:1.4;font-weight:620}
.effect{color:var(--text);margin-bottom:4px}
.effect b{margin-left:7px}
.support{padding:10px var(--panel-pad);background:var(--subtle)}
.explain{padding:11px var(--panel-pad);border-top:1px solid var(--border)}
summary{cursor:pointer;color:var(--accent)}
.explain p{margin-top:8px}
.counts{display:block}
.counts .paired-values{max-width:510px}
@container (max-width:800px){
  .columns{grid-template-columns:1fr;gap:16px}
  .columns .breakdown{border-right:0;border-bottom:1px solid var(--border);padding-bottom:16px}
}
</style>
