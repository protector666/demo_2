<script setup>
import { ChevronLeft, ChevronRight } from 'lucide-vue-next'
import { number } from '../api'
defineProps({page:Number,total:Number,size:{type:Number,default:20}})
defineEmits(['update:page'])
</script>
<template><div class="pagination"><span>共 {{number(total)}} 条记录</span><div><button class="icon-btn" aria-label="上一页" :disabled="page<=1" @click="$emit('update:page',page-1)"><ChevronLeft :size="16"/></button><span>{{page}} / {{Math.max(1,Math.ceil(total/size))}}</span><button class="icon-btn" aria-label="下一页" :disabled="page*size>=total" @click="$emit('update:page',page+1)"><ChevronRight :size="16"/></button></div></div></template>
