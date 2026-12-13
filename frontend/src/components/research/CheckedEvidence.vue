<script setup>
import { computed } from 'vue'
import { Download, ExternalLink } from 'lucide-vue-next'
import { state, useQuery } from '../../store'
import { workspaceHref } from '../../workspace-route'
import DataState from '../DataState.vue'

const {data,loading,error,reload}=useQuery('/research/index',()=>({dataset_id:state.dataset}),false)
const count=computed(()=>data.value?.experiments?.length||0)
</script>
<template>
  <DataState v-if="loading||error" :loading="loading" :error="error" @retry="reload"/>
  <section v-else class="panel evidence-card">
    <div class="panel-heading">
      <div>
        <h2>{{state.dataset==='vk_lsvd'?'VK 官方周次评估':'清华排序实验'}}</h2>
        <p v-if="!data?.available">{{data?.reason}}</p>
        <p v-else-if="count">{{count}} 份实验凭证通过核验，{{data.other_count}} 份历史或待核验记录另列。进入实验详情可按变体下载。</p>
        <p v-else>按官方训练、验证与测试周次划分。报告和证据包对应同一快照。</p>
      </div>
      <div class="actions wrap">
        <a class="btn" :href="workspaceHref('experiments',state.dataset)">查看实验</a>
        <a v-if="data?.report" class="btn" :href="data.report" target="_blank" rel="noopener"><ExternalLink :size="15"/>查看报告</a>
        <a v-if="data?.bundle" class="btn primary" :href="data.bundle"><Download :size="15"/>证据 ZIP</a>
      </div>
    </div>
    <p class="panel-footnote" v-if="data?.snapshot">快照 {{data.version}} · SHA-256 {{data.snapshot}}</p>
  </section>
</template>
