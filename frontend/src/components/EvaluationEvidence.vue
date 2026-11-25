<script setup>
import { computed,ref } from 'vue'
import { Download, Fingerprint, Info } from 'lucide-vue-next'
import { number,shortDate } from '../api'
import { intervalText,protocolFingerprint,rankingPercent } from '../experiments'
import { trainingVariantLabel,trainingCoverage } from '../studies'

const props=defineProps({experiment:{type:Object,required:true}})
const protocol=computed(()=>props.experiment.config?.evaluation_protocol)
const counts=computed(()=>protocol.value?.counts||{})
const selection=computed(()=>props.experiment.config?.training?.selection)
const ablation=computed(()=>props.experiment.config?.training?.ablation)
const retainedHistory=computed(()=>trainingCoverage(ablation.value))
const exportError=ref(''),exporting=ref(false)
const diagnostics=[
  ['total_users','观察用户'],['total_events','观察事件'],['positive_events','相关事件'],
  ['cold_user_events','非暖用户相关事件（含历史不足）'],
  ['new_user_events','其中：训练未出现用户的相关事件'],['insufficient_history_events','其中：训练相关历史不足的事件'],
  ['cold_item_events','暖用户的冷视频相关事件'],
  ['seen_target_events','训练已见目标事件'],['duplicate_target_events','重复相关目标事件'],
  ['target_events','按用户去重的合格目标数'],['target_items','合格目标中的不同视频数'],
  ['cold_users','非暖用户数（含历史不足）'],['new_users','其中：训练未出现的用户数'],
  ['insufficient_history_users','其中：训练相关历史不足的用户数'],['cold_items','训练目录外视频数'],
  ['eligible_users','合格用户'],['evaluated_users','实际评估用户'],
]
function boundary(value){return value==null?'未保存':shortDate(Number(value)*1000)}
function selectedTrial(trial){return selection.value?.selected&&Object.entries(selection.value.selected).every(([key,value])=>String(trial.config?.[key])===String(value))}
async function exportArtifact(format='json'){
  exporting.value=true;exportError.value=''
  try{
    const response=await fetch(`/api/experiments/${encodeURIComponent(props.experiment.id)}/${format==='zip'?'bundle':'artifact'}`)
    if(!response.ok){const body=await response.json().catch(()=>({}));throw new Error(typeof body.detail==='string'?body.detail:'复现包导出失败')}
    const url=URL.createObjectURL(await response.blob())
    const link=document.createElement('a');link.href=url;link.download=`PulseLens_experiment_${props.experiment.id}.${format}`;link.click()
    setTimeout(()=>URL.revokeObjectURL(url),1000)
  }catch(error){exportError.value=error.message}
  finally{exporting.value=false}
}
</script>

<template>
  <section class="evaluation-evidence" aria-label="统一评估凭证">
    <div class="evidence-heading"><h3><Fingerprint :size="16"/>统一评估凭证</h3><div v-if="protocolFingerprint(experiment)" class="actions wrap"><button class="btn" :disabled="exporting||experiment.config?.artifact?.available===false" @click="exportArtifact('zip')"><Download :size="14"/>{{exporting?'正在导出…':'完整复现包 ZIP'}}</button><button class="text-btn" :disabled="exporting||experiment.config?.artifact?.available===false" @click="exportArtifact('json')">指标与逐用户 JSON</button></div></div>
    <p v-if="experiment.config?.artifact?.available===false" class="evaluation-time-note">复现文件当前不可用，无法导出；已保存的实验记录继续保留。</p>
    <p v-if="!protocol" class="evaluation-legacy">此历史实验未保存结构化的统一协议。保留原结果和日志，不能与新协议下的模型共同比较。</p>
    <template v-else>
      <dl class="evaluation-identities"><div><dt>协议指纹</dt><dd class="hash-value">{{protocolFingerprint(experiment)||'凭证缺失或不一致'}}</dd></div><div><dt>输入快照 SHA256</dt><dd class="hash-value">{{protocol.source?.snapshot_sha256||'未保存'}}</dd></div></dl>
      <dl v-if="experiment.config?.artifact?.sha256" class="evaluation-identities"><div><dt>逐用户 JSON SHA256</dt><dd class="hash-value">{{experiment.config.artifact.sha256}}</dd></div></dl>
      <div class="evaluation-splits"><div><span>训练事件</span><strong>{{number(protocol.split?.rows?.train??counts.train_rows)}}</strong><small>冻结训练历史与候选目录</small></div><div><span>验证事件</span><strong>{{number(protocol.split?.rows?.valid??counts.valid_rows)}}</strong><small>起点 {{boundary(protocol.split?.valid_start)}}</small></div><div><span>测试事件</span><strong>{{number(protocol.split?.rows?.test??counts.test_rows)}}</strong><small>起点 {{boundary(protocol.split?.test_start)}}</small></div></div>
      <p class="evaluation-time-note">按不同曝光时间点约 70% / 15% / 15% 划分，同一时间戳不跨分区，实际事件数以上述计数为准。时间显示为 UTC+8。验证与测试反馈均不更新训练历史。</p>
      <dl class="evaluation-rules"><div><dt>可见候选</dt><dd>{{number(counts.candidate_items)}} 个训练期已曝光视频</dd></div><div><dt>合格暖用户</dt><dd>{{number(counts.warm_users)}} 位，训练期至少两个不同相关视频</dd></div><div><dt>相关行为</dt><dd>观看 &gt;3 秒，或有已知点赞标记</dd></div><div><dt>目标与分母</dt><dd>每用户保留全部不同的合格未见相关视频；Recall 为命中数 / 目标数，再按用户平均</dd></div><div><dt>过滤规则</dt><dd>排除用户训练期所有已曝光视频；候选目录和已见过滤均冻结于训练段</dd></div></dl>
      <div class="evaluation-confidence"><h4>按用户 bootstrap · 95% 置信区间</h4><div><span>Recall@K</span><strong>{{intervalText(experiment.metrics?.ci95?.recall)}}</strong></div><div><span>NDCG@K</span><strong>{{intervalText(experiment.metrics?.ci95?.ndcg)}}</strong></div><p>区间描述当前用户队列上的抽样波动，不代表线上效果或上游数据已经核验。</p></div>
      <details v-if="ablation" class="evaluation-diagnostics"><summary>查看训练标签消融凭证：{{trainingVariantLabel(experiment)||'参见保存的训练规则'}}</summary><p>本实验保持共享评价目标，只改变训练侧标签。训练规则：{{ablation.label_formula||'未保存'}}。</p><dl class="evaluation-rules"><div><dt>原始正例事件 / 去重对</dt><dd>{{number(ablation.raw_positive_events)}} / {{number(ablation.raw_positive_pairs)}}</dd></div><div><dt>本组正例事件 / 去重对</dt><dd>{{number(ablation.selected_positive_events)}} / {{number(ablation.selected_positive_pairs)}}</dd></div><div><dt>保留 / 移除 / 新增正例事件</dt><dd>{{number(ablation.retained_positive_events)}} / {{number(ablation.dropped_positive_events)}} / {{number(ablation.added_positive_events)}}</dd></div><div><dt>已知正向互动事件（可重叠）</dt><dd><span v-for="[key,label] in [['liked','点赞'],['commented','评论'],['shared','转发'],['followed','关注'],['collected','收藏']]" :key="key">{{label}} {{number(ablation.known_action_positive_events?.[key])}}　</span></dd></div><div><dt>训练标签 SHA256</dt><dd class="hash-value">{{ablation.train_label_sha256||'未保存'}}</dd></div><div><dt>优化更新 / 批次</dt><dd>{{number(ablation.optimizer_triplet_updates)}} / {{number(ablation.optimizer_batch_updates)}}</dd></div></dl><p v-if="retainedHistory">固定测试队列仍保留 {{number(retainedHistory.users)}} 位用户，其中 {{number(retainedHistory.zero)}} 位在本组训练中没有正例，{{number(retainedHistory.one)}} 位只有一个正例。这些用户没有从指标分母移除。</p><p>评价用户不会因为本组训练标签更稀疏而被重新筛选。校准不能解释为已经消除因果时长偏差；互动未标记也不等于显式负反馈。</p></details>
      <details v-if="selection" class="evaluation-diagnostics"><summary>查看 BPR-MF 验证集选参</summary><p>本地 BPR-MF 实现：{{experiment.config.training.implementation}}。{{selection.test_used_for_selection===false?'测试段未用于选择参数或训练轮次。':'测试段使用情况请检查保存的选择协议。'}}</p><p>选中：维度 {{selection.selected?.factors??'未保存'}}，正则 {{selection.selected?.regularization??'未保存'}}，训练 {{selection.selected?.epochs??'未保存'}} 轮。</p><div class="table-scroll"><table><thead><tr><th>训练维度</th><th>正则</th><th>轮次</th><th class="numeric">验证 Recall</th><th class="numeric">验证 NDCG</th><th>选择</th></tr></thead><tbody><tr v-for="(trial,index) in selection.trials||[]" :key="index"><td>{{trial.config?.factors}}</td><td>{{trial.config?.regularization}}</td><td>{{trial.config?.epochs}}</td><td class="numeric">{{rankingPercent(trial.validation_metrics?.recall)}}</td><td class="numeric">{{rankingPercent(trial.validation_metrics?.ndcg)}}</td><td>{{selectedTrial(trial)?'选中':'—'}}</td></tr></tbody></table></div></details>
      <details class="evaluation-diagnostics"><summary>查看验证 / 测试覆盖与排除情况</summary><div class="table-scroll"><table><thead><tr><th>覆盖或排除口径</th><th class="numeric">验证段</th><th class="numeric">测试段</th></tr></thead><tbody><tr v-for="[key,label] in diagnostics" :key="key"><td>{{label}}</td><td class="numeric">{{number(counts.valid?.[key])}}</td><td class="numeric">{{number(counts.test?.[key])}}</td></tr></tbody></table></div><p><Info :size="13"/>相关事件按“非暖用户 → 冷视频 → 训练已见 → 重复目标 → 合格目标”的顺序互斥计数。用户数、视频数与事件数不可相加；重复相关事件不增加每用户目标数。</p></details>
    </template>
    <p v-if="exportError" class="error-message" role="alert">{{exportError}}</p>
  </section>
</template>
