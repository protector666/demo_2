<script setup>
import { computed, ref } from 'vue'
import { number } from '../../api'
import { points } from '../../diagnostics'
import { competitionView, signed } from '../../cadence'

const props=defineProps({report:Object})
const period=ref(1), pair=ref(1), seed=ref(42)
const sample=computed(()=>props.report.competition[period.value])
const row=computed(()=>competitionView(sample.value,pair.value,seed.value))
</script>

<template>
  <section class="cad-competition">
    <div class="cadence-title">
      <h2>新命中能补回失去的旧命中吗？</h2>
      <p>重放上轮动态更新榜单。这里只看上轮的 {{number(sample.users)}} 名评估用户，和频率对照分开计算。</p>
    </div>
    <div class="review-tools">
      <div class="review-switch" role="group" aria-label="挤出分析周次">
        <button v-for="(r,i) in report.competition" :key="i" :aria-pressed="period===i" @click="period=i">第 {{r.weeks.join('–')}} 周</button>
      </div>
      <div class="review-choices">
        <select v-model="pair" aria-label="新视频入榜规则">
          <option :value="0">旧模型 · 第 4、9 位补入</option>
          <option :value="1">重训模型 · 开放新目录</option>
        </select>
        <label>训练种子
          <select v-model="seed" aria-label="挤出分析训练种子">
            <option v-for="s in report.plan.seeds" :key="s" :value="s">{{s}}</option>
          </select>
        </label>
      </div>
    </div>
    <section class="cad-ledger" aria-live="polite">
      <p>命中总数由 {{number(row.before)}} 变为 {{number(row.after)}}，净变化 <strong>{{signed(row.net)}}</strong> 个</p>
      <div class="cad-strip" aria-hidden="true"><i v-for="(w,i) in row.segments" :key="i" :style="{width:w+'%'}"/></div>
      <div class="cad-parts">
        <div><h3>新增命中 <b>{{number(row.added)}}</b></h3><p>来自 {{number(row.users_added)}} 人</p></div>
        <div><h3>保留命中 <b>{{number(row.retained)}}</b></h3><p>其中 {{number(row.lowered)}} 个排名下降</p></div>
        <div><h3>挤出命中 <b>{{number(row.displaced)}}</b></h3><p>涉及 {{number(row.users_displaced)}} 人</p></div>
      </div>
      <p>色带按两份榜单命中的并集划分。{{number(row.users_both)}} 人既有新增也有挤出。人数不能直接相加。</p>
    </section>
    <h3>考虑排名位置后，得分变化多少？</h3>
    <div class="cad-equation">
      <span>新增贡献<b>{{points(row.gain)}}</b></span>
      <span>挤出损失<b>{{points(-row.loss)}}</b></span>
      <span>留榜降位损失<b>{{points(-row.discount)}}</b></span>
      <span>净变化<b>{{points(row.delta)}}</b></span>
    </div>
    <p>NDCG@10 差值，单位为百分点。每人使用相同的理想得分归一化后再平均，三项按未舍入值相加。相同命中排得越靠后，贡献越小。</p>
    <details class="review-notes">
      <summary>检查旧榜单与目标口径</summary>
      <p>第 00–12 周未出现的视频记作新视频。{{pair?'共用一份重训模型，从原目录切换到扩展目录。':'旧模型保留原排序，按近四周热度在两个位置补入新视频。'}}比较前后旧视频的相对顺序保持不变。</p>
      <p>这次有 {{number(row.entrants)}} 个新视频推荐位置，只有与离线目标匹配才算命中。目标共 {{number(sample.targets)}} 个，按用户与视频去重。</p>
      <p>上轮报告 {{report.plan.previous_sha256}}</p><p>目标 {{sample.targets_sha256}}</p>
    </details>
  </section>
</template>
