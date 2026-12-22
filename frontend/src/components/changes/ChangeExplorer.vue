<script setup>
import { computed, ref, watch } from 'vue'
import { ArrowRight, FileChartColumn, ChevronDown } from 'lucide-vue-next'
import { number } from '../../api'
import { useQuery } from '../../store'
import { useDialogFocus } from '../dialog'
import DataState from '../DataState.vue'
import ChangeFilters from './ChangeFilters.vue'
import ChangeDetails from './ChangeDetails.vue'
import DiagnosticsPanel from './DiagnosticsPanel.vue'
import TrendPlot from './TrendPlot.vue'
import { anomalyRule, dimensions, formula, fraction, metrics, modes, range, status, value, warning } from './format'
import { settings, switchPage } from './scope'

const {data,loading,error,reload} = useQuery('/change-analysis', settings)
const selection = ref(null), expanded = ref(false)
const scale = computed(()=>data.value?.groups.reduce((max,row)=>Math.max(max, Math.abs(row.contribution)),0)||1)
const flagged = computed(()=>data.value?.trend.filter(p=>p.flag)||[])
const groups = computed(()=>expanded.value ? data.value.groups : data.value.groups.slice(0,8))
const sides = ['before','after']
function drill(i,group) {
  selection.value = {title:[group,range(data.value.windows[i])].filter(Boolean).join(' · '), params:{side:sides[i],group}}
}
function pairedDrill(i) {
  selection.value = {title:'共同有效用户 · '+range(data.value.windows[i]),params:{side:sides[i],paired:true}}
}
function period(point) {
  selection.value = {title:point.period+' · '+status(point),params:{side:'period',period:point.period}}
}
useDialogFocus(()=>!!selection.value,()=>{selection.value=null})
watch(loading,()=>{selection.value=null;expanded.value=false})
</script>
<template>
  <section class="panel change-view">
    <ChangeFilters>
      <button class="btn primary" :disabled="loading||!!error||!data?.rows" @click="switchPage(true)">
        <FileChartColumn :size="16"/>生成分析报告
      </button>
    </ChangeFilters>
    <DataState v-if="loading||error" :loading="loading" :error="error" @retry="reload"/>
    <div v-else-if="!data?.rows" class="empty-state">
      <h3>所选范围没有观测记录</h3><p>请调整时间或筛选条件，缺失观测不会按零计算。</p>
    </div>
    <template v-else>
      <div class="change-grid">
        <div class="comparison">
          <div class="comparison-title"><h2>{{ metrics[data.metric] }}变化</h2><span>{{ modes[data.mode] }} · {{ number(data.rows) }} 条观测</span></div>
          <div class="difference">{{ data.delta===null?'暂无可比数据':value(data.delta,data.metric,true) }}</div>
          <div class="pair" v-if="data.windows.length">
            <template v-for="(win,i) in data.windows" :key="win.start">
              <ArrowRight v-if="i" :size="18"/>
              <button :disabled="!win.rows" @click="drill(i)" :aria-label="(i?'对比期':'基准期')+'复算'">
                <span>{{ i?'对比期':'基准期' }} · {{ win.observed }}/{{ win.length }} {{ data.source.weekly?'周':'天' }}</span>
                <strong>{{ value(win.value,data.metric) }}</strong>
                <span>{{ range(win) }}</span>
                <small>{{ fraction(win,data.metric) }}</small>
              </button>
            </template>
          </div>
          <p class="notice" v-if="warning(data)">{{ warning(data) }}</p>
        </div>
        <TrendPlot :data="data" :key="data.fingerprint" @drill="period"/>
      </div>
      <div class="method">
        <span>{{ formula(data) }}。{{ data.mode==='halves'&&data.length%2===1&&data.length>1?'中间一期只计入趋势。':'' }}日志搜索词不参与筛选。</span>
        <span>点击区间、数据点或下表数值复算</span>
      </div>
    </template>
  </section>

  <template v-if="!loading&&!error&&data?.rows">
    <DiagnosticsPanel v-if="data.diagnostics" :data="data" @paired="pairedDrill"/>
    <section v-if="groups.length" class="panel change-view">
      <div class="panel-heading">
        <div><h2>分组贡献 · {{ dimensions[data.group_by] }}</h2>
          <p>{{ data.metric==='views'?'各组播放量之差。':'各组分子分别除以当期全体分母，再用对比期减基准期。' }}按绝对贡献排序，未舍入的贡献合计等于总变化。</p>
        </div>
      </div>
      <div class="table-scroll" tabindex="0" aria-label="分组贡献和样本量">
        <table class="mass">
          <thead><tr><th>{{ dimensions[data.group_by] }}</th><th>基准期</th><th>对比期</th><th><div class="axis-label"><span>负贡献</span><span>0</span><span>正贡献</span></div></th><th>变化贡献</th></tr></thead>
          <tbody>
            <tr v-for="(row,index) in groups" :key="row.label">
              <td><strong>{{ row.label }}</strong>
                <small class="notice" v-if="row.before.small||row.after.small">{{ !row.before.rows||!row.after.rows?'仅一期有记录':'样本不足' }}</small>
              </td>
              <td v-for="(side,i) in sides" :key="side">
                <button type="button" :disabled="!row[side].rows" class="drill-cell" @click="drill(i,row.label)"
                  :aria-label="row.label+(i?'对比期':'基准期')+'复算'">
                  {{ value(row[side].value,data.metric) }}
                  <small>{{ fraction(row[side],data.metric) }}</small>
                </button>
              </td>
              <td><div class="balance"><i :class="{negative:row.contribution<0}" :style="{width:Math.abs(row.contribution)/scale*49+'%'}"></i></div></td>
              <td><strong>{{ value(row.contribution,data.metric,true) }}</strong>
                <template v-if="data.diagnostics?.decomposition">
                  <small v-if="data.diagnostics.decomposition.rows[index].within==null">无可比分母</small>
                  <template v-else>
                    <small>组内 {{ value(data.diagnostics.decomposition.rows[index].within,data.metric,true) }}</small>
                    <small>结构 {{ value(data.diagnostics.decomposition.rows[index].mix,data.metric,true) }}</small>
                  </template>
                </template>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <button class="show-all" v-if="data.groups.length>8" @click="expanded=!expanded" :aria-expanded="expanded">
        {{ expanded?'收起分组':'展开全部 '+number(data.groups.length)+' 个分组' }}<ChevronDown :size="15"/>
      </button>
    </section>

    <section class="panel change-view">
      <div class="panel-heading">
        <div><h2>异常复核</h2><p>{{ anomalyRule(data) }}</p></div>
      </div>
      <div class="anomalies">
        <strong>{{ data.trend.filter(p=>p.flag!=null).length }} / {{ data.length }} 期可判定 · {{ flagged.length }} 期标记</strong>
        <span v-if="data.trend.some(p=>p.flag==null&&!p.small)">部分时期历史不足，未判定异常。</span>
        <button v-for="point in flagged" :key="point.period" class="btn" @click="period(point)">
          {{ point.period }}　{{ value(point.value-point.baseline,data.metric,true) }}
        </button>
      </div>
      <details>
        <summary>查看逐期数据与判断依据（{{ data.trend.length }} 期有观测）</summary>
        <div class="table-scroll" tabindex="0" aria-label="逐期数据与异常判定">
          <table><thead><tr><th>观测期</th><th>{{ metrics[data.metric] }}</th><th>样本数</th><th>参照期数</th><th>中位数</th><th>偏离阈值</th><th>判断</th></tr></thead>
            <tbody><tr v-for="p in data.trend" :key="p.period">
              <td><button class="text-btn" @click="period(p)">{{ p.period }}</button></td>
              <td>{{ value(p.value,data.metric) }}</td><td>{{ number(p.denominator) }}</td><td>{{ p.history_count }}</td>
              <td>{{ value(p.baseline,data.metric) }}</td><td>{{ value(p.cutoff,data.metric,true).replace('+','') }}</td><td>{{ status(p) }}</td>
            </tr></tbody>
          </table>
        </div>
      </details>
    </section>
    <ChangeDetails v-if="selection" :analysis="data" :selection="selection" @close="selection=null"/>
  </template>
</template>

<style scoped>
.change-view{font-variant-numeric:tabular-nums;container-type:inline-size}
.change-view .panel-heading{padding-bottom:16px}
.change-grid{display:grid;grid-template-columns:minmax(380px,1fr) minmax(300px,1.1fr);gap:5%;padding:24px var(--panel-pad)}
.comparison-title,.method,.axis-label,.anomalies,.show-all{display:flex;align-items:center;justify-content:space-between;gap:10px}
.comparison-title span,.method,.change-view small,.pair span{font-size:12px;color:var(--muted);line-height:1.65}
.difference{color:var(--accent);font-weight:650;letter-spacing:-.035em;font-size:clamp(25px,3cqw,38px);margin:10px 0}
.pair{display:grid;grid-template-columns:1fr auto 1fr;align-items:center;gap:10px;color:var(--muted)}
.pair button{display:grid;gap:2px;background:transparent;color:var(--text);padding:0;border:0;text-align:left}
.pair strong{font-size:21px;font-weight:630}
.pair button:enabled:hover strong,.drill-cell:enabled:hover{text-decoration:underline;color:var(--accent)}
.change-view .notice{color:var(--amber);font-size:13px;margin:7px 0 0}
.method{background:var(--subtle);padding:11px var(--panel-pad);flex-wrap:wrap;border-top:1px solid var(--border)}
.change-view .mass td:not(:first-child),.mass th:not(:first-child){text-align:right}
.mass td{padding-block:9px}
.mass td:first-child{max-width:230px;overflow-wrap:anywhere;white-space:normal}
.mass small{display:block}
.mass th:nth-child(4){width:31%;min-width:180px}
.drill-cell{background:none;border:0;color:var(--accent);font-weight:600;text-align:right;padding:0}
.drill-cell small{font-weight:400}
.balance{position:relative;height:18px;background:linear-gradient(to right,transparent calc(50% - .5px),var(--border) 0 calc(50% + .5px),transparent 0)}
.balance i{position:absolute;top:5px;left:50%;height:8px;border-radius:0 4px 4px 0;background:var(--chart-2)}
.balance i.negative{left:auto;right:50%;border-radius:4px 0 0 4px;background:var(--chart-1)}
.anomalies,.show-all{flex-wrap:wrap;justify-content:flex-start;padding:0 var(--panel-pad) 16px;font-size:13px}
.change-view summary,.show-all{padding:14px var(--panel-pad);color:var(--accent);cursor:pointer;font-size:13px;border-top:1px solid var(--border)}
.show-all{background:none;width:100%;justify-content:center;border-inline:none;border-bottom:none}
@container (max-width:780px){.change-grid{grid-template-columns:1fr;gap:20px}}
</style>
