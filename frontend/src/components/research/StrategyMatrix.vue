<script setup>
import { computed, ref, watch } from 'vue'
import { ArrowRight, Download, Diamond, ScanLine } from 'lucide-vue-next'
import { useDiagnosis } from '../../composables/useDiagnosis'
import { number } from '../../api'
import { rankingPercent } from '../../experiments'
import { initialPair, experimentTitle, points } from '../../diagnostics'
import { accuracyNames, objectives, direction, intervals, pareto, scopeForSeed } from '../../strategy'
import DataState from '../DataState.vue'

const props = defineProps({records:Array, version:String, other:Number})
const emit = defineEmits(['diagnose','inspect','results','review'])
const ids = defineModel('ids', {type:Array,required:true})
const accuracy = defineModel('accuracy', {type:String,required:true})
const goals = defineModel('goals', {type:Array,required:true})
const byId = computed(()=>new Map(props.records.map(r=>[r.id,r])))
const baseline = computed(()=>byId.value.get(ids.value[0]) || props.records[0])
const seed = computed(()=>baseline.value.config.seed)
const seeds = computed(()=>[...new Set(props.records.map(r=>r.config.seed))].sort((a,b)=>a-b))
const scope = computed(()=>scopeForSeed(props.records,seed.value,baseline.value.id))
const query = computed(()=>scope.value.length>64 ? null : {
  expected_version:props.version, seed:seed.value, experiment_ids:scope.value.map(r=>r.id)
})
const {data,loading,error,reload} = useDiagnosis(query,'/experiments/matrix')
const keys = computed(()=>[accuracy.value,...goals.value])
const rows = computed(()=>data.value?.rows||[])
const frontier = computed(()=>pareto(rows.value,keys.value,data.value?.same_environment))
const bars = computed(()=>intervals(rows.value,accuracy.value))
const comparison = computed(()=>rows.value.findIndex(r=>r.id===ids.value[1]))
const selected = computed(()=>rows.value[comparison.value])
const effect = computed(()=>selected.value?.paired[accuracy.value])
const onlyFront = defineModel('onlyFront',{type:Boolean,required:true})
const matrixTable = ref(null)
let refocusBaseline = false
watch(data, value=>{
  if (value && refocusBaseline) {
    if (document.activeElement===document.body) matrixTable.value?.querySelector('input[name=matrix-A]:checked')?.focus()
    refocusBaseline=false
  }
}, {flush:'post'})
const names = {front:'前沿',dominated:'被支配',missing:'缺证据',insufficient:'不足'}
const namesById = computed(()=>{
  const labels = scope.value.map(r=>experimentTitle(r))
  return new Map(scope.value.map((r,i)=>[r.id,labels.indexOf(labels[i])===labels.lastIndexOf(labels[i])
    ? labels[i] : labels[i]+' #'+r.id.slice(0,6)]))
})
const title = id=>namesById.value.get(id)
const costDelta = computed(()=>{
  const a=rows.value[0]?.seconds, b=selected.value?.seconds
  if (!data.value?.same_environment || a==null || b==null) return '耗时不可比'
  return '耗时 '+(b>a?'+':'')+(b-a).toFixed(3)+' 秒'
})
function relative(key) {
  const a=rows.value[0][key], b=selected.value[key]
  return a==null || b==null ? '不可比' : points(b-a)+' 个百分点'
}
const format = (row,key)=>key==='seconds' ? (row.seconds==null?'—':row.seconds.toFixed(3)+' s') : rankingPercent(row[key])
function intervalLabel(pair) {
  if (!pair) return '基准'
  return points(pair.delta)+' 个百分点'+(pair.interval?'，95% 区间 ['+pair.interval.map(points).join(', ')+']':'，不估计区间')
}
function changeSeed(event) {
  refocusBaseline=false
  ids.value = initialPair(scopeForSeed(props.records,Number(event.target.value)))
  onlyFront.value = false
}
function choose(id, index) {
  const a = baseline.value.id, b = selected.value?.id
  if (index===0) {
    refocusBaseline=true
    ids.value = [id, id===b ? a : b].filter(Boolean)
    onlyFront.value = false
  } else ids.value = [a,id]
}
function exportMatrix() {
  const snapshot = {schema:'pulselens-matrix-v1', dataset_id:'shortvideo', ...data.value,
    baseline:baseline.value.id, comparison:selected.value?.id||null, objectives:keys.value,
    directions:direction, frontier:frontier.value,
    evidence:scope.value.map(r=>({id:r.id,sha256:r.config.artifact.sha256})),
    notes:['测试榜单按同一训练种子分组。差值为各实验减基准，单位为比例。用户配对重采样 2000 次，种子 1729。',
      '多样性按各实验均有至少两个已知主分类位置的共同用户计算。耗时为历史单次离线流程秒数。',
      '帕累托判断使用点估计。未校正多次比较，不能推断线上效果或跨种子稳定性。']}
  const url = URL.createObjectURL(new Blob([JSON.stringify(snapshot,null,2)],{type:'application/json'}))
  const link = document.createElement('a')
  link.href=url
  link.download='PulseLens-matrix-'+data.value.fingerprint.slice(0,10)+'-'+seed.value+'.json'
  link.click()
  setTimeout(()=>URL.revokeObjectURL(url),1000)
}
</script>

<template>
  <section class="panel decision">
    <header class="dx-heading">
      <div>
        <h2>同协议模型对照</h2>
        <p v-if="data">Top {{data.top_k}} · {{number(data.users)}} 位用户 · {{number(data.targets)}} 个目标 · {{number(data.catalog)}} 个候选视频</p>
      </div>
      <div class="matrix-actions">
        <button class="text-btn" @click="emit('review')"><ScanLine :size="16"/> 复核跨种子表现</button>
        <select aria-label="矩阵训练种子" :value="seed" @change="changeSeed">
          <option v-for="s in seeds" :key="s" :value="s">种子 {{s}} · {{records.filter(r=>r.config.seed===s).length}} 项</option>
        </select>
        <button class="btn" :disabled="!data" @click="exportMatrix"><Download :size="15"/> 导出矩阵</button>
      </div>
    </header>
    <p v-if="!query">当前种子超过单次复算上限 64 项。请选择其他种子，或到<button class="text-btn" @click="emit('results')">实验对比</button>中选取同协议实验。</p>
    <DataState v-else-if="loading||error" :loading="loading" :error="error" @retry="reload"/>
    <template v-else-if="data">
      <div class="matrix-goals">
        <label>准确性
          <select v-model="accuracy" aria-label="准确性目标">
            <option v-for="(name,key) in accuracyNames" :value="key" :key="key">{{name}}@{{data.top_k}}</option>
          </select>
        </label>
        <span class="goal-plus">+</span>
        <label v-for="(name,key) in objectives" :key="key">
          <input type="checkbox" v-model="goals" :value="key"/>{{name}}{{direction[key]===1?' ↑':' ↓'}}
        </label>
        <button class="front-filter" :aria-pressed="onlyFront && frontier.enough" :disabled="!frontier.enough"
                @click="onlyFront=!onlyFront">
          <Diamond :size="14"/>{{onlyFront&&frontier.enough?'显示全部':'只看前沿'}} {{frontier.enough?frontier.front+' / '+frontier.eligible:'—'}}
        </button>
      </div>
      <p class="matrix-warning" v-if="!goals.length">请再勾选一个目标，才能判断多目标前沿。</p>
      <p class="matrix-warning" v-else-if="!frontier.enough">所选目标的完整记录不足两项，暂不判断前沿。可调整目标或切换种子。</p>
      <p class="matrix-warning" v-if="!data.same_environment">软件环境记录缺失或不一致。历史耗时仅供查看，选入耗时后无法判定前沿。</p>
      <p class="matrix-warning" v-if="data.diversity_users<data.users">多样性可比用户 {{data.diversity_users}} / {{data.users}} 人，每份榜单至少需要两个已知分类位置。</p>
      <p class="matrix-warning" v-if="goals.includes('seconds')">按凭证内单次离线实验秒数取小值。硬件和负载未受控，不能推断线上延迟。</p>
      <div class="table-scroll">
        <table ref="matrixTable" class="model-matrix" aria-label="同种子模型矩阵">
          <thead>
            <tr><th scope="col" title="基准实验">A</th><th scope="col" title="对比实验">B</th><th scope="col">模型与训练标签</th>
              <th scope="col">{{accuracyNames[accuracy]}} ↑</th>
              <th scope="col" class="interval-heading">相对 A 的差值与 95% 区间</th>
              <th v-for="(label,key) in objectives" :key="key" scope="col" :class="{muted:!goals.includes(key)}">{{label}}</th>
              <th scope="col">帕累托</th>
            </tr>
          </thead>
          <tbody>
            <template v-for="(row,i) in rows" :key="row.id">
              <tr v-if="!onlyFront||!frontier.enough||frontier.results[i].status==='front'"
                  :class="{base:i===0,challenger:i===comparison}">
                <td v-for="(role,j) in ['A','B']" :key="role">
                  <input type="radio" :aria-label="'设为'+role+' '+title(row.id)+' #'+row.id.slice(0,6)"
                         :name="'matrix-'+role" :checked="ids[j]===row.id" :disabled="j===1&&i===0"
                         @change="choose(row.id,j)"/>
                </td>
                <th scope="row"><button class="matrix-name" :title="'查看凭证 #'+row.id"
                    :aria-label="'查看凭证 '+title(row.id)+' #'+row.id.slice(0,6)" @click="emit('inspect',byId.get(row.id))">
                    {{title(row.id)}}
                  </button></th>
                <td><strong>{{format(row,accuracy)}}</strong></td>
                <td class="pair-cell" :title="intervalLabel(row.paired[accuracy])">
                  <div class="effect-line">
                    <span>{{i?points(row.paired[accuracy].delta):'基准'}}</span>
                    <div class="forest" aria-hidden="true">
                      <i v-if="row.paired[accuracy]?.interval" :style="{left:bars[i].left+'%',width:bars[i].width+'%'}"/>
                      <b v-if="i" :style="{left:bars[i].point+'%'}"/>
                    </div>
                  </div>
                </td>
                <td v-for="(_,key) in objectives" :key="key" :class="{muted:!goals.includes(key)}">{{format(row,key)}}</td>
                <td><span :class="['status-mark',frontier.results[i].status]" :title="frontier.results[i].by.map(title).join('、')">
                  <Diamond v-if="frontier.results[i].status==='front'" :size="10"/>{{names[frontier.results[i].status]}}</span></td>
              </tr>
            </template>
          </tbody>
        </table>
      </div>
      <p class="matrix-caption">选择 A 作基准，B 作对比。点击模型名核验凭证。圆点为差值（百分点），竖线为零，横线为同尺度配对区间。</p>
      <div class="matrix-reading" aria-live="polite">
        <div v-if="selected">
          <h3>{{title(selected.id)}} <span>相对 {{title(baseline.id)}}</span></h3>
          <p>{{accuracyNames[accuracy]}} {{intervalLabel(effect)}}。{{bars[comparison].meaning}}{{!effect.interval?'，人数不足 30 或逐人差值恒定':effect.interval[0]<=0&&effect.interval[1]>=0?'，无法确认方向':'，仅反映本次用户抽样波动'}}。</p>
          <p>类别多样性 {{relative('diversity')}} · 覆盖率 {{relative('coverage')}} · {{costDelta}}</p>
          <p v-if="frontier.results[comparison].by.length">按所选目标的点估计，{{frontier.results[comparison].by.map(title).join('、')}} 各项均不差，且至少一项更好。</p>
          <p v-else-if="frontier.results[comparison].status==='front'">B 在前沿上。当前没有其他实验在所选各项上均不差且至少一项更好。</p>
          <p v-if="onlyFront&&frontier.enough&&[0,comparison].some(i=>frontier.results[i].status!=='front')">表中只显示前沿实验，仍保留原 A、B 对照。</p>
        </div>
        <p v-else>{{ids[1]?'原对比实验属于另一训练种子，请重新选择 B。':'当前只选了基准 A。选择同种子的 B 可对比收益和退化用户。'}}</p>
        <button class="btn primary" :disabled="!!ids[1]&&!selected" @click="emit('diagnose')">{{selected?'查看收益与失败':'诊断基准'}} <ArrowRight :size="15"/></button>
      </div>
      <p class="matrix-caption">帕累托前沿保留各有取舍或并列的实验。按未舍入的点估计判断，未校正多次比较，不能认定稳定领先。历史耗时受机器和负载影响。</p>
      <details class="matrix-notes">
        <summary>核对指标、候选集与证据边界</summary>
        <p>训练期全目录去掉个人已曝光视频。每位用户至少有两个训练相关视频和一个合格测试目标。用户等权，Precision 按实际榜单长度，Recall 按合格目标数，NDCG 按理想前 K 位折损增益归一。</p>
        <p>类别多样性取榜内已知主分类视频对中异类占比，按 {{number(data.diversity_users)}} 位共同有效用户平均。分类取训练期最后记录。覆盖率按推荐视频去重数除以 {{number(data.catalog)}}。两者分母不同。</p>
        <p>实验耗时包括协议准备、拟合、选参（如有）与评估。软件环境一致也不能保证硬件和负载相同。缺失项不补零。配对区间按用户重采样 2,000 次，种子 1729。切换训练种子独立比较，数据来源仍待上游核验。</p>
        <p>版本 {{data.version}} · 协议 {{data.fingerprint}}</p>
        <p>快照 {{data.snapshot_sha256}}</p><p>候选 {{data.candidate_sha256}}</p><p>用户与目标时间 {{data.target_user_sha256}}</p>
      </details>
      <p class="matrix-caption">同协议共 {{records.length}} 项，按种子分开。另有 {{other}} 项属于其他协议、版本或待核验记录。<button class="text-btn" @click="emit('results')">查看实验记录</button></p>
    </template>
  </section>
</template>
<style scoped src="./strategy.css"></style>
