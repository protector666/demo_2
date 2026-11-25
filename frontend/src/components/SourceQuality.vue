<script setup>
import { computed } from 'vue'
import { ShieldAlert, FileCheck2, ChevronRight, Database } from 'lucide-vue-next'
import { state,selectedDataset } from '../store'
import { workspaceHref } from '../workspace-route'
import { sourceQuality,samplingDescription } from '../quality'
const quality=computed(()=>{
  if(state.metadata_error)return {status:'metadata_error',label:'来源状态读取失败',tone:'amber',detail:`${state.metadata_error}。请刷新后再核对当前数据版本。`}
  if(state.metadata_loading&&!selectedDataset.value)return {status:'loading',label:'正在读取来源状态',tone:'quiet',detail:'读取当前数据版本与来源凭证后，再展示核验状态。'}
  return sourceQuality(selectedDataset.value)
})
</script>
<template>
  <section class="source-quality-banner" :class="quality.tone" aria-label="当前数据来源质量">
    <component :is="quality.status==='unavailable'?Database:quality.status==='reconstructed'?FileCheck2:ShieldAlert" :size="20"/>
    <div><div class="source-quality-title"><strong>{{quality.label}}</strong><span v-if="selectedDataset?.version&&selectedDataset.version!=='—'" class="quality-version" :title="selectedDataset.version">{{selectedDataset.version}}</span></div><p>{{quality.detail}}</p><small v-if="selectedDataset?.rows">{{samplingDescription(selectedDataset)}} · {{quality.status==='official_files_verified'?'官方字节已核对，业务真值与曝光完整性未验证':'上游原始数据尚未核验'}}</small></div>
    <a v-if="state.page!=='data'" class="text-btn" :href="workspaceHref('data',state.dataset)">来源与版本 <ChevronRight :size="14"/></a>
  </section>
</template>
