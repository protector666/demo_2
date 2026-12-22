<script setup>
import { computed } from 'vue'
import { number, shortDate } from '../../api'
import { coverageText, intervalText, pairedValue, splitNote, supportText } from './diagnostics'
import { samplingDescription } from '../../quality'
import { parseRule, describeRule } from '../../cohorts'
import { anomalyRule, dimensions, formula, fraction, metrics, modes, range, status, templates, value, warning } from './format'

const props = defineProps({report:{type:Object,required:true}})
const data = computed(()=>props.report.analysis)
const split = computed(()=>data.value.diagnostics?.decomposition)
const pair = computed(()=>data.value.diagnostics?.paired)
const audit = computed(()=>props.report.template==='audit')
const groups = computed(()=>audit.value ? data.value.groups : data.value.groups.slice(0,5))
const points = computed(()=>audit.value ? data.value.trend : data.value.trend.filter(p=>p.flag))
const scope = computed(()=>{
  const f = data.value.filters
  const rule = parseRule(f.cohort)
  const time = f.week!=null ? '第 '+f.week+' 周' : f.start||f.end ? (f.start||'开始')+' 至 '+(f.end||'结束') : '全部时段'
  return [time, f.category||'全部分类', {standard:'常规推荐',random:'随机曝光'}[f.exposure_policy]||'全部曝光',
    '完播阈值 '+ +(f.completion_threshold*100).toFixed(8)+'%', f.cohort ? rule?.name+'（'+describeRule(rule)+'）' : '全部用户'].join(' · ')
})
</script>
<template>
  <article class="analysis-paper">
    <header><strong>PulseLens · 脉镜</strong><span>{{ templates[report.template] }}　/　{{ report.saved_at?shortDate(report.saved_at)+' UTC+8':'预览' }}</span></header>
    <h2>{{ report.title }}</h2>
    <p>{{ data.source.name }} · {{ range(data) }} · {{ number(data.rows) }} 条观测 · {{ data.source.quality }}</p>
    <div class="paper-delta">
      <span>{{ metrics[data.metric] }}变化</span><strong>{{ value(data.delta,data.metric,true) }}</strong>
      <span>{{ modes[data.mode] }}{{ data.mode==='halves'&&data.length%2&&data.length>1?'，中间一期只计入趋势':'' }}</span>
    </div>
    <p v-if="warning(data)"><b>{{ warning(data) }}</b></p>
    <p>{{ formula(data) }}。下表的比值列列出分子与有效分母，播放量直接列条数。少于 {{ data.rules.min_sample }} 条有效样本时仅供描述。</p>
    <div v-if="data.windows.length" class="table-scroll">
      <table><thead><tr><th>区间</th><th>有观测 / 总期数</th><th>记录数</th><th>比值或条数</th><th>{{ metrics[data.metric] }}</th></tr></thead>
        <tbody><tr v-for="w in data.windows" :key="w.start">
          <td>{{ range(w) }}</td><td>{{ w.observed }} / {{ w.length }}</td><td>{{ number(w.rows) }}</td>
          <td>{{ fraction(w,data.metric) }}</td><td>{{ value(w.value,data.metric) }}</td>
        </tr></tbody>
      </table>
    </div>
    <template v-if="split">
      <h3>变化分解</h3>
      <p>组内变化 {{ value(split.within,data.metric,true) }}，结构变化 {{ value(split.mix,data.metric,true) }}<template v-if="!split.complete">，单侧贡献 {{ value(split.unmatched,data.metric,true) }}</template>。{{ splitNote(split,data.metric) }}</p>
      <p v-if="audit">组内贡献按两期平均分母占比加权，结构贡献按两期平均组内指标乘以分母占比差。</p>
    </template>
    <template v-if="pair">
      <h3>同用户对比</h3>
      <p>{{ coverageText(pair) }}{{ supportText(data.diagnostics.exposure_days) }}</p>
      <p v-if="pair.shared">共同用户按记录统计 {{ value(pair.records[0].value,data.metric) }} → {{ value(pair.records[1].value,data.metric) }}。
        用户等权变化 {{ pairedValue(pair.delta,data.metric,true) }}。</p>
      <p>{{ intervalText(pair,data.metric) }}<template v-if="pair.interval">按用户配对重采样 {{ pair.samples }} 次，种子 {{ pair.seed }}。仅描述样本内波动，不推断因果。</template></p>
    </template>
    <template v-if="groups.length">
      <h3>分组贡献 · {{ dimensions[data.group_by] }}</h3>
      <p>{{ data.metric==='views'?'按各组播放量的差值计算。':'用各组分子除以当期全体分母，取对比期与基准期之差。' }}
        {{ groups.length<data.groups.length?'按绝对值列前 5 组，共 '+data.groups.length+' 组。':'按绝对贡献排序。' }}“—” 表示缺少数据或分母。</p>
      <div class="table-scroll">
        <table><thead><tr><th>分组</th><th>基准期</th><th>对比期</th><th>变化贡献</th></tr></thead>
          <tbody><tr v-for="(g,i) in groups" :key="g.label">
            <td>{{ g.label }}<small v-if="g.before.small||g.after.small">样本不足</small></td>
            <td v-for="side in ['before','after']" :key="side">{{ value(g[side].value,data.metric) }}<small>{{ fraction(g[side],data.metric) }}</small></td>
            <td>{{ value(g.contribution,data.metric,true) }}
              <small v-if="audit&&split">组内 {{ value(split.rows[i].within,data.metric,true) }} · 结构 {{ value(split.rows[i].mix,data.metric,true) }}</small>
            </td>
          </tr></tbody>
        </table>
      </div>
    </template>
    <h3>{{ audit?'逐期复算':'异常波动' }}</h3>
    <p>{{ data.trend.length }} 期有观测，{{ data.trend.filter(p=>p.flag!=null).length }} 期可判定，{{ data.trend.filter(p=>p.flag).length }} 期标记异常。{{ anomalyRule(data) }}</p>
    <div v-if="points.length" class="table-scroll">
      <table><thead><tr><th>观测期</th><th>{{ metrics[data.metric] }}</th><th>参照期数</th><th>中位数</th><th>偏离阈值</th><th>判断</th></tr></thead>
        <tbody><tr v-for="p in points" :key="p.period">
          <td>{{ p.period }}</td><td>{{ value(p.value,data.metric) }}<small>{{ fraction(p,data.metric) }}</small></td>
          <td>{{ p.history_count }}</td><td>{{ value(p.baseline,data.metric) }}</td>
          <td>{{ value(p.cutoff,data.metric,true).replace('+','') }}</td><td>{{ status(p) }}</td>
        </tr></tbody>
      </table>
    </div>
    <h3>来源与复算条件</h3>
    <p v-if="['user_hash_cohort','training_user_sha256_cohort','kuairand_user_sha256_cohort'].includes(data.source.sampling?.method)">{{ samplingDescription({...data.source,id:data.source.dataset_id}) }}</p>
    <p>{{ scope }}。仅分析样本内日志，不代表平台整体效果。</p>
    <p v-if="data.filters.cohort">群体规则　{{ data.filters.cohort }}</p>
    <footer>
      <span>数据版本　{{ data.source.dataset_id }} / {{ data.source.version }}</span>
      <span>快照 SHA-256　{{ data.source.snapshot_sha256 }}</span>
      <span>结果指纹　{{ data.fingerprint }}</span>
      <span v-if="report.id">报告编号　{{ report.id }}</span>
    </footer>
  </article>
</template>
<style src="./paper.css"></style>
