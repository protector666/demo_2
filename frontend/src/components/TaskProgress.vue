<script setup>
import { computed } from 'vue'
import { Activity, Clock3, LoaderCircle } from 'lucide-vue-next'
import { number } from '../api'

const props = defineProps({
  label: { type: String, required: true },
  job: Object,
  seconds: Number,
  percent: Number,
})
const elapsed = computed(() => props.seconds ?? (props.job?.elapsed_ms == null ? null : Math.floor(props.job.elapsed_ms / 1000)))
const percent = computed(() => props.percent ?? (props.job?.total ? Math.floor(props.job.processed * 100 / props.job.total) : null))
</script>

<template>
  <section class="task-progress" :aria-label="label">
    <div class="task-head">
      <strong role="status"><LoaderCircle class="spinning" :size="16" aria-hidden="true"/>{{ label }}</strong>
      <slot/>
    </div>
    <div class="task-track">
      <progress v-if="percent != null" :aria-label="label" :value="percent" max="100" />
      <div v-else class="indeterminate" role="progressbar" :aria-label="label"></div>
      <b v-if="percent != null">{{ percent }}%</b>
    </div>
    <div class="task-readings">
      <span v-if="job?.total">{{ number(job.processed) }} / {{ number(job.total) }} 行</span>
      <span v-else-if="job?.processed">已写入 {{ number(job.processed) }} 行</span>
      <span v-if="elapsed != null"><Clock3 :size="14" aria-hidden="true"/>已用 {{ elapsed }} 秒</span>
      <span v-if="job?.server_rss_mib != null" title="整个服务进程的当前驻留内存，包含其他请求">
        <Activity :size="14" aria-hidden="true"/>服务内存 {{ number(Math.round(job.server_rss_mib)) }} MiB
      </span>
    </div>
  </section>
</template>

<style scoped>
.task-progress {min-width:0;width:100%;font-variant-numeric:tabular-nums;color:var(--text)}
.task-head,.task-head strong,.task-readings,.task-readings span,.task-track {display:flex;align-items:center;gap:8px}
.task-head {justify-content:space-between;flex-wrap:wrap}
.task-head strong {font-size:14px;font-weight:600}
.task-head svg,.task-track b {color:var(--accent)}
.task-track {height:22px;gap:12px;margin:4px 0}
.task-track progress {display:block;flex:1;width:100%;min-width:0;height:7px;accent-color:var(--teal);border:none;background:var(--border);border-radius:6px;overflow:hidden}
progress::-webkit-progress-bar {background:var(--border)}
progress::-webkit-progress-value {background:var(--teal);border-radius:6px}
.indeterminate {flex:1;overflow:hidden;height:5px;background:var(--border);border-radius:6px}
.indeterminate::after {display:block;content:"";width:38%;height:100%;border-radius:inherit;background:var(--teal);animation:scan 1.65s ease-in-out infinite alternate}
@keyframes scan { to {transform:translateX(164%)} }
.task-track b {font-size:13px}
.task-readings {color:var(--muted);font-size:12px;gap:6px 18px;flex-wrap:wrap}
.task-readings span {gap:6px;white-space:nowrap}
@media(prefers-reduced-motion:reduce){.spinning,.indeterminate::after{animation:none}.indeterminate::after{width:100%;opacity:.5}}
</style>
