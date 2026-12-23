<script setup>
import { computed, ref } from 'vue'
import { number } from '../../api'
import { rankingPercent as pct } from '../../experiments'
import { points } from '../../diagnostics'
import { splitMisses, duration } from '../../refresh'

const props=defineProps({view:Object,current:Object,report:Object,digest:String})
const seed=ref(42), unit=ref('targets')
const people=computed(()=>unit.value==='users')
const labels=computed(()=>people.value?['无目标可达','可达但未命中','至少命中一次']:['目录外','可达但未进前十','前十命中'])
const flows=computed(()=>props.view.pair.map(row=>({...row,parts:splitMisses(row,seed.value,unit.value)})))
const input=computed(()=>props.current.flow)
</script>

<template>
  <section class="refresh-evidence">
    <header class="review-scope">
      <h3>未命中发生在哪一步？</h3>
      <div class="review-choices">
        <div class="review-switch" role="group" aria-label="失败统计口径">
          <button :aria-pressed="!people" @click="unit='targets'">按目标</button>
          <button :aria-pressed="people" @click="unit='users'">按用户</button>
        </div>
        <label>训练种子
          <select v-model="seed" aria-label="失败分析训练种子">
            <option v-for="s in report.plan.seeds" :key="s" :value="s">{{s}}</option>
          </select>
        </label>
      </div>
    </header>
    <p>下方每行合计 {{number(view.pair[0][unit])}} {{people?'人，每人按最佳命中结果归类。':'个用户与视频配对，按人去重后统计。'}}切换种子只影响这两行。</p>
    <div aria-live="polite" class="refresh-flows">
      <div v-for="r in flows" :key="r.id" class="refresh-flow">
        <b>{{r.name}}</b>
        <div>
          <div class="refresh-strip" aria-hidden="true">
            <i v-for="(v,i) in r.parts" :key="i" :style="{width:v.width+'%'}"/>
          </div>
          <div class="refresh-legend">
            <span v-for="(v,i) in r.parts" :key="i">{{labels[i]}} <b>{{number(v.count)}}</b></span>
          </div>
        </div>
      </div>
    </div>
    <p>目录外的目标无法进入榜单。可达但未命中包含前十名额有限和排序靠后等情况，不能据此判断用户不喜欢。</p>
    <details class="review-notes">
      <summary>复核候选、配对差值和种子</summary>
      <p v-for="r in view.pair" :key="r.id">{{r.name}}使用 {{number(r.candidates)}} 个候选视频。仅计目录内目标时，{{number(r.conditional_users)}} 人的 NDCG@10 为 {{pct(r.conditional_ndcg)}}。</p>
      <p>{{view.sameCatalog?'两组使用相同候选和已见过滤，可核对目录内排序。':'两组目录不同，目录内目标和用户分母会变。请用上方端到端得分对照。'}}</p>
      <p>逐人平均后，提高 {{number(view.contrast.gained)}} 人，下降 {{number(view.contrast.lost)}} 人，持平 {{number(view.contrast.tied)}} 人。</p>
      <p>各种子 NDCG 差值（百分点）<span v-for="(s,i) in report.plan.seeds" :key="s">　{{s}} 号 {{points(view.contrast.seeds[i])}}</span></p>
      <p>先按用户求三种子平均差，再按人重采样 {{number(report.plan.interval.samples)}} 次。人数不足 30 或差值恒定时不估计区间。区间不包含未来周次和重新训练的波动。</p>
    </details>
    <details class="review-notes">
      <summary>拆开整批成本，查看预处理、训练和排序</summary>
      <p>本机单线程，种子 42。预热一轮后轮换排序顺序实测四轮。分项和整批各取中位数，不能直接相加。</p>
      <div class="table-scroll">
        <table aria-label="每次更新成本明细">
          <thead><tr><th>策略</th><th>已见过滤准备</th><th>更新准备</th><th>拟合</th><th>出榜</th><th>整批范围</th><th>每人摊销</th></tr></thead>
          <tbody>
            <tr v-for="r in view.rows" :key="r.id">
              <th>{{r.name}}</th>
              <td v-for="phase in ['seen','prepare','fit','rank']" :key="phase">{{r.cost.phases_ms[phase]?duration(r.cost.phases_ms[phase]):'无需'}}</td>
              <td>{{duration(r.cost.min_ms)}} – {{duration(r.cost.max_ms)}}</td>
              <td>{{r.cost.per_user_ms.toFixed(3)}} ms</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p>两种重训策略共享一次拟合，各自按独立执行计入全额。目录更新准备包含新增视频热度统计。初次训练、读盘、评分与写文件均不计入。摊销时间不代表在线延迟。</p>
    </details>
    <details class="review-notes">
      <summary>查看历史边界、目标去向和报告指纹</summary>
      <p>排除工作台和上轮共 {{number(report.history.workspace+report.history.previous)}} 人后，从第 00–12 周另抽 {{number(report.history.selected)}} 人。至少有两个不同相关视频的 {{number(report.history.warm)}} 人均出榜。第 00–{{current.history_end}} 周共 {{number(current.history_rows)}} 条历史记录。只用窗口开始前的数据扩充目录和从头训练 BPR。</p>
      <p>旧模型不识别新视频。只更新目录时按过去四周的不同相关用户数，给第 4、9 位补入新视频。仅重训时使用扩展历史拟合，出榜限制在旧目录。</p>
      <p>相关为观看超过 3 秒或点赞，BPR 训练另用分享与收藏。该窗 {{number(input.rows)}} 条观测中有 {{number(input.positive)}} 条相关事件，剔除初始历史不足 {{number(input.cold_user)}} 条、已见 {{number(input.seen)}} 条、重复 {{number(input.duplicate)}} 条。</p>
      <p>目标 {{current.targets_sha256}}</p><p>已见 {{current.seen_sha256}}</p>
      <p>报告 {{digest}}</p>
    </details>
    <p class="refresh-limit">本次使用新用户和已研究过的周次。各窗单独评估，结果不能代表未来时段或线上收益。</p>
  </section>
</template>
