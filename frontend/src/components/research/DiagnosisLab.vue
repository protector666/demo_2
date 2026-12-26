<script setup>
import { computed, ref, watch, nextTick } from 'vue'
import { ArrowLeftRight, FlaskConical, ChevronDown } from 'lucide-vue-next'
import { experimentTitle, initialPair } from '../../diagnostics'
import { useDiagnosis } from '../../composables/useDiagnosis'
import DataState from '../DataState.vue'
import TargetFlow from './TargetFlow.vue'
import TrainingCohort from './TrainingCohort.vue'
import CohortResults from './CohortResults.vue'
import CaseComparison from './CaseComparison.vue'
import StrategyMatrix from './StrategyMatrix.vue'
import UserOutcomes from './UserOutcomes.vue'
import './diagnosis.css'

const props = defineProps({section:String, records:Array, version:String, selection:Array, other:Number})
const emit = defineEmits(['section','inspect','pair'])
const ids = ref(props.selection?.length ? props.selection.slice() : initialPair(props.records))
const objectives = defineModel('goals',{type:Array,required:true})
const accuracy = defineModel('accuracy',{type:String,required:true})
const onlyFront = defineModel('onlyFront',{type:Boolean,required:true})
const host = ref(null)
const axis = ref('activity')
const focus = ref(null)
const chosen = computed(() => ids.value.map(id => props.records.find(r => r.id === id)).filter(Boolean))
const inDiagnosis = computed(() => props.section !== 'strategy')
const query = computed(() => inDiagnosis.value && chosen.value.length ? {
  experiment_ids:chosen.value.map(row => row.id), expected_version:props.version
} : null)
const {data, loading, error, reload} = useDiagnosis(query)
watch(() => props.selection, list => {
  const next=list?.length ? list : initialPair(props.records)
  if (next.join()!==ids.value.join()) ids.value = next.slice()
}, {immediate:true})
watch(ids, () => { focus.value = null; emit('pair',ids.value) }, {immediate:true})
watch(() => props.section, async section => {
  if (section !== 'cases') focus.value = null
  await nextTick()
  if (document.activeElement?.closest('.research-tabs')) return
  host.value?.focus({preventScroll:true})
  host.value?.scrollIntoView({block:'start'})
})
function diagnose() {
  emit('section','diagnosis')
}
function select(index, id) {
  const next = ids.value.slice()
  next[index] = id
  ids.value = next.filter(Boolean)
}
function showCases(group = null) {
  focus.value = group
  emit('section','cases')
}
function option(row) {
  return experimentTitle(row) + ' · 种子 ' + row.config.seed + ' · #' + row.id.slice(0,6)
}
</script>

<template>
  <div class="diagnosis" ref="host" tabindex="-1" style="scroll-margin-top:145px">
    <StrategyMatrix v-if="section==='strategy'" :records="records" :version="version" :other="other"
      v-model:ids="ids" v-model:accuracy="accuracy" v-model:goals="objectives" v-model:onlyFront="onlyFront"
      @inspect="emit('inspect',$event)" @diagnose="diagnose" @results="emit('section','results')"
      @review="emit('section','reliability')"/>
    <template v-else>
    <div class="model-picker" role="group" aria-label="选择对比实验">
      <template v-for="(label,i) in ['基准实验','对比实验']" :key="label">
        <button v-if="i" class="swap" :disabled="chosen.length<2" aria-label="交换基准和对比实验"
                title="交换基准和对比实验" @click="ids=ids.slice().reverse()"><ArrowLeftRight :size="16"/></button>
        <div class="pick-field">
          <b :class="['model-key',{'key-b':i}]">{{i?'B':'A'}}</b>
          <select :aria-label="label" :title="chosen[i]?option(chosen[i]):'仅分析基准实验'" :value="ids[i]||''" @change="select(i,$event.target.value)">
            <option v-if="i" value="">仅分析基准实验</option>
            <option v-for="row in records" :key="row.id" :value="row.id" :disabled="ids[1-i]===row.id">{{option(row)}}</option>
          </select>
          <ChevronDown :size="15"/>
        </div>
      </template>
      <button class="text-btn" aria-label="查看基准凭证" :disabled="!chosen[0]" title="查看基准凭证" @click="emit('inspect',chosen[0])"><FlaskConical :size="15"/> 基准凭证</button>
    </div>
    <DataState v-if="loading||error" :loading="loading" :error="error" @retry="reload"/>
    <div v-else-if="data&&!data.overall.users&&section!=='diagnosis'" class="panel dx-empty">没有合格测试用户，请核对训练历史和候选目录。</div>
    <template v-else-if="data">
      <UserOutcomes v-if="section==='diagnosis'" :data="data" v-model:metric="accuracy" :models="chosen"
                    @cases="showCases" @strategy="emit('section','strategy')"/>
      <TargetFlow v-if="section==='diagnosis'" :data="data" @section="emit('section',$event)" @cases="showCases()"/>
      <TrainingCohort v-if="section==='cohorts'" :key="ids.join(',')" :query="query"/>
      <CohortResults v-if="section==='cohorts'" v-model:axis="axis" :data="data" @cases="showCases"/>
      <CaseComparison v-if="section==='cases'" :key="ids.join(',')" :query="query" :data="data"
                      :models="chosen" :focus="focus" @clear="focus=null" @back="emit('section',focus?.axis?'cohorts':'diagnosis')"/>
      <div class="dx-source">
        <span>冻结测试集 · Top {{data.top_k}} · 协议 {{data.fingerprint.slice(0,10)}}</span>
        <span>快照版本 {{data.version}}</span>
      </div>
    </template>
    </template>
  </div>
</template>
