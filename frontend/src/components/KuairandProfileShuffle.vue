<script setup>
import { computed } from 'vue'
import { number } from '../api'
import { percentagePoints, rankingPercent } from '../experiments'
import { useQuery } from '../store'
import DataState from './DataState.vue'

const props = defineProps({ version: { type: String, required: true } })
const { data, loading, error, reload } = useQuery(() => `/research/kuairand/${props.version}/profile-shuffle`, () => ({}), false)
const result = computed(() => data.value?.summary)
const models = { item_rate: '视频基线', own: '本人分类偏好', shuffled: '组内他人偏好（精确期望）' }
</script>

<template>
  <section v-if="loading || error || result" class="panel profile-shuffle" aria-label="用户偏好打乱对照">
    <div class="panel-heading"><div><h2>用户偏好打乱对照</h2>
      <p v-if="result">按训练期不同视频数，将 {{ number(result.users) }} 位用户就近分为 {{ result.blocks }} 组。组内交换整份分类偏好，每人都使用他人的偏好，测试候选与视频基线保持固定。</p>
    </div></div>
    <DataState v-if="loading || error" :loading="loading" :error="error" @retry="reload"/>
    <template v-else-if="result">
      <table aria-label="同一批用户的 NDCG@10"><thead><tr><th scope="col">偏好分配方式</th><th scope="col">NDCG@10</th></tr></thead>
        <tbody><tr v-for="(label, key) in models" :key="key"><th scope="row">{{ label }}</th><td>{{ rankingPercent(result[key]) }}</td></tr></tbody>
      </table>
      <p class="shuffle-contrast"><strong>本人减他人 {{ percentagePoints(result.difference) }}</strong>
        <span v-if="result.ci_lower != null">匹配组重采样 95% 区间为 {{ percentagePoints(result.ci_lower) }} 至 {{ percentagePoints(result.ci_upper) }}。</span>
        <span v-if="result.ci_lower != null && result.ci_lower <= 0 && result.ci_upper >= 0">区间包含零，当前样本不足以确认本人偏好稳定占优。</span>
      </p>
      <div class="panel-footnote">他人得分取所有合格供体的精确期望。另做 {{ number(data.protocol.shuffles) }} 轮组内一对一随机交换，打乱得分的第 2.5 至 97.5 百分位为 {{ rankingPercent(result.shuffle_lower) }} 至 {{ rankingPercent(result.shuffle_upper) }}。</div>
    </template>
  </section>
</template>

<style scoped>
.profile-shuffle {margin-top:20px}
.profile-shuffle table {width:100%;min-width:0;font-variant-numeric:tabular-nums}
.profile-shuffle th {text-align:left;white-space:normal}
.profile-shuffle :is(th:last-child,td) {text-align:right}
.shuffle-contrast {display:flex;flex-wrap:wrap;gap:4px 14px;margin:0;padding:14px 16px}
</style>
