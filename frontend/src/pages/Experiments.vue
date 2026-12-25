<script setup>
import { ref, watch } from 'vue'
import { state } from '../store'
import { KUAIRAND_DATASET } from '../quality'
import VkBenchmark from '../components/VkBenchmark.vue'
import KuairandBenchmark from '../components/KuairandBenchmark.vue'
import ExperimentRecords from './ExperimentRecords.vue'
import VkResearchNav from '../components/research/VkResearchNav.vue'
import WeeklyStudy from '../components/research/WeeklyStudy.vue'
import RefreshStudy from '../components/research/RefreshStudy.vue'
import ProtectionStudy from '../components/research/ProtectionStudy.vue'
import RerankStudy from '../components/research/RerankStudy.vue'
import QuotaStudy from '../components/research/QuotaStudy.vue'
import RetrievalStudy from '../components/research/RetrievalStudy.vue'
import BudgetStudy from '../components/research/BudgetStudy.vue'
import FusionStudy from '../components/research/FusionStudy.vue'
import CadenceStudy from '../components/research/CadenceStudy.vue'

const vkMode=ref('official')
watch(()=>state.dataset,()=>{vkMode.value='official'})
</script>

<template>
  <template v-if="state.dataset==='vk_lsvd'">
    <VkResearchNav v-model="vkMode"/>
    <VkBenchmark v-show="vkMode==='official'"/>
    <WeeklyStudy v-if="vkMode==='weekly'"/>
    <RefreshStudy v-if="vkMode==='refresh'"/>
    <ProtectionStudy v-if="vkMode==='protection'"/>
    <RerankStudy v-if="vkMode==='rerank'"/>
    <QuotaStudy v-if="vkMode==='quota'"/>
    <RetrievalStudy v-if="vkMode==='retrieval'"/>
    <BudgetStudy v-if="vkMode==='budget'"/>
    <FusionStudy v-if="vkMode==='fusion'"/>
    <CadenceStudy v-if="vkMode==='cadence'"/>
  </template>
  <KuairandBenchmark v-else-if="state.dataset===KUAIRAND_DATASET"/>
  <ExperimentRecords v-else/>
</template>
