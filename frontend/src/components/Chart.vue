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
const motion = window.matchMedia('(prefers-reduced-motion: reduce)')
let chart, observer
function render() {
  if(!chart || !props.option) return
  const palette = chartPalette(getComputedStyle(element.value))
  chart.setOption({
    color:[palette.primary,palette.secondary,palette.third,palette.fourth],
    textStyle:{fontFamily:'Segoe UI, Microsoft YaHei UI, sans-serif',color:palette.muted,fontSize:12},
    ...themeChartOption(props.option,palette),
    animation:!motion.matches && props.option.animation !== false,
  }, true)
}
function savePNG(title,scope,version) {
  if(!chart||!element.value?.clientWidth)return
  const style=getComputedStyle(element.value)
  const source=chart.renderToCanvas({pixelRatio:2,backgroundColor:style.getPropertyValue('--surface').trim()})
  const canvas=document.createElement('canvas')
  canvas.width=Math.max(source.width,1100)
  const ctx=canvas.getContext('2d')
  ctx.font='24px "Microsoft YaHei", sans-serif'
  const lines=[]
  let current=''
  for(const c of scope){
    if(ctx.measureText(current+c).width>canvas.width-72){lines.push(current);current=''}
    current+=c
  }
  lines.push(current)
  const top=84+36*lines.length
  canvas.height=source.height+top+68
  ctx.fillStyle=style.getPropertyValue('--surface').trim()
  ctx.fillRect(0,0,canvas.width,canvas.height)
  ctx.fillStyle=style.getPropertyValue('--text').trim()
  ctx.font='bold 32px "Microsoft YaHei", sans-serif'
  ctx.fillText(title,36,50)
  ctx.font='24px "Microsoft YaHei", sans-serif'
  lines.forEach((line,i)=>ctx.fillText(line,36,94+36*i))
  ctx.drawImage(source,(canvas.width-source.width)/2,top)
  ctx.fillText('PulseLens · '+version,36,canvas.height-25)
  const a=document.createElement('a')
  a.href=canvas.toDataURL('image/png')
  a.download='PulseLens_'+version+'_trend.png'
  a.click()
}
defineExpose({savePNG})
onMounted(() => {
  motion.addEventListener('change',render)
  chart = echarts.init(element.value)
  chart.on('click', event=>{
    if (event.componentType==='series') emit('select',event.dataIndex)
  })
  render()
  observer = new ResizeObserver(()=>chart?.resize())
  observer.observe(element.value)
})
watch(() => [props.option,state.dark], render, {deep:true,flush:'post'})
onBeforeUnmount(() => {
  motion.removeEventListener('change',render)
  observer?.disconnect()
  chart?.dispose()
})
</script>
<template><div ref="element" class="chart" role="img" :aria-label="label" :style="{height:typeof height==='number'?`${height}px`:height}"></div></template>
