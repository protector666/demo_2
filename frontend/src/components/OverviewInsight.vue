<script setup>
import { computed, ref, watch } from 'vue'
import { ArrowUpRight, AudioLines, RotateCw, ChevronDown, UsersRound } from 'lucide-vue-next'
import { state, useQuery, navigateWorkspace } from '../store'
import { assessChange, contributionNote, evidenceNote, insightMetrics, periodSpan } from '../overview-insight'
import { supportText } from './changes/diagnostics'
import { value, fraction, formula } from './changes/format'

const props = defineProps({snapshot:{type:Object,required:true}})
const metric = computed(()=>state.changeMetric)
const selected = ref(0)
const {data,loading,error,reload} = useQuery('/change-analysis',()=>({
  metric:metric.value, group_by:'duration', comparison:'auto', expected_version:props.snapshot.version,
}))
const result = computed(()=>assessChange(data.value,props.snapshot,metric.value))
const ready = computed(()=>!loading.value && !error.value && !result.value.reason)
const selectedRow = computed(()=>result.value.groups?.[selected.value])
const unit = computed(()=>metric.value==='avg_watch_time'?'秒':'个百分点')
const amount = n => value(n,metric.value,true).split(' ')[0]
watch(data,()=>{selected.value=0},{flush:'sync'})
function inspect() {
  navigateWorkspace('behaviors', state.dataset, {
    behaviorTab:'changes',changeMetric:metric.value,changeGroup:'duration',changeMode:'auto',
  })
}
</script>

<template>
  <section class="pulse-insight" aria-label="本期洞察" :aria-busy="loading"
    :data-state="loading?'loading':error?'error':ready?'ready':'limited'">
    <div class="signal">
      <div class="signal-head">
        <h2><AudioLines :size="20"/>本期洞察</h2>
        <label>
          <select aria-label="洞察指标" v-model="state.changeMetric">
            <option v-for="(label,key) in insightMetrics" :key="key" :value="key">{{label}}</option>
          </select>
          <ChevronDown :size="14"/>
        </label>
      </div>
      <template v-if="ready">
        <div class="shift" aria-live="polite">
          <b>{{amount(data.delta)}}</b> {{unit}}
          <span>{{data.mode==='previous'?'较上一期':'后段对比前段'}}</span>
        </div>
        <div class="windows">
          <div v-for="win in data.windows" :key="win.start">
            <span>{{periodSpan(win)}}</span>
            <strong>{{value(win.value,metric)}}</strong>
            <small>{{fraction(win,metric)}}</small>
          </div>
        </div>
        <div class="window-note">
          {{metric==='completion_rate'?'完播阈值 '+ +(data.filters.completion_threshold*100).toFixed(6)+'%':'按有效观测计算'}}
          · {{result.odd?'中间一'+(data.source.weekly?'周':'天')+'仅计入全期':'两期等长'}} · 描述性比较
        </div>
      </template>
      <div v-else class="placeholder" role="status">
        {{loading?'正在核对两期样本…':error?'暂时无法读取变化':'暂无可靠的对比'}}
      </div>
    </div>
    <div class="impact">
      <div class="impact-head">
        <h2>{{ready||loading?'视频时长组贡献':'比较条件'}} <small v-if="ready">单位为{{unit}}</small></h2>
        <button class="text-btn" @click="inspect">查看变化分析 <ArrowUpRight :size="15"/></button>
      </div>
      <template v-if="ready">
        <div class="contributions-list" role="group" aria-label="选择时长组查看贡献分解">
          <button v-for="(group,i) in result.groups" :key="group.label"
            :aria-pressed="selected===i" @click="selected=i" :class="{negative:group.contribution<0}">
            <span>{{group.label}}</span>
            <i aria-hidden="true"><b :style="{width:group.width+'%'}"/></i>
            <strong>{{amount(group.contribution)}}</strong>
          </button>
        </div>
        <p class="explain" aria-live="polite">
          <strong>{{selectedRow.label}}</strong>　{{contributionNote(selectedRow,metric)}}
        </p>
      </template>
      <div v-else-if="loading" class="skeleton-lines" aria-hidden="true"><i/><i/><i/></div>
      <div v-else class="limit">
        <p :role="error?'alert':'status'">{{error||result.reason}}</p>
        <button v-if="error" class="btn" @click="reload"><RotateCw :size="14"/>重试洞察</button>
        <p v-else>仍可在下方查看当前范围的指标和趋势。</p>
      </div>
    </div>
    <details v-if="ready" class="evidence">
      <summary>
        <UsersRound :size="16"/>
        <span>{{evidenceNote(data)}}</span>
        <strong>计算依据 <ChevronDown :size="14"/></strong>
      </summary>
      <div>
        <p>{{formula(data)}}。上方两期均列出分子与分母。全期指标包括整个筛选范围。</p>
        <p>各时长组的分子除以当期全体分母，后期减前期得到该组贡献。按两期平均权重分解，未舍入的分项合计等于总变化。</p>
        <p v-if="data.diagnostics?.paired?.shared">共同用户只保留两期均有有效观测的用户，先算每人变化，再等权平均。与上方按观测汇总的口径不同，均不能说明因果关系。</p>
        <p v-if="data.diagnostics?.exposure_days?.length">{{supportText(data.diagnostics.exposure_days)}}</p>
      </div>
    </details>
  </section>
</template>

<style scoped>
.pulse-insight {display:grid;grid-template-columns:minmax(362px, .84fr) 1.16fr;margin-bottom:var(--gap);background:var(--surface);border:1px solid var(--border);border-radius:var(--round);overflow:hidden;box-shadow:var(--elevation)}
.signal,.impact {display:flex;flex-direction:column;justify-content:space-between;padding:16px var(--panel-pad);min-height:226px;gap:6px}
.signal {background:linear-gradient(112deg,#112e54,#174574);color:#deebff}
.signal-head,.impact-head,.pulse-insight h2,.shift,.windows {display:flex;align-items:center;gap:10px}
.signal-head,.impact-head {justify-content:space-between}
.signal h2 {color:#fff}
.signal-head h2 svg:first-child {color:#6ef1d5}
.signal-head label {position:relative}
.signal-head label svg {position:absolute;right:9px;top:50%;transform:translateY(-50%);pointer-events:none}
.signal-head select {appearance:none;border:1px solid #ffffff48;border-radius:8px;background:#ffffff0d;padding:5px 28px 5px 10px;color:white;font-size:13px;cursor:pointer}
.signal-head select:focus-visible {outline-color:#73eed8}
.signal-head option {color:var(--text);background:var(--surface)}
.shift {font-size:14px;align-items:baseline;flex-wrap:wrap}
.shift b {font:650 clamp(30px,2.6vw,42px)/1.15 var(--font-data);letter-spacing:-1px;color:white}
.shift span {font-size:12px;color:#c5daf8}
.windows {position:relative;align-items:stretch;gap:20px}
.windows>div {display:grid;flex:1;gap:2px;font-size:12px;line-height:1.35}
.windows>div+div {border-left:1px solid #ffffff40;padding-left:18px}
.windows strong {color:white;font-size:19px}
.windows small,.window-note {font-size:12px;color:#c8ddfa}
.window-note {border-top:1px solid #ffffff30;padding-top:8px}
.impact-head small {font-size:12px;font-weight:400;color:var(--muted)}
.contributions-list {display:grid;gap:2px}
.contributions-list button {--tone:var(--teal);display:grid;grid-template-columns:118px 1fr minmax(58px,max-content);gap:10px;align-items:center;font-size:13px;text-align:left;color:var(--text);border:0;background:none;border-radius:6px;padding:5px 10px}
.contributions-list .negative {--tone:var(--rose)}
.contributions-list button:hover {background:var(--subtle)}
.contributions-list button[aria-pressed=true] {background:var(--accent-soft);box-shadow:inset 3px 0 var(--accent);font-weight:600}
.contributions-list strong {text-align:right;color:var(--tone)}
.contributions-list i {position:relative;height:100%}
.contributions-list i::before {content:"";position:absolute;inset:-7px auto -7px 50%;width:1px;background:var(--muted);opacity:.6}
.contributions-list b {position:absolute;left:50%;top:calc(50% - 4px);height:8px;border-radius:0 3px 3px 0;background:var(--tone)}
.negative i b {left:auto;right:50%;border-radius:3px 0 0 3px}
.explain,.limit {margin:0;color:var(--muted);line-height:1.65;font-size:13px;overflow-wrap:anywhere}
.explain {border-top:1px solid var(--border);padding-top:8px}
.explain strong {color:var(--text)}
.placeholder,.limit,.skeleton-lines {margin-block:auto}
.evidence {grid-column:1/-1;border-top:1px solid var(--border);font-size:13px;color:var(--muted);line-height:1.55}
.evidence summary {display:flex;align-items:center;gap:9px;padding:10px var(--panel-pad);list-style:none}
.evidence summary:hover,.evidence[open] {background:var(--subtle)}
.evidence summary>svg {flex:none;color:var(--teal)}
.evidence strong {display:flex;align-items:center;gap:6px;margin-left:auto;white-space:nowrap;color:var(--accent);font-weight:600}
.evidence[open] strong svg {transform:rotate(180deg)}
.evidence div {padding:0 var(--panel-pad) 10px}
.evidence p {margin:0 0 4px}
.pulse-insight[data-state=loading] {min-height:280px}
.pulse-insight:is([data-state=limited],[data-state=error]) :is(.signal,.impact) {min-height:124px;justify-content:flex-start}
.placeholder {color:#e0edff;font-size:15px;font-weight:600}
.limit p {margin:3px 0}
.limit .btn {margin-top:6px}
.contributions-list button:focus-visible,.evidence summary:focus-visible {outline-offset:-2px}
@media(max-width:1180px){
  .impact-head small {font-size:11px}
  .impact-head h2 {font-size:14px;gap:5px}
  .windows {gap:8px}
  .windows>div+div {padding-left:8px}
  .impact-head .text-btn {font-size:12px}
  .impact,.signal {padding-inline:15px}
}
@media(max-width:960px){.pulse-insight {grid-template-columns:1fr}}
</style>
