<script setup>
import { computed, ref } from 'vue'
import { measurementRows, modelNames } from '../../reliability'

const props=defineProps({report:Object})
const clock=computed(()=>props.report.timing)
const env=computed(()=>clock.value.environment)
const plan=computed(()=>props.report.plan.timing)
const metric=ref('rank')
const options={rank:'整批排序',fit:'拟合耗时'}
const rows=computed(()=>measurementRows(clock.value,metric.value))
const ms=n=>n.toFixed(3)
</script>

<template>
  <section class="panel review-body">
    <header class="review-head">
      <div>
        <h2>同一批用户，计算要多久？</h2>
        <p>种子 {{plan.seed}} · {{plan.threads}} 个 BLAS 线程 · 各预热 {{plan.warmup}} 次 · {{plan.repeats}} 轮交替测量</p>
      </div>
      <div class="review-switch" role="group" aria-label="计时环节">
        <button v-for="(name,key) in options" :key="key" :aria-pressed="metric===key" @click="metric=key">{{name}}</button>
      </div>
    </header>

    <div class="cost-plot" :class="{ranking:metric==='rank'}" role="table" :aria-label="options[metric]+'，单位毫秒'">
      <div class="cost-line review-labels" role="row">
        <span role="columnheader">模型</span>
        <span role="columnheader" class="review-scale"><span>0</span><span>各轮耗时 (ms)</span><span>{{Math.max(...rows.map(r=>r.max_ms)).toFixed(1)}}</span></span>
        <span role="columnheader">中位数</span><span role="columnheader">最短至最长</span>
        <span v-if="metric==='rank'" role="columnheader">人均摊销</span>
      </div>
      <div v-for="row in rows" :key="row.name" class="cost-line" role="row">
        <b role="rowheader">{{modelNames[row.name]}}</b>
        <span class="cost-track" role="cell">
          <i :style="{width:row.center+'%'}"/>
          <span v-for="(position,i) in row.positions" :key="i" :style="{left:position+'%',top:(i+1)*100/7+'%'}"
                :title="'第 '+(i+1)+' 轮 · '+ms(row.samples[i])+' ms'"/>
        </span>
        <strong role="cell">{{ms(row.median_ms)}}</strong>
        <span role="cell">{{ms(row.min_ms)}} – {{ms(row.max_ms)}}</span>
        <span v-if="metric==='rank'" role="cell">{{row.amortized.toFixed(4)}}</span>
      </div>
    </div>
    <p class="review-legend">单位为毫秒。色带到中位数，圆点自上而下对应第 1 至 {{plan.repeats}} 轮。{{metric==='rank'?'人均摊销为整批排序中位数除以 '+report.holdout.users+'，不代表单请求延迟。':'每次重新拟合，从已生成的训练标签开始。'}}</p>
    <div class="review-method">
      <div>
        <h3>如何保证工作量一致？</h3>
        <p>每轮换一个模型顺序，覆盖全部排列。每次拟合后按用户 ID 顺序为同一批 {{report.holdout.users}} 人生成 Top {{report.plan.top_k}}，逐次核对榜单指纹。不含读写、标签准备与指标计算。</p>
      </div>
      <div>
        <h3>能用来预估上线成本吗？</h3>
        <p>仅反映本机、这批数据与固定设置下的计算耗时。后台负载未隔离，少量重复无法判定细小速度差异，也不含网络、并发或服务开销。</p>
      </div>
    </div>
    <details class="review-notes">
      <summary>查看每轮顺序、{{options[metric]}}原值与测量环境</summary>
      <div class="table-scroll">
        <table aria-label="各轮执行顺序与耗时">
          <thead><tr><th>轮次</th><th v-for="i in 3" :key="i">第 {{i}} 个模型 (ns)</th></tr></thead>
          <tbody><tr v-for="(batch,i) in clock.rounds" :key="i">
            <th>{{i+1}}</th>
            <td v-for="run in batch" :key="run.model">{{modelNames[run.model]}} · {{run[metric+'_ns']}}</td>
          </tr></tbody>
        </table>
      </div>
      <p>{{env.os}} · {{env.cpu}} · {{env.logical_cpus}} 个逻辑处理器</p>
      <p>Python {{env.python}} · NumPy {{env.numpy}} · pandas {{env.pandas}} · threadpoolctl {{env.threadpoolctl}} · {{env.clock}}</p>
      <p v-for="pool in env.pools" :key="pool.internal_api">{{pool.internal_api}} {{pool.version}} · {{pool.num_threads}} 线程</p>
    </details>
  </section>
</template>
