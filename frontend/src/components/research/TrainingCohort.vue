<script setup>
import { computed, ref } from 'vue'
import { ShieldCheck } from 'lucide-vue-next'
import { describeRule, parseRule, readShelf } from '../../cohorts'
import { useDiagnosis } from '../../composables/useDiagnosis'
import { number } from '../../api'
import { rankingPercent } from '../../experiments'

const props=defineProps({query:Object})
const saved=ref([]), chosen=ref(''), storageError=ref('')
try { saved.value=readShelf(localStorage,'shortvideo') }
catch(e){storageError.value=e.message}
const available=computed(()=>saved.value.filter(item=>parseRule(item.raw).version===props.query.expected_version))
const request=computed(()=>chosen.value ? {...props.query,training_cohort:chosen.value} : null)
const {data,error,loading,reload}=useDiagnosis(request)
const result=computed(()=>data.value?.training_cohort)
</script>

<template>
  <section class="panel train-cohort">
    <div class="dx-heading">
      <div><h2><ShieldCheck :size="17"/>训练期群体复核</h2>
        <p>仅在冻结训练段重新选人，再与合格测试用户取交集。下方常规分群和案例保持原范围。</p>
      </div>
      <select v-if="available.length" aria-label="选择训练期群体定义" v-model="chosen">
        <option value="">选择已保存的群体</option>
        <option v-for="item in available" :key="item.raw" :value="item.raw">{{parseRule(item.raw).name}}</option>
      </select>
    </div>
    <div class="train-result" v-if="!available.length || chosen">
      <p v-if="!available.length">{{storageError || '此版本暂无保存的群体，可在用户画像页新建。'}}</p>
      <template v-else>
        <p>{{describeRule(parseRule(chosen))}}</p>
        <p v-if="loading" role="status">正在用训练集复算成员…</p>
        <p v-else-if="error" role="alert">{{error}} <button class="text-btn" @click="reload">重试</button></p>
        <template v-else-if="result">
          <p><b>{{number(result.training_users)}}</b> 位训练期成员，<b>{{number(result.users)}}</b> 位合格测试用户，{{number(result.targets)}} 个目标。</p>
          <table v-if="result.users">
            <thead><tr><th>实验</th><th>Recall</th><th>NDCG</th><th>用户命中率</th><th>目录覆盖率</th></tr></thead>
            <tbody><tr v-for="(metric,i) in result.metrics" :key="i">
              <td>{{i?'B · 对比':'A · 基准'}}</td>
              <td v-for="key in ['recall','ndcg','hit_rate','coverage']" :key="key">{{rankingPercent(metric[key])}}</td>
            </tr></tbody>
          </table>
          <p v-else>没有可评估的交集。请核对群体日期和训练时段。</p>
        </template>
      </template>
    </div>
  </section>
</template>
<style scoped>
.app .diagnosis .train-cohort {margin-bottom:18px}
.train-cohort h2 {display:flex;align-items:center;gap:7px}
.train-cohort svg,.train-result b {color:var(--accent)}
.train-cohort select {max-width:260px}
.train-result {padding-top:2px}
.train-result p {font-size:13px;line-height:1.7;color:var(--muted);margin:5px 0}
.train-result table {margin-top:12px;font-variant-numeric:tabular-nums}
</style>
