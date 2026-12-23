<script setup>
import { computed, onScopeDispose, ref } from 'vue'
import { ArrowLeft, Download, ArrowUpRight } from 'lucide-vue-next'
import { selectedDataset, state, useQuery } from '../../store'
import { number, queryString, responseError } from '../../api'
import { points } from '../../diagnostics'
import { rankingPercent } from '../../experiments'
import { accuracyNames } from '../../strategy'
import { comparisonLines, decision, modelNames, pairedIds } from '../../reliability'
import DataState from '../DataState.vue'
import WindowDecision from './WindowDecision.vue'
import ControlledTiming from './ControlledTiming.vue'
import './reliability.css'

const props=defineProps({groups:Array})
const emit=defineEmits(['back','inspect'])
const params=()=>({dataset_id:state.dataset, expected_version:selectedDataset.value?.version})
const modes={holdout:'独立留出',development:'历史对照',timing:'受控计时',windows:'跨窗决策'}
const mode=ref('holdout'), metric=ref('ndcg'), index=ref(0)
const crossWindow=computed(()=>mode.value==='windows')
const endpoint=()=>crossWindow.value?'/experiments/windows':'/experiments/reliability'
const {data,loading,error,reload}=useQuery(endpoint,params,false)
const report=computed(()=>data.value?.report)
const cohort=computed(()=>report.value[mode.value])
const pair=computed(()=>cohort.value.comparisons[mode.value==='development'?0:index.value])
const summary=computed(()=>pair.value.metrics[metric.value])
const lines=computed(()=>comparisonLines(pair.value,metric.value))
const primary=computed(()=>mode.value==='holdout' && index.value===0 && metric.value==='ndcg')
const ids=seed=>pairedIds(report.value.development.settings,seed,props.groups)
const exporting=ref(false), downloadError=ref('')
const controller=new AbortController()
onScopeDispose(()=>controller.abort())
async function download() {
  exporting.value=true
  downloadError.value=''
  const study=crossWindow.value?'windows':'reliability'
  const path='/api'+endpoint()+'?'+queryString({...params(),download:1})
  try {
    const response=await fetch(path,{signal:controller.signal})
    if(!response.ok) throw await responseError(response)
    // Keep JSON numeric types and precision intact for the Python replay.
    const url=URL.createObjectURL(await response.blob())
    const link=document.createElement('a')
    link.href=url
    link.download='PulseLens-'+study+'.json'
    link.click()
    setTimeout(()=>URL.revokeObjectURL(url),1000)
  } catch (err) {
    downloadError.value='下载失败。'+err.message
  } finally { exporting.value=false }
}
const displayPoints=n=>Math.abs(n)<1e-14?'0.000':points(n)
function formatCI(row) {
  return row.interval?'['+row.interval.map(displayPoints).join(', ')+']':'未估计'
}
</script>

<template>
  <div class="reliability">
    <div class="review-tools">
      <div class="review-switch" role="group" aria-label="复核内容">
        <button v-for="(label,key) in modes" :key="key" :aria-pressed="key===mode" @click="mode=key; downloadError=''">{{label}}</button>
      </div>
      <div class="review-actions">
        <button class="text-btn" @click="emit('back')"><ArrowLeft :size="14"/> 返回策略选择</button>
        <button v-if="report&&!loading&&!error" class="btn" :disabled="exporting" @click="download">
          <Download :size="14"/> {{exporting?'正在核验报告…':crossWindow?'下载锁定报告':'下载完整复核报告'}}
        </button>
      </div>
    </div>
    <DataState v-if="loading||error" :loading="loading" :error="error" @retry="reload"/>
    <section v-else-if="!report" class="panel review-empty" role="status">
      <h2>暂无可复核的留出实验</h2>
      <p>{{data?.reason}}</p>
      <button class="btn" @click="reload">重新核验</button>
    </section>
    <template v-else>
      <p v-if="downloadError" role="alert">{{downloadError}}</p>

      <WindowDecision v-if="crossWindow" :report="report"/>
      <ControlledTiming v-else-if="mode==='timing'" :report="report"/>
      <section v-else class="panel review-body">
        <header class="review-head">
          <div>
            <h2>{{mode==='holdout'?'换一批用户，收益还在吗？':'原有实验的收益能否跨种子复现？'}}</h2>
            <p>{{mode==='holdout'?'排除旧样本用户后重新拟合，测试前固定参数':'原始参数经各自验证集选择，差异也可能来自参数'}}。两批样本分开评估。</p>
          </div>
          <div class="review-choices">
            <select v-if="mode==='holdout'" v-model="index" aria-label="留出模型对照">
              <option v-for="(c,i) in cohort.comparisons" :key="i" :value="i">{{modelNames[c.b]}} − {{modelNames[c.a]}}</option>
            </select>
            <select v-model="metric" aria-label="复核指标">
              <option v-for="(name,key) in accuracyNames" :value="key" :key="key">{{name}}@{{report.plan.top_k}}</option>
            </select>
          </div>
        </header>

        <div class="review-verdict" aria-live="polite">
          <div class="review-delta">
            <span>{{accuracyNames[metric]}} 平均变化</span>
            <div><strong>{{points(summary.delta)}}</strong> 个百分点</div>
          </div>
          <div class="review-reading">
            <h3>{{decision(summary)}}</h3>
            <p>95% 区间 {{formatCI(summary)}} · 正向 {{summary.positive}}，负向 {{summary.negative}}，持平 {{summary.tied}}</p>
          </div>
          <div class="review-rule">
            <b>{{primary?(summary.supported?'达到预设复核条件':'证据不足，暂不换模型'):'探索性对照'}}</b>
            <p>{{primary?'要求三个种子均提高，且区间下界大于零。':'仅多行为相对热门的留出 NDCG 用于主判断。'}}</p>
          </div>
        </div>

        <div class="review-scope">
          <h3>{{modelNames[pair.b]}} <span>相对 {{modelNames[pair.a]}}</span></h3>
          <p>{{number(cohort.users)}} 位共同用户 · {{number(cohort.targets)}} 个目标 · {{number(cohort.candidates)}} 个候选</p>
        </div>
        <div class="review-forest" role="table" aria-label="不同训练种子的用户配对差值">
          <div class="review-row review-labels" role="row">
            <span role="columnheader">训练种子</span><span role="columnheader">基准</span><span role="columnheader">对比</span>
            <span role="columnheader" class="review-scale"><span>−{{(lines.limit*100).toFixed(1)}}</span><span>0</span><span>+{{(lines.limit*100).toFixed(1)}}</span></span>
            <span role="columnheader">差值</span><span role="columnheader">95% 配对区间</span>
          </div>
          <div v-for="row in lines.rows" :key="row.seed??'mean'" class="review-row" role="row"
               :class="{pooled:row.seed==null,negative:row.delta<0}">
            <span role="rowheader">
              <button class="text-btn" v-if="mode==='development'&&row.seed!=null&&ids(row.seed).length"
                      :aria-label="'诊断种子 '+row.seed+' 的原实验'" @click="emit('inspect',ids(row.seed))">{{row.seed}} <ArrowUpRight :size="13"/></button>
              <b v-else>{{row.seed??'按人汇总'}}</b>
            </span>
            <span role="cell">{{row.seed==null?'—':rankingPercent(row.a)}}</span>
            <span role="cell">{{row.seed==null?'—':rankingPercent(row.b)}}</span>
            <span role="cell" class="review-track">
              <i v-if="row.interval" :style="{left:row.left+'%',width:row.width+'%'}"/>
              <b :style="{left:row.x+'%'}"/>
            </span>
            <strong role="cell">{{points(row.delta)}}</strong><span role="cell">{{formatCI(row)}}</span>
          </div>
        </div>
        <p class="review-legend">差值和区间单位为百分点。点表示对比减基准，横线表示用户配对区间，竖线为零。三个种子差值的样本标准差为 {{(summary.sd*100).toFixed(3)}} 个百分点。</p>
        <div class="review-method">
          <div>
            <h3>为什么只算 {{number(summary.users)}} 人？</h3>
            <p>三个种子使用同一批人。先对每人的三个差值求平均，再按人重采样 {{number(report.plan.interval.samples)}} 次。区间反映这组固定种子下的用户波动。三个种子不足以推断所有训练结果。</p>
          </div>
          <div v-if="mode==='holdout'">
            <h3>留出了哪些用户？</h3>
            <p>排除旧快照的 {{number(report.cohort.excluded_users)}} 位用户后，另取 {{number(report.cohort.users)}} 人，重叠 {{report.cohort.overlap}} 人。用新样本的训练历史拟合，跳过验证段，在末段评估合格用户。日志时期相同，不能外推到未来或线上。</p>
          </div>
          <div v-else>
            <h3>回看原始凭证</h3>
            <p>原有 6 份 BPR 榜单按种子配对。点击种子可复核同一用户的两份榜单。原测试集已用于策略探索，不参与独立复验的区间或判断。</p>
          </div>
        </div>
        <details class="review-notes" :key="mode">
          <summary>查看时间划分、训练设置与指纹</summary>
          <p>按不同时间点约 70/15/15 划分。训练 {{number(cohort.split.rows.train)}} 条，验证 {{number(cohort.split.rows.valid)}} 条，测试 {{number(cohort.split.rows.test)}} 条。观看超过 3 秒或已知点赞为相关事件。用户需在训练段至少有 2 个不同相关视频。候选为训练曝光全目录，过滤每人训练已见。测试段按人去重，至少有 1 个候选内相关目标才计入评估。</p>
          <p v-if="mode==='holdout'">BPR 固定 {{report.plan.bpr.factors}} 维、{{report.plan.bpr.epochs}} 轮、正则 {{report.plan.bpr.regularization}}、学习率 {{report.plan.bpr.learning_rate}}、批量 {{report.plan.bpr.batch_size}}。多行为加入明确评论、分享、关注或收藏，训练正例对由 {{number(report.training.raw_positive_pairs)}} 增至 {{number(report.training.selected_positive_pairs)}}。热门只计算一次。</p>
          <p v-for="r in mode==='development'?cohort.settings:[]" :key="r.id">种子 {{r.seed}} · {{modelNames[r.variant]}} · {{r.factors}} 维 · {{r.epochs}} 轮 · 正则 {{r.regularization}} · #{{r.id}}</p>
          <p>样本 {{cohort.source}} · 快照 {{cohort.snapshot_sha256}}</p>
          <p>协议 {{cohort.fingerprint}}</p><p>候选 {{cohort.candidate_sha256}}</p><p>用户与目标时间 {{cohort.targets_sha256}}</p>
        </details>
      </section>
      <p class="review-footer">固定研究，独立于矩阵筛选。清华重建来源待核验。完整报告含方案、各组区间、计时原值与榜单摘要。报告指纹 {{data.sha256.slice(0,16)}}…</p>
    </template>
  </div>
</template>
