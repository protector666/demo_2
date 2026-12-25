<script setup>
import { computed, nextTick, ref } from 'vue'
import { BookOpen, ChevronDown, ChevronLeft, ChevronRight } from 'lucide-vue-next'
import { sections, studies } from '../../vkGuide'
import VkFinding from './VkFinding.vue'

const model = defineModel({type:String,required:true})
const expanded = ref(false)
const anchor = ref(null)
const current = ref(null)
const index = computed(() => studies.findIndex(([id]) => id === model.value))
const active = computed(() => studies[index.value])

function close() {
  expanded.value = false
  anchor.value.focus()
}
function select(id) {
  model.value = id
  expanded.value = false
  nextTick(() => current.value.focus())
}
function step(offset) {
  select(studies[(index.value + offset + studies.length) % studies.length][0])
}
function move(event) {
  if (event.altKey || event.ctrlKey || event.metaKey) return
  const offset = {ArrowLeft:-1, ArrowRight:1, Home:-index.value, End:studies.length-1-index.value}[event.key]
  if (offset === undefined) return
  event.preventDefault()
  step(offset)
}
</script>

<template>
  <nav class="vk-nav" aria-label="VK 研究分区" @keydown.esc="expanded && close()">
    <div class="bar">
      <button class="anchor" ref="anchor" :aria-expanded="expanded" aria-controls="vk-directory"
        @click="expanded=!expanded">
        <BookOpen :size="17"/>研究导览<ChevronDown :size="15" :class="{flip:expanded}"/>
      </button>
      <button v-show="!expanded" ref="current" class="current" aria-pressed="true"
        aria-keyshortcuts="ArrowLeft ArrowRight Home End" title="左右键切换研究，Home / End 跳到首尾"
        @keydown="move" @click="expanded=true; anchor.focus()">{{active[1]}}</button>
      <span class="question">{{expanded?'各项研究独立取样或使用不同协议，收益不可直接相加。':active[2]}}</span>
      <div v-if="!expanded" class="step">
        <button aria-label="上一项研究" @click="step(-1)"><ChevronLeft :size="17"/></button>
        {{index+1}} / {{studies.length}}
        <button aria-label="下一项研究" @click="step(1)"><ChevronRight :size="17"/></button>
      </div>
    </div>
    <div v-show="expanded" id="vk-directory" class="directory">
      <template v-if="expanded">
        <VkFinding @open="select"/>
        <div class="groups">
          <section v-for="group in sections" :key="group.name">
            <strong>{{group.name}}</strong>
            <div class="items">
              <button v-for="[id,label,question] in group.items" :key="id" :title="question"
                :aria-pressed="model===id" @click="select(id)">{{label}}</button>
            </div>
          </section>
        </div>
      </template>
    </div>
  </nav>
</template>

<style scoped>
.vk-nav {margin-bottom:14px;background:var(--surface);border:1px solid var(--border);border-radius:14px}
.bar,.bar button,.step,.groups section,.items {display:flex;align-items:center}
.bar {gap:14px;padding:9px 14px}
button {color:var(--text);background:none;font:inherit;font-size:13px;border:0;border-radius:8px;padding:8px;white-space:nowrap}
button:hover,.items [aria-pressed=true],.anchor {background:var(--accent-soft);color:var(--accent)}
.anchor,.current {gap:7px;font-weight:650}
.anchor {padding-inline:12px}
.anchor:hover {box-shadow:inset 0 0 0 1px var(--accent)}
.flip {transform:rotate(180deg)}
.question,.step {font-size:13px;color:var(--muted)}
.step {margin-left:auto;gap:6px;white-space:nowrap;font-variant-numeric:tabular-nums}
.directory {display:grid;grid-template-columns:minmax(315px, 1fr) 1.75fr;gap:24px;padding:6px 18px 18px}
.groups {display:grid;grid-template-rows:repeat(3,1fr)}
.groups section {gap:10px;font-size:13px}
.groups section+section {border-top:1px solid var(--border)}
.groups strong {flex:none;color:var(--muted)}
.items {flex-wrap:wrap;gap:2px}
.items [aria-pressed=true] {font-weight:650}
@media(max-width:1250px){
  .directory {gap:12px}
  .groups section {align-items:flex-start;flex-direction:column;gap:2px;padding-block:6px}
}
@media(max-width:900px){
  .directory {grid-template-columns:1fr}
  .bar {flex-wrap:wrap;gap:6px}
  .question {order:1;width:100%}
}
</style>
