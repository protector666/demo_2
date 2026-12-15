<script setup>
import { computed,ref,watch } from 'vue'
import { GitCompareArrows } from 'lucide-vue-next'
import { request,algorithmLabel,number } from '../api'
import { comparisonMismatches,percentagePoints } from '../experiments'
import { trainingVariantLabel } from '../studies'

const props=defineProps({experiments:{type:Array,required:true}})
const results=ref([]),error=ref(''),loading=ref(false)
const mismatches=computed(()=>comparisonMismatches(props.experiments))
const selectedIds=computed(()=>props.experiments.map(experiment=>experiment.id).join('|'))
watch(selectedIds,()=>{results.value=[];error.value=''})
function name(id){const experiment=props.experiments.find(row=>row.id===id);return experiment?`${algorithmLabel(experiment.algorithm)}${trainingVariantLabel(experiment)?` · ${trainingVariantLabel(experiment)}`:''} #${String(id).slice(0,8)}`:id}
async function compare(){
  const ids=props.experiments.map(experiment=>experiment.id)
  const identity=selectedIds.value
  loading.value=true;error.value=''
  results.value=[]
  try {
    const values=await Promise.all(ids.slice(1).map(id=>request('/experiments/compare',{
      method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({experiment_ids:[ids[0],id]})
    })))
    if(identity===selectedIds.value) results.value=values
  }
  catch(e){if(identity===selectedIds.value)error.value=e.message}
  finally{loading.value=false}
}
</script>

<template>
  <div class="paired-comparison" aria-label="同用户配对比较">
    <div class="paired-heading"><div><h3>同用户配对比较</h3><p>以首选实验 {{name(experiments[0].id)}} 为基准，每项分别做配对 bootstrap。多组比较未校正，供探索使用。</p></div><button class="btn" :disabled="loading||experiments.length<2 || experiments.length>4||mismatches.length>0" @click="compare"><GitCompareArrows :size="14"/>{{loading?'正在计算…':'计算配对差值'}}</button></div>
    <p v-if="experiments.length<2 || experiments.length>4" class="evaluation-time-note">请选择同组 2 至 4 次实验。</p>
    <div v-for="result in results" :key="result.right_id" class="paired-result"><p class="paired-direction">差值方向：{{name(result.right_id)}} − {{name(result.left_id)}}</p><div class="table-scroll"><table><thead><tr><th>指标</th><th class="numeric">平均差值</th><th class="numeric">95% 差值区间</th></tr></thead><tbody><tr v-for="[key,label] in [['recall','Recall@K'],['ndcg','NDCG@K']]" :key="key"><td>{{label}}</td><td class="numeric">{{percentagePoints(result.metrics?.[key]?.difference)}}</td><td class="numeric">{{percentagePoints(result.metrics?.[key]?.ci_lower)}} 至 {{percentagePoints(result.metrics?.[key]?.ci_upper)}}</td></tr></tbody></table></div><p>同用户 {{number(result.paired_users)}} 位 · bootstrap {{number(result.bootstrap_samples)}} 次 · seed={{result.seed??'未保存'}}。区间跨越 0 时，当前样本不足以确认差值方向；未跨越 0 也不等于证明线上收益。{{result.warning}}</p></div>
    <p v-if="error" class="error-message" role="alert">{{error}}</p>
  </div>
</template>
