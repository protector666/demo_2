<script setup>
import { computed, ref } from 'vue'
import { number } from '../api'
import { useQuery } from '../store'
import DataState from './DataState.vue'
import KuairandRankingPair from './KuairandRankingPair.vue'

const props = defineProps({ version: { type: String, required: true } })
const labels = { improved: '提高', declined: '下降', tied: '持平' }
const path = computed(() => `/research/kuairand/${props.version}/ranking-users`)
const { data, loading, error, reload } = useQuery(() => path.value, () => ({}), false)
const chosenGroup = ref('improved')
const chosenUser = ref('')
const group = computed(() => {
  if (data.value?.[chosenGroup.value]?.length) return chosenGroup.value
  return Object.keys(labels).find(key => data.value?.[key]?.length)
})
const users = computed(() => data.value?.[group.value] ?? [])
const user = computed(() => users.value.includes(chosenUser.value) ? chosenUser.value : users.value[0])
</script>

<template>
  <section class="panel user-rankings" aria-label="逐用户 Top 10 对照">
    <div class="panel-heading">
      <div>
        <h2>逐用户 Top 10 对照</h2>
        <p>按分类偏好加权相对视频基线的 NDCG@10 变化选择用户。命中表示该视频在首次测试随机曝光时观看超过 3 秒。</p>
      </div>
    </div>
    <DataState v-if="loading || error" :loading="loading" :error="error" @retry="reload"/>
    <template v-else-if="data">
      <div class="ranking-controls">
        <div class="segmented" role="group" aria-label="按 NDCG@10 变化分组">
          <button v-for="(label,key) in labels" :key="key" type="button"
            :class="{active: group === key}" :aria-pressed="group === key"
            :disabled="!data[key].length" @click="chosenGroup = key">
            {{ label }} {{ number(data[key].length) }} 人
          </button>
        </div>
        <label v-if="user" class="ranking-user">匿名用户
          <select :value="user" @change="chosenUser = $event.target.value">
            <option v-for="id in users" :key="id" :value="id">{{ id }}</option>
          </select>
        </label>
      </div>
      <KuairandRankingPair v-if="user" :path="path" :user-id="user"/>
      <p v-else class="inline-empty">这次实验没有可对照的用户。</p>
    </template>
  </section>
</template>

<style scoped>
.user-rankings {margin-top:20px}
.ranking-controls {display:flex;align-items:center;flex-wrap:wrap;gap:12px 22px;padding:16px 22px}
.ranking-controls .segmented {display:flex;flex-wrap:wrap;max-width:100%}
.ranking-user {display:flex;align-items:center;gap:8px;color:var(--muted);font-size:13px}
.ranking-user select {min-width:7em;min-height:34px;padding:4px 8px;border:1px solid var(--border);border-radius:6px;background-color:var(--surface);color:var(--text);font:inherit}
@media (max-width:600px) {
  .ranking-controls {padding-inline:16px}
  .ranking-controls .segmented button {padding-inline:6px}
}
</style>
