<script setup>
import { computed } from 'vue'

const props = defineProps({samples:Array, metric:String})
// Scale each sparkline independently. Never interpolate across missing labels.
const trace = computed(() => {
  const values = props.samples.map(row => row[props.metric])
  if (values.length < 2 || !values.every(Number.isFinite)) return ''
  let low = Infinity, high = -Infinity
  for (const value of values) { low = Math.min(value,low); high = Math.max(value,high) }
  const scale = high - low
  return values.map((value,i) => {
    const y = scale ? 25 - 21*(value-low)/scale : 14
    return (i ? 'L' : 'M') + (i*120/(values.length-1)).toFixed(2) + ' ' + y.toFixed(2)
  }).join(' ')
})
</script>

<template>
  <svg v-if="trace" class="metric-trend" viewBox="0 0 120 30" preserveAspectRatio="none" aria-hidden="true">
    <path :d="trace+' L120 30 L0 30 Z'" fill="currentColor" opacity=".09"/>
    <path :d="trace" fill="none" stroke="currentColor" vector-effect="non-scaling-stroke" stroke-width="1.9" stroke-linejoin="round"/>
  </svg>
</template>
