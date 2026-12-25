<script setup>
import { computed, ref } from 'vue'
import { ArrowRight } from 'lucide-vue-next'
import { state, selectedDataset, useQuery } from '../../store'
import { points } from '../../diagnostics'
import { number } from '../../api'
import { highlights, primaryResult } from '../../vkGuide'

defineEmits(['open'])
const topic = ref(highlights[1])
const {data, loading, error, reload} = useQuery(
  () => '/experiments/' + topic.value[0],
  () => ({dataset_id:state.dataset,expected_version:selectedDataset.value?.version}), false)
const result = computed(() => primaryResult(data.value?.report, topic.value))
</script>

<template>
  <section class="finding">
    <header>
      <strong>主比较结论</strong>
      <div role="group" aria-label="选择结论">
        <button v-for="item in highlights" :key="item[0]" :aria-pressed="topic[0]===item[0]"
          @click="topic=item">{{item[1]}}</button>
      </div>
    </header>
    <div aria-live="polite">
      <p v-if="loading">正在核验报告…</p>
      <div v-else-if="error || !result">
        <p :role="error?'alert':'status'">{{error || data?.reason || '暂无匹配的主比较证据'}}</p>
        <button class="btn" @click="reload">重试核验</button>
      </div>
      <template v-else>
        <p>{{result.title}}</p>
        <div class="value">
          <template v-if="result.delta!=null"><b>{{points(result.delta)}}</b> NDCG@10 百分点</template>
          <template v-else><b>{{result.total>0?'+':''}}{{result.total}}</b> 总命中净变化（次）</template>
          <strong :class="{fail:!result.supported}">{{result.supported?'通过':'未通过'}}</strong>
        </div>
        <p v-if="result.interval">95% 区间 [{{result.interval.map(points).join(', ')}}] 个百分点</p>
        <p v-else>原目录失去 {{result.lost}} 次命中，上限 {{result.limit}} 次</p>
        <button class="detail" @click="$emit('open',topic[0])">{{number(result.users)}} 人 · 查看完整对照 <ArrowRight :size="15"/></button>
      </template>
    </div>
  </section>
</template>

<style scoped>
.finding {background:var(--accent-soft);border-radius:12px;padding:14px 18px;font-size:13px;overflow-wrap:anywhere}
header,.value,.detail {display:flex;align-items:center;gap:8px}
header {justify-content:space-between;flex-wrap:wrap}
header button,.detail {background:none;border:0;color:var(--muted);font-size:13px}
header button {padding:5px 9px;border-radius:6px}
header button[aria-pressed=true],header button:hover {background:var(--surface);color:var(--accent)}
p {margin:12px 0;line-height:1.5}
.value {flex-wrap:wrap; font-variant-numeric:tabular-nums}
.value b {font-size:27px;letter-spacing:-.03em}
.value strong {color:var(--teal)}
.value .fail {color:var(--rose)}
.detail {padding:4px 0;color:var(--accent);font-weight:600}
.detail:hover {text-decoration:underline}
</style>
