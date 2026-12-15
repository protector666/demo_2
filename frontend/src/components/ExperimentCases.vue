<script setup>
import { computed,ref } from 'vue'
import { useQuery } from '../store'
import { rankingPercent } from '../experiments'
import DataState from './DataState.vue'

const props=defineProps({id:{type:String,required:true}})
const page=ref(1), outcome=ref('all'), q=ref(''), draft=ref('')
const {data,loading,error,reload}=useQuery(()=>'/experiments/'+props.id+'/cases',
  ()=>({outcome:outcome.value,page:page.value,q:q.value}),false)
const item=computed(()=>data.value?.item)
function filter(kind) {
  outcome.value=kind
  q.value=draft.value.trim()
  page.value=1
}
</script>

<template>
  <section class="cases" aria-label="测试用户案例">
    <h3>测试用户案例</h3>
    <p>按用户编号排序。绿色标出榜单中命中的测试目标，未命中表示前 K 位没有目标视频。</p>
    <form @submit.prevent="filter(outcome)">
      <select :value="outcome" aria-label="案例类型" @change="filter($event.target.value)">
        <option value="all">全部用户</option><option value="hit">命中 {{data?.hits}}</option><option value="miss">未命中 {{data?.misses}}</option>
      </select>
      <input type="search" v-model="draft" placeholder="输入用户编号" maxlength="150" aria-label="用户编号"/>
      <button class="btn">查找</button>
    </form>
    <DataState v-if="loading||error" :loading="loading" :error="error" @retry="reload"/>
    <template v-else-if="item">
      <strong>用户 {{item.user_id}} · 命中 {{item.hit_count}} / {{item.target_ids.length}} 个目标</strong>
      <p>Recall {{rankingPercent(item.recall)}} · NDCG {{rankingPercent(item.ndcg)}}</p>
      <p>测试目标</p><div class="chips"><span v-for="id in item.target_ids" :key="id" :class="{hit:item.ranking.includes(id)}">{{id}}</span></div>
      <p>推荐榜单</p><ol class="chips"><li v-for="(id,i) in item.ranking" :key="id" :class="{hit:item.target_ids.includes(id)}"><b>{{i+1}}</b> {{id}} {{item.target_ids.includes(id)?'✓':''}}</li></ol>
      <footer><button class="text-btn" :disabled="page<=1" @click="page--">上一位</button>
        {{page}} / {{data.total}}<button class="text-btn" :disabled="page>=data.total" @click="page++">下一位</button></footer>
    </template>
    <p v-else role="status">没有匹配的测试用户。</p>
  </section>
</template>

<style scoped>
.cases{margin-top:20px;border:1px solid var(--border);padding:18px;border-radius:10px;font-size:13px;overflow-wrap:anywhere}
p{line-height:1.65;color:var(--muted);margin:9px 0}
form,.chips,footer{display:flex;gap:7px;align-items:center;flex-wrap:wrap;padding:0;margin:0}
form{margin:16px 0}
input,select{color:var(--text);background:var(--surface);padding:8px;max-width:100%;border:1px solid var(--border);border-radius:7px}
input{flex:1 1 120px;min-width:0}
.chips>*{display:block;padding:5px 8px;background:var(--subtle);border-radius:6px;font-variant-numeric:tabular-nums}
.chips b{color:var(--muted);margin-right:3px}
.chips .hit{background:#12895c20;box-shadow:inset 0 0 0 1px #12895c88}
footer{margin-top:16px;justify-content:space-between}
</style>
