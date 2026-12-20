<script setup>
defineProps({items:Array,label:String})
const model = defineModel({type:String, required:true})
function move(event) {
  if (event.altKey || event.metaKey || event.ctrlKey) return
  const buttons = [...event.currentTarget.querySelectorAll('button:enabled')]
  const current = buttons.indexOf(event.target)
  if (current < 0) return
  const length = buttons.length
  const next = {ArrowRight:(current+1)%length, ArrowLeft:(current+length-1)%length, Home:0, End:length-1}[event.key]
  if (next === undefined) return
  event.preventDefault()
  buttons[next].focus()
  buttons[next].click()
}
</script>

<template>
  <div class="research-tabs" :class="{dense:items.length===6}" role="group" @keydown="move" :aria-label="label">
    <button v-for="[id,name] in items" :key="id" type="button" :aria-pressed="id===model"
      @click="model=id">{{name}}</button>
  </div>
</template>

<style scoped>
@media(max-width:600px){
  .app .research-tabs.dense{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:5px;border:0}
  .app .research-tabs.dense button{padding:9px 3px;border:1px solid var(--border);border-radius:8px;font-size:13px;background:var(--surface)}
  .app .research-tabs.dense button[aria-pressed=true]{background:var(--accent-soft);border-color:var(--accent)}
}
</style>
