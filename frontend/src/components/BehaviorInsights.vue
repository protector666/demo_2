<script setup>
import { computed, ref } from 'vue'
import { Clock3, Repeat2, UsersRound, CalendarRange } from 'lucide-vue-next'
import { useQuery } from '../store'
import { number, percent } from '../api'
import Chart from './Chart.vue'
import DataState from './DataState.vue'
const comparison=ref('halves')
const { data, loading, error, reload }=useQuery('/behavior-insights',()=>({comparison:comparison.value}))
const unit=computed(()=>data.value?.weekly?'周':'日')
const hourOption=computed(()=>({
  grid:{left:12,right:14,top:14,bottom:8,containLabel:true},
  tooltip:{trigger:'axis',renderMode:'richText'},
  xAxis:{type:'category',data:data.value.hours.map(v=>String(v.hour).padStart(2,'0')+' 时'),axisLabel:{interval:3}},
  yAxis:{type:'value',minInterval:1,splitNumber:3},
  series:[{type:'bar',name:'观测行数',barMaxWidth:22,itemStyle:{borderRadius:[4,4,0,0]},data:data.value.hours.map(v=>v.count)}],
}))
const peak=computed(()=>data.value.hours.reduce((a,b)=>a.count>=b.count?a:b))
const metrics=[['views','行为行数',number],['users','活跃用户',number],['avg_watch_time','平均观看秒数',number],
  ['effective_rate','有效观看率',percent],['completion_rate','近似完播率',percent]]
const display=(window,key,format)=>window.periods?format(window[key]):'无观测'
</script>

<template>
  <DataState v-if="error||loading||!data" :loading="loading" :error="error" @retry="reload"/>
  <div v-else-if="!data.rows" class="panel inline-empty">当前筛选没有行为记录，请调整筛选范围。</div>
  <div v-else class="insight-grid">
    <header class="scope-line">
      <strong>{{data.first}} — {{data.last}}</strong>
      <span>{{number(data.periods)}} 个活跃{{unit}} · {{number(data.rows)}} 条观测 · 使用顶部筛选，日志关键词不参与统计</span>
    </header>
    <section class="panel span">
      <div class="signals">
        <div><span><UsersRound :size="15"/>窗口内活跃</span><strong>{{number(data.users)}}</strong><small>按匿名用户 ID 去重</small></div>
        <div><span>样本首次出现</span><strong>{{number(data.new)}}</strong><small>此前出现过 {{number(data.returning)}} 人</small></div>
        <div v-for="v in data.retention" :key="v.gap">
          <span>{{v.gap}} {{unit}}后留存</span><strong>{{percent(v.rate)}}</strong>
          <small>{{v.base?number(v.count)+' / '+number(v.base)+' 位可观察用户':'缺少对应观察期'}}</small>
        </div>
      </div>
      <p class="note">首次出现按同一版本、分类和曝光条件回看，不能推断注册时间。留存只计首次出现在窗口内且目标{{unit}}在窗口内有样本的用户，分子为其中当期再次出现的人数。{{data.prior_observed?'':'窗口前没有更早观测。'}}</p>
    </section>
    <section class="panel">
      <h3><Clock3 :size="17"/>活跃时段 <small>UTC+8</small></h3>
      <template v-if="data.hours.length">
        <p class="caption">{{peak.hour}} 时观测最多 · {{number(peak.count)}} 条，占有时间戳记录的 {{percent(peak.rate)}}</p>
        <Chart :option="hourOption" :height="178" label="按小时统计的行为记录数"/>
      </template>
      <p v-else class="unavailable">仅有{{data.weekly?"周次":"日期"}}信息，无法还原小时分布。</p>
    </section>
    <section class="panel">
      <h3><Repeat2 :size="17"/>重复观看</h3>
      <div class="repeat-rate"><strong>{{percent(data.repeat.rate)}}</strong><span>用户与视频组合<br/>出现至少两次</span></div>
      <div class="track"><i :style="{width:data.repeat.rate*100+'%'}"/></div>
      <p class="caption">{{number(data.repeat.count)}} / {{number(data.repeat.base)}} 对 · 首次以外 {{number(data.repeat_rows)}} 行</p>
      <p class="note">按多条观测计算，单次观看超过视频时长不增加次数。{{data.weekly?'周内没有精确顺序。':''}}</p>
    </section>
    <section class="panel span">
      <h3><CalendarRange :size="17"/>区间对比
        <select v-model="comparison" aria-label="区间对比方式">
          <option value="halves">窗口前半段与后半段</option><option value="previous">上一等长区间与当前窗口</option>
        </select>
      </h3>
      <div class="table-scroll" v-if="data.comparison"><table>
        <thead><tr><th>区间 · 有观测{{unit}}数 / 区间长度</th><th v-for="[key,title] in metrics" :key="key" class="numeric">{{title}}</th></tr></thead>
        <tbody><tr v-for="window in data.comparison" :key="window.start">
          <td>{{window.start}} — {{window.end}}　<small>{{window.periods}} / {{window.length}}</small></td>
          <td v-for="[key,,format] in metrics" :key="key" class="numeric">{{display(window,key,format)}}<small v-if="key==='completion_rate'&&window.periods"> · n={{number(window.completion_base)}}</small></td>
        </tr></tbody>
      </table></div>
      <p v-else class="caption">观察窗口不足以分出两个区间，请更换比较方式或扩大范围。</p>
      <p class="note">{{comparison==='halves'?'两段等长，奇数长度时略去正中间一期。':'保留相同来源、分类和曝光条件，向前取相同长度。'}}有效观看按超过 3 秒的行数占比计算，完播率只计观看比例已知的记录。</p>
    </section>
    <section class="panel">
      <h3>已观测内容偏好 <small>按行数取前 10 类</small></h3>
      <template v-if="data.categories.length">
        <p class="caption">分类 · 观测占比 / 类内有效观看率</p>
        <div v-for="v in data.categories" :key="v.name" class="distribution">
          <span>{{v.name}}</span><div class="track"><i :style="{width:v.rate*100+'%'}"/></div>
          <b>{{percent(v.rate)}} / {{percent(v.effective.rate)}}</b>
        </div>
        <p class="note">观测占比以当前筛选全部行为为分母，受内容供给影响。</p>
      </template>
      <p v-else class="unavailable">该版本没有内容分类，无法计算偏好。</p>
    </section>
    <section class="panel">
      <h3>互动共现 <small>同一条行为记录</small></h3>
      <p class="caption">两项都为真 / 两项标记都已知</p>
      <div class="pairs" v-for="v in data.pairs.slice(0,6)" :key="v.name">
        <span>{{v.name}}</span><small>{{number(v.count)}} / {{number(v.base)}}</small><b>{{percent(v.rate)}}</b>
      </div>
      <p v-if="!data.pairs.length" class="unavailable">没有两项同时已知的互动标记。</p>
      <p class="note">按共现次数显示前六组。未知标记不计为否，共现不能说明因果关系。</p>
    </section>
  </div>
</template>

<style scoped>
.insight-grid {display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;font-variant-numeric:tabular-nums}
.scope-line,.span {grid-column:1/-1}
.scope-line,h3,.signals span,.repeat-rate,.distribution,.pairs {display:flex;align-items:center;gap:9px}
.scope-line,h3 {flex-wrap:wrap}
.scope-line {justify-content:space-between;line-height:1.6;font-size:13px}
.panel {padding:21px;margin:0;min-width:0}
.scope-line span,.caption,.note,small,.signals span,.repeat-rate span {color:var(--muted);font-size:12px;font-weight:400;line-height:1.7}
.signals {display:grid;grid-template-columns:repeat(4,1fr)}
.signals>div {padding:4px 18px;border-left:1px solid var(--border)}
.signals>div:first-child {padding-left:0;border:0}
.signals strong,.repeat-rate strong {display:block;font-size:clamp(23px,2vw,32px);margin:7px 0;letter-spacing:-.04em}
.note {margin:16px 0 0;border-top:1px solid var(--border);padding-top:12px}
h3 {margin:0 0 12px;font-size:16px}
h3 small,h3 select,.pairs small {margin-left:auto}
h3 select {width:auto;max-width:100%;font-size:13px}
.caption {margin:10px 0}
.repeat-rate {gap:18px;margin:15px 0}
.repeat-rate strong {font-size:38px;color:var(--teal)}
.track {height:7px;background:var(--subtle);border-radius:5px;overflow:hidden;flex:1}
.track i {display:block;height:100%;background:var(--teal);border-radius:5px}
.pairs,.distribution {font-size:13px;padding:9px 0}
.distribution span {width:26%;overflow-wrap:anywhere}
.pairs {border-bottom:1px solid var(--border)}
.pairs b {min-width:55px;text-align:right}
.unavailable {padding:44px 12px;background:var(--subtle);border-radius:8px;color:var(--muted);text-align:center;font-size:13px}
@media(max-width:900px){.insight-grid{grid-template-columns:1fr}.signals{grid-template-columns:1fr 1fr;gap:14px}.signals>div{border:0;padding:0}.panel{padding:16px}}
</style>
