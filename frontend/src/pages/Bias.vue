<script setup>
import { computed,ref,watch } from 'vue'
import { SlidersHorizontal, Info, ArrowUpRight, Timer, FlaskConical } from 'lucide-vue-next'
import {state,useQuery} from '../store'
import {number,percent} from '../api'
import Chart from '../components/Chart.vue'
import DataState from '../components/DataState.vue'
import AblationStudy from '../components/AblationStudy.vue'
import RankingStudy from '../components/RankingStudy.vue'
import MatchedStudy from '../components/MatchedStudy.vue'
import { KUAIRAND_DATASET } from '../quality'
const {data,loading,error,reload}=useQuery('/bias')
const threshold=ref(Math.round(state.threshold*100))
watch(()=>state.threshold,value=>{threshold.value=Math.round(value*100)})
const focus = ref('')
const groups = computed(()=>data.value?.groups||[])
const focused = computed(()=>groups.value.find(g=>g.name===focus.value)||groups.value.find(g=>g.count>0))
function selectGroup(index){focus.value=groups.value[index]?.name||''}
function chooseThreshold(value){threshold.value=Math.round(value*100);state.threshold=value}
const groupOption=computed(()=>({legend:{top:10},grid:{left:47,right:48,top:48,bottom:38},xAxis:{type:'category',data:data.value?.groups?.map(x=>x.name)||[],axisLine:{show:false},axisTick:{show:false}},yAxis:[{type:'value',name:'秒',splitLine:{lineStyle:{color:state.dark?'#29334c':'#edf0f6',type:'dashed'}}},{type:'value',min:0,max:100,axisLabel:{formatter:'{value}%'},splitLine:{show:false}}],series:[{name:'平均观看时长',type:'bar',barMaxWidth:30,data:data.value?.groups?.map(x=>x.avg_watch_time==null?null:+x.avg_watch_time.toFixed(2))||[],itemStyle:{borderRadius:[4,4,0,0],color:'#8983f4'}},{name:'近似完播率',type:'line',yAxisIndex:1,data:data.value?.groups?.map(x=>x.completion_rate==null?null:+(x.completion_rate*100).toFixed(2))||[],symbolSize:7,lineStyle:{width:2.5},itemStyle:{color:'#21a995'}}]}))
const scatterOption=computed(()=>({tooltip:{trigger:'item',renderMode:'richText'},grid:{left:47,right:20,top:25,bottom:48},xAxis:{type:'value',name:'视频时长 / s',nameLocation:'middle',nameGap:30,splitLine:{lineStyle:{color:state.dark?'#29334c':'#edf0f6',type:'dashed'}}},yAxis:{type:'value',name:'观看时长 / s',splitLine:{lineStyle:{color:state.dark?'#29334c':'#edf0f6',type:'dashed'}}},series:[{name:'观看行为',type:'scatter',data:data.value?.scatter?.map(x=>[x.duration,x.watch_time])||[],symbolSize:5,itemStyle:{opacity:0.45,color:'#8179ef'}}]}))
const sensitivityOption=computed(()=>({grid:{left:48,right:20,top:17,bottom:36},xAxis:{type:'category',data:data.value?.thresholds?.map(x=>`${Math.round(x.threshold*100)}%`)||[],axisLine:{show:false},axisTick:{show:false}},yAxis:{type:'value',min:0,max:100,axisLabel:{formatter:'{value}%'},splitLine:{lineStyle:{color:state.dark?'#29334c':'#edf0f6',type:'dashed'}}},series:[{name:'近似完播率',type:'line',data:data.value?.thresholds?.map(x=>x.completion_rate==null?null:+(x.completion_rate*100).toFixed(2))||[],symbolSize:7,lineStyle:{width:3,color:'#21a995'},itemStyle:{color:'#21a995'},areaStyle:{color:'rgba(33,169,149,.08)'}}]}))
</script>
<template>
 <section class="bias-intro">
   <div class="bias-question">
     <span class="metric-icon purple"><FlaskConical :size="22"/></span>
     <div><h2>观看时长与完播率</h2><p>调整阈值会同步更新概览、画像与报表中的近似完播率。</p></div>
   </div>
   <div class="threshold-control">
     <label for="threshold">近似完播阈值 <strong>{{threshold}}%</strong></label>
     <div class="slider">
       <span>50%</span>
       <input id="threshold" type="range" min="50" max="100" step="5" v-model.number="threshold"
         :aria-valuetext="threshold+'%'" @change="chooseThreshold(threshold/100)"/>
       <span>100%</span>
     </div>
   </div>
 </section>
 <DataState v-if="loading||error||!data" :loading="loading" :error="error" @retry="reload"/>
 <template v-else>
   <section class="coverage-line" aria-label="视频时长分组口径">
     <span>筛选观测 <b>{{number(data.total_rows)}}</b></span>
     <span>已分组 <b>{{number(data.grouped_rows)}}</b></span>
     <span>缺少视频时长，已排除 <b>{{number(data.missing_duration)}}</b></span>
     <span>散点 {{number(data.scatter.length)}} 条，最多 700 条</span>
   </section>
   <div class="two-column"><section class="panel"><div class="panel-heading"><div><h2>不同时长视频的观看表现</h2><p>同时观察观看秒数与近似完播率</p></div><Timer :size="19" class="muted"/></div><Chart @select="selectGroup" :option="groupOption" :height="310" label="各视频时长分组的平均观看秒数与近似完播率"/>
    <div v-if="focused" class="group-info">
      <select :value="focused.name" @change="focus=$event.target.value" aria-label="查看时长分组">
        <option v-for="g in groups" :key="g.name" :value="g.name">{{g.name}}</option>
      </select>
      <span>{{number(focused.count)}} 条</span><span>平均观看 <b>{{number(focused.avg_watch_time)}} s</b></span>
      <span>近似完播 <b>{{percent(focused.completion_rate)}}</b></span>
    </div></section><section class="panel"><div class="panel-heading"><div><h2>视频时长与观看时长</h2><p>相关系数 {{data.correlation==null?'—':Number(data.correlation).toFixed(3)}} · 相关不等于因果</p></div><span class="pill quiet">抽样散点</span></div><Chart :option="scatterOption" :height="310" label="视频时长与用户观看时长散点图"/></section></div><div class="dashboard-bottom-grid"><section class="panel"><div class="panel-heading"><div><h2>阈值敏感性分析</h2><p>同一批日志，改变完播定义后指标如何变化</p></div><SlidersHorizontal :size="18" class="muted"/></div><Chart :option="sensitivityOption" :height="255" label="不同观看比例阈值下的近似完播率" @select="i=>chooseThreshold(data.thresholds[i].threshold)"/>
     <div class="threshold-presets" role="group" aria-label="切换近似完播阈值">
       <button v-for="row in data.thresholds" :key="row.threshold" :aria-pressed="row.threshold===state.threshold"
         @click="chooseThreshold(row.threshold)">{{Math.round(row.threshold*100)}}%</button>
     </div></section><section class="panel"><div class="panel-heading"><div><h2>研究解释与边界</h2><p>把指标差异转化为可验证的问题</p></div><Info :size="18" class="purple-text"/></div><div class="research-explanations"><p v-for="(note,index) in data.notes" :key="index"><span>{{index+1}}</span>{{note}}</p><p v-if="!data.notes?.length"><span><Info :size="13"/></span>分组结果是描述性统计，不能证明视频长度对观看行为的因果作用。</p></div></section></div><section class="panel"><div class="panel-heading"><div><h2>时长分组统计</h2><p>保留每组样本量，避免把小样本波动当作稳定规律</p></div></div><div class="table-scroll"><table><thead><tr><th>视频时长组</th><th class="numeric">交互量</th><th class="numeric">平均视频时长</th><th class="numeric">平均观看时长</th><th class="numeric">近似完播率</th><th class="numeric">点赞率</th><th class="numeric">平均观看比例（含重播）</th></tr></thead><tbody><tr v-for="group in data.groups" :key="group.name" :class="{focused:focused?.name===group.name}"><td><strong>{{group.name}}</strong></td><td class="numeric">{{number(group.count)}}</td><td class="numeric">{{number(group.avg_duration)}} s</td><td class="numeric">{{number(group.avg_watch_time)}} s</td><td class="numeric">{{percent(group.completion_rate)}}<small class="cell-subtitle">{{number(group.completion_denominator)}} 条可计算</small></td><td class="numeric">{{percent(group.like_rate)}}<small class="cell-subtitle">{{number(group.like_denominator)}} 条已知</small></td><td class="numeric">{{group.normalized_watch==null?'—':Number(group.normalized_watch).toFixed(3)}}</td></tr></tbody></table></div></section></template>
 <RankingStudy v-if="state.dataset==='shortvideo'" duration/>
 <details v-if="state.dataset==='shortvideo'" class="fold">
   <summary>训练标签对照研究 · 使用冻结样本，不受上方筛选影响</summary>
   <MatchedStudy/>
   <AblationStudy/>
 </details>
</template>

<style scoped>
.app .bias-intro {gap:16px;padding:16px var(--panel-pad);background:var(--surface);margin-bottom:var(--gap)}
.bias-intro .threshold-control {width:clamp(235px,28%,365px)}
.threshold-control label {font-size:13px}
.slider {display:flex;gap:10px;align-items:center;font-size:12px;color:var(--muted)}
.slider input {margin:0;height:26px;min-width:0;cursor:pointer}
@media(max-width:980px) {.bias-intro .threshold-control {width:100%}}
.group-info,.threshold-presets {display:flex;gap:8px 14px;flex-wrap:wrap;align-items:center;margin:8px 18px 16px;font-size:13px;color:var(--muted)}
.group-info select,.threshold-presets button {background:var(--surface);border-radius:7px;border:1px solid var(--border);color:var(--text);padding:6px 9px}
.threshold-presets {gap:6px}
.threshold-presets button[aria-pressed=true],.focused {background:var(--accent-soft);color:var(--accent)}
</style>
