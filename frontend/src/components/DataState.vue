<script setup>
import { Database, RefreshCw, AlertCircle, ArrowUpFromLine } from 'lucide-vue-next'
import { navigateWorkspace } from '../store'
defineProps({loading:Boolean,error:String,empty:Boolean})
defineEmits(['retry'])
</script>
<template>
  <div v-if="loading" class="loading-state" role="status"><RefreshCw :size="22" class="spinning"/><span>正在读取分析结果…</span><div class="skeleton-lines"><i></i><i></i><i></i></div></div>
  <div v-else-if="error || empty" class="empty-state" :class="{failed:error}" :role="error?'alert':'status'"><component :is="error ? AlertCircle : Database" :size="36"/><h3>{{ error ? '暂时无法展示数据' : '还没有可分析的数据' }}</h3><p>{{ error || '导入行为日志后，开始探索用户行为与推荐表现。' }}</p><div class="actions"><button class="btn" :class="{primary:error}" @click="$emit('retry')"><RefreshCw :size="15"/>重新读取</button><button v-if="!error" class="btn primary"  @click="navigateWorkspace('data')"><ArrowUpFromLine :size="15"/>前往数据管理</button></div></div>
</template>

<style scoped>
.failed>svg {color:var(--rose)}
.failed p {overflow-wrap:anywhere;max-width:62ch}
</style>
