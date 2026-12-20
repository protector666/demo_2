<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { UsersRound, ChevronRight, X, Plus, Bookmark, Trash2, ArrowRight, ListFilter, LoaderCircle } from 'lucide-vue-next'
import { state, selectedDataset, navigateWorkspace, params, notify } from '../store'
import { definition, describeRule, pages, parseRule, readShelf, segments, shelfKey, trail } from '../cohorts'
import { defaultView, routeState } from '../workspace-route'
import { number, queryString, request } from '../api'
import { useDialogFocus } from './dialog'

const opened = ref(false), editing = ref(false), entries = ref([])
const form = reactive({name:'', min:1, max:'', segment:'all'})
const preview = ref(null), error = ref(''), storageError = ref(''), removing = ref(null)
const version = computed(()=>selectedDataset.value?.version)
const active = computed(()=>parseRule(state.cohort))
const links = computed(()=>['overview','behaviors','users','reports'].filter(key=>key!==state.page))
const steps = computed(()=>trail(history.state?.steps, state))
const valid = computed(()=>Number.isInteger(form.min) && form.min>=1 && form.min<=200000 &&
  (form.max==='' || (Number.isInteger(form.max) && form.max>=form.min && form.max<=200000)))
const sample = computed(()=>definition(state, version.value, {...form,name:'预览'}))
const query = computed(()=>opened.value && editing.value && valid.value && version.value
  ? queryString(params({cohort:JSON.stringify(sample.value),page_size:1})) : '')
watch(query, (value, _, cleanup)=>{
  preview.value=null
  error.value=''
  if(!value)return
  const controller=new AbortController()
  const timer=setTimeout(async()=>{
    try {
      const data=await request('/users?'+value,{signal:controller.signal})
      if (!controller.signal.aborted) preview.value=data
    } catch(e) {if(!controller.signal.aborted)error.value=e.message}
  },260)
  cleanup(()=>{clearTimeout(timer); controller.abort()})
})
function close(){opened.value=false; removing.value=null}
useDialogFocus(()=>opened.value,close,'.cohort-drawer[role="dialog"]')
watch(()=>[state.page,version.value],close)
function read(){
  storageError.value=''
  try{entries.value=readShelf(localStorage,state.dataset)}
  catch(e){storageError.value=e.message; entries.value=[]}
}
function create(label){
  read()
  Object.assign(form,{name:'',min:1,max:'',segment:Object.keys(segments).find(k=>segments[k]===label)||'all'})
  opened.value=true
  editing.value=true
  removing.value=null
}
defineExpose({create})
function show(){
  read()
  if (!entries.value.length && !storageError.value) {create();return}
  editing.value=false
  opened.value=true
}
function persist(items){
  try{
    localStorage.setItem(shelfKey(state.dataset), JSON.stringify(items))
    entries.value=items
    return true
  }catch{storageError.value='浏览器未能保存群体，请检查本机存储空间与权限。';return false}
}
function apply(item, index=item.steps.length-1){
  const scope=routeState(item.steps[index])
  if (parseRule(item.raw)?.version!==version.value || scope.dataset!==state.dataset) return
  navigateWorkspace(scope.page, state.dataset, {...scope,cohort:item.raw},item.steps.slice(0,index))
  close()
}
function save(){
  if(!valid.value || !form.name.trim() || !preview.value?.total)return
  read()
  if(storageError.value)return
  if(entries.value.some(item=>{const rule=parseRule(item.raw);return rule.version===version.value && rule.name===form.name.trim()})){
    notify('同一版本内已有同名群体，请更换名称。',true);return
  }
  const item={raw:JSON.stringify(definition(state,version.value,form)),steps:steps.value}
  if(persist([item,...entries.value])){apply(item);notify('群体已保存在本机浏览器')}
}
function remove(item){
  if(removing.value!==item.raw){removing.value=item.raw;return}
  read()
  if(storageError.value)return
  if(persist(entries.value.filter(other=>other.raw!==item.raw))){
    removing.value=null
    if(state.cohort===item.raw)leave()
  }
}
function leave(){
  navigateWorkspace(state.page,state.dataset,{cohort:'',pageNumber:1,profile:''})
}
function drill(page){
  if (page !== 'reports') return navigateWorkspace(page)
  const detail = state.page === 'behaviors' ? {
    reportKind:'behaviors', query:state.query, orderBy:state.orderBy, direction:state.direction,
  } : {}
  navigateWorkspace('reports',state.dataset,{...defaultView,reportTab:'export',...detail})
}
</script>

<template>
  <section class="cohort-line" aria-label="分析范围">
    <button class="cohort-pick" :class="{selected:state.cohort}" @click="show" aria-label="管理用户群体" aria-haspopup="dialog">
      <UsersRound :size="16"/>{{ state.cohort ? active?.name || '无效群体' : '用户群体' }}<ChevronRight :size="14"/>
    </button>
    <span class="scope-caption" v-if="state.cohort" :title="describeRule(active)">{{describeRule(active)}}</span>
    <button v-if="state.cohort" class="text-btn" @click="leave">退出群体</button>
    <button v-else class="text-btn" @click="create()"><Plus :size="15"/>新建群体</button>
    <nav aria-label="沿用筛选分析">
      <span>沿用筛选 <ArrowRight :size="13"/></span>
      <button v-for="key in links" :key="key" @click="drill(key)">{{pages[key]}}</button>
    </nav>
  </section>
  <Teleport to=".app" v-if="opened">
    <div class="drawer-backdrop" @click.self="close">
      <section class="drawer cohort-drawer" role="dialog" aria-modal="true" aria-label="管理用户群体">
        <div class="drawer-heading">
          <div><span class="muted">{{selectedDataset.name}}</span><h2>用户群体</h2></div>
          <button class="icon-btn" aria-label="关闭用户群体" @click="close"><X :size="20"/></button>
        </div>
        <div class="cohort-tabs">
          <button :aria-pressed="!editing" @click="editing=false;read()"><Bookmark :size="15"/>已保存 · {{entries.length}}</button>
          <button :aria-pressed="editing" @click="create()"><Plus :size="16"/>新建群体</button>
        </div>
        <p class="error-message" v-if="storageError" role="alert">{{storageError}}</p>
        <form v-if="editing" @submit.prevent="save">
          <div class="cohort-snapshot">
            <div class="snapshot-title"><ListFilter :size="16"/>成员选取条件</div>
            <p>{{describeRule(sample)}}</p>
            <small>版本 {{version}}</small>
          </div>
          <p class="hint">按当前全局筛选选人，忽略列表搜索和已选群体。保存后，调整查看时段不会改变成员。</p>
          <label>群体名称<input v-model="form.name" required maxlength="40" placeholder="例如，交互 20 次以上的用户"/></label>
          <div class="bounds">
            <label>最少交互次数<input type="number" required min="1" max="200000" v-model.number="form.min"/></label>
            <label>最多交互次数<input type="number" min="1" max="200000" placeholder="不限" v-model.number="form.max"/></label>
          </div>
          <label>活跃度分群<select v-model="form.segment" aria-label="活跃度分群">
            <option v-for="(label,key) in segments" :key="key" :value="key">{{label}}</option>
          </select></label>
          <p class="hint">近似完播率达到 60% 归入深度观看。其余用户中，交互满 50 次归入高频探索，余下为轻度浏览。</p>
          <div class="match" aria-live="polite">
            <p v-if="!valid">请输入 1 至 200,000 的整数，最多次数不能小于最少次数。</p>
            <p v-else-if="error" role="alert">{{error}}</p>
            <template v-else-if="preview">
              <div><strong>{{number(preview.total)}}</strong> 位用户</div>
              <div><strong>{{number(preview.matched_rows)}}</strong> 条交互</div>
            </template>
            <p v-else><LoaderCircle class="spinning" :size="15"/> 正在核对成员…</p>
          </div>
          <p class="hint" v-if="preview?.total===0">没有符合条件的用户，请放宽条件后重试。</p>
          <button class="btn primary full-width" :disabled="!valid||!preview?.total||!form.name.trim()||!!storageError">
            <Bookmark :size="16"/>保存并应用
          </button>
        </form>
        <template v-else>
          <p class="hint">群体仅保存在本机浏览器。选择路径中的任一步，可按保存时的筛选继续分析。</p>
          <div v-if="!entries.length" class="inline-empty">暂无保存的群体</div>
          <article class="saved-cohort" v-for="item in entries" :key="item.raw">
            <header><strong>{{parseRule(item.raw).name}}</strong>
              <button class="text-btn" @click="remove(item)"><Trash2 :size="14"/>{{removing===item.raw?'确认删除':'删除'}}</button>
            </header>
            <p>{{describeRule(parseRule(item.raw))}}</p>
            <small>版本 {{parseRule(item.raw).version}}</small>
            <p v-if="version!==parseRule(item.raw).version" class="error-message">版本已变化，请先恢复原版本。</p>
            <template v-else>
              <div class="steps">
                <template v-for="(href,i) in item.steps" :key="i">
                  <ChevronRight v-if="i" :size="12"/>
                  <button @click="apply(item,i)">{{pages[routeState(href).page]}}</button>
                </template>
              </div>
              <button class="btn" @click="apply(item)">继续分析 <ArrowRight :size="15"/></button>
            </template>
          </article>
        </template>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.cohort-line,.cohort-line nav,.cohort-line button,.cohort-tabs,.cohort-tabs button,.snapshot-title,.saved-cohort header,.steps,.match {display:flex;align-items:center}
.cohort-line {gap:14px;margin:-8px 0 12px;flex-wrap:wrap;font-size:13px}
.cohort-line nav {margin-left:auto;gap:18px;flex-wrap:wrap}
.cohort-line nav span {display:flex;align-items:center;gap:5px}
.cohort-line nav button {min-height:32px}
.cohort-line nav span,.scope-caption,.hint,.cohort-drawer small {color:var(--muted);font-size:12px}
.scope-caption {max-width:36%;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.cohort-line button,.steps button,.cohort-tabs button {gap:5px;color:var(--accent);border:0;background:none;padding:5px 0;font-size:13px;cursor:pointer;font-weight:500}
.cohort-line .cohort-pick {border-radius:6px;padding:7px 11px;background:var(--surface);border:1px solid var(--border);color:var(--text);overflow-wrap:anywhere}
.cohort-line .selected,.cohort-line .cohort-pick:hover {background:var(--accent-soft);color:var(--accent)}
.cohort-line nav button:hover,.steps button:hover {text-decoration:underline}
.cohort-drawer {width:492px;overflow-wrap:anywhere}
.cohort-tabs {gap:24px;border-bottom:1px solid var(--border);margin-bottom:22px}
.cohort-tabs button {height:42px;gap:7px;border-bottom:2px solid transparent;color:var(--muted)}
.cohort-tabs button[aria-pressed=true] {color:var(--accent);border-color:currentColor;font-weight:600}
.cohort-snapshot,.saved-cohort {padding:17px 18px;border-radius:10px;background:var(--subtle)}
.snapshot-title {gap:7px;color:var(--accent);font-size:13px;font-weight:600}
.cohort-drawer p {font-size:13px;line-height:1.7;margin:8px 0}
.cohort-drawer .hint {font-size:12px;margin:12px 0 20px}
.cohort-drawer label {display:grid;gap:8px;font-size:13px;margin-top:18px;min-width:0}
.cohort-drawer :is(input,select) {width:100%;min-width:0;padding:0 12px;height:40px;background:var(--surface);border:1px solid var(--border);border-radius:7px;color:var(--text)}
.bounds,.match {display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
.match {background:var(--accent-soft);border-radius:9px;padding:18px;margin:24px 0 16px;font-size:12px;color:var(--accent)}
.match strong {font-size:23px;font-variant-numeric:tabular-nums;margin-right:4px}
.match p {grid-column:1/-1;margin:0}
.saved-cohort {margin:14px 0;border:1px solid var(--border);background:var(--surface)}
.saved-cohort header {justify-content:space-between;gap:12px}
.saved-cohort .text-btn {flex-shrink:0;color:var(--muted)}
.steps {gap:6px;flex-wrap:wrap;color:var(--muted);margin:12px 0}
</style>
