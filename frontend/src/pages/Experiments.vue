<script setup>
import { state } from '../store'
import { KUAIRAND_DATASET } from '../quality'
import VkBenchmark from '../components/VkBenchmark.vue'
import KuairandBenchmark from '../components/KuairandBenchmark.vue'
import ExperimentRecords from './ExperimentRecords.vue'
</script>

<template>
  <VkBenchmark v-if="state.dataset==='vk_lsvd'"/>
  <KuairandBenchmark v-else-if="state.dataset===KUAIRAND_DATASET"/>
  <ExperimentRecords v-else/>
</template>
