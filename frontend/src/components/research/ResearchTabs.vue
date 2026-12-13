<script setup>
defineProps({items:Array,label:String})
const model = defineModel({type:String, required:true})
</script>

<template>
  <div class="research-tabs" role="group" :aria-label="label">
    <button v-for="[id,name] in items" :key="id" type="button" :aria-pressed="id===model"
      @click="model=id">{{name}}</button>
  </div>
</template>
