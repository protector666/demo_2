<script setup>
import { ref, onMounted, onBeforeUnmount, watch } from 'vue'
import * as echarts from 'echarts/core'
import { LineChart, BarChart, ScatterChart, PieChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendComponent, MarkLineComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { state } from '../store'
import { chartPalette, themeChartOption } from '../chart-theme'
echarts.use([LineChart,BarChart,ScatterChart,PieChart,GridComponent,TooltipComponent,LegendComponent,MarkLineComponent,CanvasRenderer])
const emit = defineEmits(['select'])
const props = defineProps({option:Object, height:{type:[Number,String],default:300}, label:{type:String,default:'数据图表'}})
const element = ref(null)
let chart, observer
function render() {
  if(!chart || !props.option) return
  const palette = chartPalette(getComputedStyle(element.value))
  chart.setOption({
    color:[palette.primary,palette.secondary,palette.third,palette.fourth],
    textStyle:{fontFamily:'Segoe UI, Microsoft YaHei UI, sans-serif',color:palette.muted,fontSize:12},
    animation:!window.matchMedia('(prefers-reduced-motion: reduce)').matches,
    tooltip:{trigger:'axis',renderMode:'richText',backgroundColor:palette.surface,borderColor:palette.border,textStyle:{color:palette.text}},
    ...themeChartOption(props.option,palette),
  }, true)
}
onMounted(() => {chart=echarts.init(element.value); chart.on('click', e=>{if(e.componentType==='series')emit('select',e.dataIndex)}); render(); observer = new ResizeObserver(() => chart?.resize()); observer.observe(element.value)})
watch(() => [props.option,state.dark], render, {deep:true,flush:'post'})
onBeforeUnmount(() => {observer?.disconnect(); chart?.dispose()})
</script>
<template><div ref="element" class="chart" role="img" :aria-label="label" :style="{height:typeof height==='number'?`${height}px`:height}"></div></template>
