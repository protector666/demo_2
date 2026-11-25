<script setup>
import { computed,ref } from 'vue'
import { state,useQuery } from '../store'
import { number } from '../api'
import DataState from './DataState.vue'

const {data,loading,error,reload}=useQuery('/research/content',()=>({dataset_id:state.dataset}),false)
const scope=ref('warm')
const study=computed(()=>data.value?.summary)
const results=computed(()=>study.value?.results?.[scope.value])
const models=[{key:'popularity',label:'热门对照'},{key:'content',label:'内容 TF-IDF'}]
const recallMax=computed(()=>Math.max(0.006,...models.map(model=>results.value?.[model.key]?.recall||0)))
const separated=computed(()=>Object.values(results.value?.paired.metrics||{}).some(metric=>metric.interval_excludes_zero))
const pct=value=>value==null?'—':`${(Number(value)*100).toFixed(4)}%`
const points=value=>value==null?'—':`${(Number(value)*100).toFixed(4)} 个百分点`
const interval=value=>value?`[${(value.ci_lower*100).toFixed(4)}, ${(value.ci_upper*100).toFixed(4)}] 个百分点`:'—'
</script>
<template>
  <section class="panel content-benchmark" aria-label="训练期内容基线研究">
    <div class="panel-heading"><div><h2>内容 TF-IDF 基线 <span class="pill quiet">固定配方 · 独立研究</span></h2><p>训练期标题与标签构建用户画像；低历史诊断使用单独协议。</p></div><button class="text-btn" @click="reload">刷新内容研究</button></div>
    <div class="content-body">
      <DataState v-if="loading||error||!data" :loading="loading" :error="error" @retry="reload"/>
      <p v-else-if="!data.available" class="note-box">{{data.reason}} 一次性执行入口：<code>.venv\Scripts\python.exe scripts/run_content.py</code>。页面浏览不会启动拟合。</p>
      <template v-else>
        <div class="content-scope"><span :class="['pill',data.matches_active?'teal':'amber']">{{data.matches_active?'与当前数据版本一致':'历史内容研究版本'}}</span><span class="content-version">版本 {{study.dataset_version}}</span></div>
        <div class="content-actions"><div class="segmented" aria-label="内容研究评估协议"><button :class="{active:scope==='warm'}" :aria-pressed="scope==='warm'" @click="scope='warm'">原暖用户协议</button><button :class="{active:scope==='low_history'}" :aria-pressed="scope==='low_history'" @click="scope='low_history'">低历史诊断协议</button></div><div class="content-links"><a class="text-btn" :href="`/api/research/content/${study.version}/report`" target="_blank" rel="noopener">查看内容研究报告</a><a class="text-btn" :href="`/api/research/content/${study.version}/bundle`">下载内容研究证据 ZIP</a></div></div>
        <div class="content-layout">
          <div class="content-results">
            <div class="content-conclusion"><h3>{{separated?'当前准确性差值区间未跨 0':'未证明内容模型具有稳定优势'}}</h3><p>配对区间描述当前用户样本；更高的目录覆盖率不等于更好的准确性、线上体验或平台收益。</p></div>
            <div class="content-score-heading"><h3>Recall@10</h3><span>同候选、同目标</span></div>
            <div class="content-scores" role="img" :aria-label="`热门Recall ${pct(results.popularity.recall)}，内容Recall ${pct(results.content.recall)}`">
              <div v-for="model in models" :key="model.key" :class="['content-score',model.key]"><span>{{model.label}}</span><div class="content-score-track"><span :style="{width:`${results[model.key].recall/recallMax*100}%`}"></span></div><strong>{{pct(results[model.key].recall)}}</strong></div>
              <div class="content-score-axis"><span>0</span><span>{{pct(recallMax)}}</span></div>
            </div>
            <div class="content-table"><table aria-label="内容与热门测试结果"><thead><tr><th>模型</th><th class="numeric">Recall@10</th><th class="numeric">NDCG@10</th><th class="numeric">目录覆盖率</th></tr></thead><tbody><tr v-for="model in models" :key="model.key"><td><span :class="['content-model-mark',model.key]"></span>{{model.label}}</td><td class="numeric">{{pct(results[model.key].recall)}}</td><td class="numeric">{{pct(results[model.key].ndcg)}}</td><td class="numeric">{{pct(results[model.key].coverage)}}</td></tr></tbody></table></div>
            <p class="content-model-note">热门对照按不同相关训练用户数计数；内容画像取不同训练正例视频。</p>
            <div class="content-intervals"><p v-for="(label,key) in {recall:'Recall',ndcg:'NDCG'}" :key="key"><strong>{{label}} 内容−热门：{{points(results.paired.metrics[key].difference)}}</strong><br>95%配对区间 {{interval(results.paired.metrics[key])}}。{{results.paired.metrics[key].interval_excludes_zero?'当前区间未跨0；不能外推平台收益。':'当前区间包含0，未证明稳定优势。'}}</p></div>
          </div>
          <aside class="content-method" aria-label="内容研究分母与方法"><h3>评估分母与方法</h3><dl><div><dt>测试用户</dt><dd>{{number(results.users)}} 位</dd></div><div><dt>不同目标</dt><dd>{{number(results.targets)}} 个</dd></div><div><dt>训练候选</dt><dd>{{number(study.model.catalog)}} 项</dd></div><div><dt>文本特征</dt><dd>{{number(study.model.features)}} 个</dd></div><div><dt>实际拟合</dt><dd>{{study.model.fits}} 次</dd></div><div><dt>区间方法</dt><dd>用户配对抽样</dd></div></dl><p>测试分母：{{number(results.users)}} 位用户、{{number(results.targets)}} 个不同目标；两个模型使用相同候选与目标。</p><p>训练期标题与标签；标准内容向量基线，不属于深度模型。</p></aside>
        </div>
        <p class="note-box content-recipe-note">固定配方，无测试选参。页面日期、分类与完播阈值不改变已冻结结果。</p>
        <template v-if="scope==='low_history'">
          <p>只放宽用户历史资格；仍排除训练目录外冷视频。零画像回退热门，不能据此声称已解决真实线上冷启动。</p>
          <p>零命中只描述当前样本；配对区间退化为 [0,0] 时，不能证明总体无差异。</p>
          <div class="content-table"><table><thead><tr><th>训练历史组</th><th>用户 / 目标</th><th>零画像</th><th>内容NDCG</th><th>热门NDCG</th><th>配对NDCG区间</th><th>解释边界</th></tr></thead><tbody><tr v-for="group in study.groups" :key="group.key"><td>{{group.label}}</td><td>{{number(group.users)}} / {{number(group.targets)}}</td><td>{{number(group.zero_profiles)}}</td><td>{{pct(group.content.ndcg)}}</td><td>{{pct(group.popularity.ndcg)}}</td><td>{{interval(group.paired?.metrics.ndcg)}}</td><td>{{group.warning}}</td></tr></tbody></table></div>
        </template>
        <details><summary>验证诊断与排除量</summary><p>固定配方，无超参数搜索；验证仅诊断，未根据测试选参。</p><div class="content-table"><table><thead><tr><th>模型</th><th>验证Recall</th><th>验证NDCG</th></tr></thead><tbody><tr v-for="(label,key) in {popularity:'热门',content:'内容TF-IDF'}" :key="key"><td>{{label}}</td><td>{{pct(data.validation[scope][key].recall)}}</td><td>{{pct(data.validation[scope][key].ndcg)}}</td></tr></tbody></table></div><pre>{{JSON.stringify(study.counts[scope],null,2)}}</pre></details>
        <details><summary>配方、来源与能力边界</summary><p>模型 {{study.version}}；零项目向量 {{number(study.model.zero_item_vectors)}}，零训练画像 {{number(study.model.zero_train_profiles)}}。未知文本目标保留。</p><p>当前协议 {{results.protocol_fingerprint}}</p><p>源快照 SHA256 {{study.snapshot_sha256}}</p><p>清单 SHA256 {{data.manifest_sha256}}</p><ul><li v-for="text in study.limitations" :key="text">{{text}}</li></ul></details>
      </template>
    </div>
  </section>
</template>
<style scoped>
.content-benchmark .panel-heading,.content-benchmark h2{flex-wrap:wrap}
.content-body{padding:18px 22px 24px;font-size:13px;line-height:1.8}
.content-scope,.content-actions{display:flex;flex-wrap:wrap;gap:12px 18px;align-items:center;margin:4px 0 19px}
.content-version{font-size:12px;color:var(--muted);overflow-wrap:anywhere}
.content-actions{justify-content:space-between;margin-bottom:24px}
.content-actions a{text-decoration:none}
.content-links{display:flex;gap:17px;flex-wrap:wrap}
.content-layout{display:grid;grid-template-columns:minmax(0,1fr) 236px;gap:25px}
.content-results{min-width:0}
.content-conclusion{border-left:3px solid var(--purple);padding-left:15px;margin-bottom:24px}
.content-conclusion h3{font-size:21px;font-weight:600;line-height:1.6}
.content-conclusion p{font-size:12px;margin-top:7px;color:var(--muted)}
.content-score-heading{display:flex;justify-content:space-between;gap:12px;align-items:center}
.content-score-heading h3{font-size:15px}
.content-score-heading>span{font-size:12px;color:var(--muted)}
.content-scores{margin:20px 0 24px;display:grid;gap:17px}
.content-score{display:grid;grid-template-columns:108px minmax(0,1fr) 77px;align-items:center;gap:12px;font-size:13px}
.content-score strong{text-align:right;font-size:14px;font-weight:600;font-variant-numeric:tabular-nums}
.content-score-track{height:11px;background:var(--subtle)}
.content-score-track>span{height:100%;display:block;background:var(--chart-1)}
.content-score.popularity .content-score-track>span{background:var(--chart-3)}
.content-score-axis{display:flex;justify-content:space-between;margin-left:120px;margin-right:89px;font-size:12px;color:var(--muted)}
.content-table{max-width:100%;overflow:auto;margin:12px 0}
.content-table table{min-width:550px;width:100%;border-collapse:collapse;text-align:left}
.content-model-mark{display:inline-block;width:7px;height:7px;margin-right:8px;vertical-align:1px;background:var(--chart-3)}
.content-model-mark.content{background:var(--chart-1);border-radius:50%}
.content-model-note{font-size:12px;color:var(--muted)}
.content-intervals{padding:13px 15px;margin-top:18px;border-radius:6px;background:var(--subtle)}
.content-intervals p{font-size:12px;line-height:1.9}
.content-intervals p+p{margin-top:12px}
.content-intervals strong{font-weight:500;color:var(--text)}
.content-method{border-left:1px solid var(--border);padding-left:23px;font-size:12px}
.content-method h3{font-size:14px;margin-bottom:9px}
.content-method dl{margin:0}
.content-method dl>div{display:flex;justify-content:space-between;gap:10px;padding:12px 0;border-bottom:1px solid var(--border)}
.content-method dt{color:var(--muted)}
.content-method dd{margin:0;text-align:right;font-size:14px;font-weight:500;font-variant-numeric:tabular-nums}
.content-method p{font-size:12px;margin-top:15px;color:var(--muted)}
.content-body .content-recipe-note{margin-top:24px;font-size:12px}
th,td{padding:12px;border-bottom:1px solid var(--border)}
details{margin-top:18px;border-top:1px solid var(--border);padding-top:13px}
summary{cursor:pointer;color:var(--purple);padding:6px 0;font-size:13px}
details p{margin-top:11px}
pre{white-space:pre-wrap;overflow-wrap:anywhere}
.content-body p,.content-body code{overflow-wrap:anywhere}
ul{padding-left:20px}
@media(max-width:1200px){
  .content-layout{grid-template-columns:minmax(0,1fr);gap:22px}
  .content-method{border-left:0;border-top:1px solid var(--border);padding:19px 0 0}
  .content-method dl{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:0 24px}
}
@media(max-width:600px){
  .content-body{padding:17px}
  .content-scope{gap:10px;margin-bottom:15px}
  .content-actions{gap:12px;margin-bottom:21px}
  .content-links{gap:8px 18px}
  .content-conclusion h3{font-size:19px}
  .content-conclusion{padding-left:12px}
  .content-score{grid-template-columns:91px minmax(0,1fr) 75px;gap:8px;font-size:12px}
  .content-score-axis{margin-left:99px;margin-right:83px}
  .content-method dl{grid-template-columns:repeat(2,minmax(0,1fr));gap:0 18px}
  .content-method dl>div{gap:7px;flex-wrap:wrap}
}
</style>
