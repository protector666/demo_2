<script setup>
import { computed,ref } from 'vue'
import { state,useQuery } from '../store'
import { number,algorithmLabel } from '../api'
import { intervalText,percentagePoints,rankingPercent } from '../experiments'
import DataState from './DataState.vue'

const props=defineProps({duration:Boolean})
const {data,loading,error,reload}=useQuery('/ranking-study',()=>({dataset_id:state.dataset}),false)
const group=ref('all'),metric=ref('ndcg')
const labels={hybrid_q50:'校准 · P50',hybrid_q75:'校准 · P75',hybrid_q90:'校准 · P90',diverse_q75:'P75 + 重排'}
const buckets=[['short','≤ 15 秒'],['medium','15 秒以上至 60 秒'],['long','> 60 秒'],['unknown','时长未知']]
const share=(n,d)=>d?(100*n/d).toFixed(2)+'%':'—'
const decimal=v=>v==null?'—':v.toFixed(3)
const rows=computed(()=>{
  const report=data.value
  if(!report?.available)return []
  const keys=props.duration?['hybrid','hybrid_q50','hybrid_q75','hybrid_q90','diverse_q75']:
    ['popularity','itemknn','hybrid','lightgbm_rank','diverse']
  return keys.map(key=>{
    const model=report.models[key]
    return {...model,key,label:labels[key]||algorithmLabel(key),g:model.groups[group.value],diff:model.paired[metric.value]}
  })
})
const max=computed(()=>Math.max(1e-8,...rows.value.map(r=>r.test.ci95[metric.value][1])))
const headline=computed(()=>rows.value[0]?.g)
</script>

<template>
  <section class="panel rank-study">
    <DataState v-if="loading||error" :loading="loading" :error="error" @retry="reload"/>
    <p v-else-if="!data?.available">{{data?.reason}}</p>
    <template v-else>
      <header>
        <div><small>清华 ShortVideo · 冻结样本 · Top {{data.k}}</small>
          <h2>{{duration?'时长校准如何改变推荐机会？':'同一候选目录下的排序效果'}}</h2>
        </div>
        <div v-if="duration" class="switch" aria-label="训练活跃度">
          <button v-for="[key,label] in [['all','全部用户'],['low','低活跃'],['high','高活跃']]" :key="key" :aria-pressed="group===key" @click="group=key">{{label}}</button>
        </div>
        <div v-else class="switch" aria-label="排序指标">
          <button v-for="key in ['ndcg','recall']" :key="key" :aria-pressed="metric===key" @click="metric=key">{{key==='ndcg'?'NDCG':'Recall'}}@{{data.k}}</button>
        </div>
      </header>
      <div class="summary">
        <span>测试用户 <b>{{number(headline.users)}}</b> 位</span>
        <span>有效目标 <b>{{number(headline.targets)}}</b> 个</span>
        <span>榜单位置 <b>{{number(headline.slots)}}</b> 个</span>
        <span>训练目录 <b>{{number(data.catalog)}}</b> 个视频</span>
      </div>
      <template v-if="duration">
        <p>以测试用户在训练期的事件数中位数 {{data.median_events}} 为界，低活跃含等于中位数的用户。每个色段表示该时长占全部榜单位置的比例。</p>
        <div class="legend"><span v-for="[key,label] in buckets" :key="key"><i :class="key"/>{{label}}</span></div>
        <div v-for="r in rows" :key="r.key" class="viz">
          <strong>{{r.label}}</strong>
          <div class="segments"><span v-for="[key,label] in buckets" :key="key" :class="key" :style="{width:share(r.g.counts[key],r.g.slots)}"
            :title="label+' · '+number(r.g.counts[key])+' / '+number(r.g.slots)">{{r.g.counts[key]/r.g.slots>.125?share(r.g.counts[key],r.g.slots):''}}</span></div>
        </div>
        <div class="table-scroll"><table>
          <thead><tr><th>训练方案</th><th>短视频</th><th>中视频</th><th>长视频</th><th>未知</th><th>命中用户</th><th>NDCG@10</th><th>类别多样性</th><th>作者去重率</th></tr></thead>
          <tbody><tr v-for="r in rows" :key="r.key"><td>{{r.label}}</td>
            <td v-for="[key] in buckets" :key="key">{{number(r.g.counts[key])}}</td>
            <td>{{r.g.hits}}</td><td>{{rankingPercent(r.g.ndcg)}}</td><td>{{decimal(r.g.category_ild)}}</td><td>{{share(r.g.author_unique_ratio,1)}}</td></tr></tbody>
        </table></div>
        <p>榜单位置不等于线上曝光。训练目录中，短视频占 {{share(data.supply.short,data.catalog)}}，长视频占 {{share(data.supply.long,data.catalog)}}。阈值改变了训练正例数量，不能把变化全部归因于消除偏差。</p>
      </template>
      <template v-else>
        <p>圆点为用户平均值，横线为 95% 区间。右侧统计至少命中一个目标的用户数。</p>
        <div v-for="r in rows" :key="r.key" class="viz">
          <strong>{{r.label}}</strong>
          <div class="measure">
            <i :style="{left:share(r.test.ci95[metric][0],max),width:share(r.test.ci95[metric][1]-r.test.ci95[metric][0],max)}"/>
            <b :style="{left:share(r.test[metric],max)}"/>
          </div>
          <div class="score">{{rankingPercent(r.test[metric])}}<small>{{r.g.hits}} 人命中</small></div>
        </div>
        <div class="table-scroll"><table>
          <thead><tr><th>算法</th><th>验证集</th><th>测试集 95% 区间</th><th>目录覆盖率</th><th>对照</th><th>差值及 95% 区间（百分点）</th></tr></thead>
          <tbody><tr v-for="r in rows" :key="r.key">
            <td>{{r.label}}</td><td>{{rankingPercent(r.valid[metric])}}</td><td>{{intervalText(r.test.ci95[metric])}}</td>
            <td>{{rankingPercent(r.test.coverage)}}</td><td>{{r.key===r.baseline?'—':algorithmLabel(r.baseline)}}</td>
            <td>{{r.key===r.baseline?'—':percentagePoints(r.diff.difference).replace(' 个百分点','')+' ['+(r.diff.ci_lower*100).toFixed(3)+', '+(r.diff.ci_upper*100).toFixed(3)+']'}}</td>
          </tr></tbody>
        </table></div>
        <div class="seed-strip">
          <strong>LightGBM 排序 · 改变训练抽样种子</strong>
          <span v-for="run in data.ranker_seeds" :key="run.seed">种子 {{run.seed}} <b>{{rankingPercent(run.test[metric])}}</b> · 命中 {{run.hits}} 人</span>
        </div>
        <p>上图固定种子 {{rows[0].seed}}。不同种子下的结果有波动，用户抽样区间没有覆盖这部分不确定性。</p>
        <p>差值按本行减对照计算。区间含 0 时，样本不足以判断差异方向。多组比较未校正，命中稀少，不据此选定上线模型。</p>
      </template>
      <details>
        <summary>查看口径与样本边界</summary>
        <p v-if="duration">只在训练期按时长分箱，完播比最高按 1 计。保留观看超过 3 秒且完播比分位达到阈值的记录，以及已知点赞。P75 表示第 75 百分位。缺失、非正或非有限时长不拟合，保留原标签。按最后一次训练记录判断时长，未知单列。类别多样性为榜单视频对的平均根类别 Jaccard 距离，未知对记 0。作者去重率按不同已知作者数除以榜单长度。</p>
        <p>冻结样本不受页面筛选影响。按时间点 70 / 15 / 15 划分，验证与测试均排除训练已曝光视频。固定原始测试目标。种子 {{rows[0].seed}}，按用户 bootstrap 1,000 次，配对差值 2,000 次，抽样种子 {{data.bootstrap_seed}}。分组结果仅作描述。</p>
        <p>{{data.source.source_quality.label}} · {{data.source.dataset_version}}<br/>协议 {{data.fingerprint}}</p>
      </details>
    </template>
  </section>
</template>

<style scoped>
.rank-study{padding:clamp(16px,2.4vw,30px);font-size:13px;min-width:0;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
header,.summary,.legend,.legend span,.switch,.viz,.score{display:flex;align-items:center;gap:12px}
header,.summary,.legend{flex-wrap:wrap}
header{justify-content:space-between}
small,.rank-study p,.legend,details,.summary{color:var(--muted);line-height:1.75}
small{display:block;font-size:12px}
h2{margin:5px 0 0}
.switch{gap:3px;padding:4px;background:var(--subtle);border-radius:9px;flex-wrap:wrap}
.switch button{border:0;border-radius:6px;padding:7px 11px;font-size:13px;background:none;color:var(--muted);cursor:pointer}
.switch button[aria-pressed=true]{background:var(--surface);color:var(--accent);font-weight:600;box-shadow:0 1px 4px #16162a18}
.summary{gap:6px 24px;padding:14px 0;margin:18px 0;border-block:1px solid var(--border)}
.summary b{color:var(--text);font-size:17px}
.seed-strip{display:flex;gap:8px 18px;flex-wrap:wrap;background:var(--subtle);padding:14px;border-radius:9px;margin:12px 0}
.seed-strip strong{width:100%}
.seed-strip b{color:var(--accent);margin-left:4px}
.legend{margin-top:16px}
.legend span{gap:6px;font-size:12px}
.legend i{width:10px;height:10px;border-radius:3px}
.short{background:#137c78}.medium{background:#5763bb}.long{background:#8251a6}.unknown{background:#687385}
.viz{margin:18px 0}
.viz strong{width:126px}
.segments{display:flex;flex:1;overflow:hidden;border-radius:6px}
.segments span{text-align:center;font-size:12px;line-height:30px;color:#fff}
.measure{height:3px;background:var(--border);flex:1;position:relative}
.measure i,.measure b{background:var(--accent);position:absolute;top:50%;border-radius:8px}
.measure i{height:7px;transform:translateY(-50%);opacity:.45}
.measure b{height:15px;width:15px;border:2px solid var(--surface);transform:translate(-50%,-50%)}
.score{width:153px;justify-content:space-between}
.table-scroll{margin:20px 0;max-width:100%;overflow-x:auto}
.rank-study td,.rank-study th{white-space:nowrap;padding:12px;font-size:13px;text-align:right}
.rank-study td:first-child,.rank-study th:first-child{text-align:left}
details{margin-top:12px}
summary{cursor:pointer;color:var(--accent)}
@media(max-width:690px){.viz{flex-wrap:wrap;justify-content:space-between;gap:9px}.segments,.measure{flex:1 0 100%;order:3}.score{width:auto}.viz strong{width:auto}.segments span{font-size:11px}.summary{gap:6px 15px}.summary b{font-size:14px}}
</style>
