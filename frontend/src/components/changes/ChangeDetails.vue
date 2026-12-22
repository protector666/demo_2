<script setup>
import { ref } from 'vue'
import { X } from 'lucide-vue-next'
import { number } from '../../api'
import { useQuery } from '../../store'
import DataState from '../DataState.vue'
import Pagination from '../Pagination.vue'
import { metrics, value, formula, fraction } from './format'
import { settings } from './scope'

const props = defineProps({analysis:Object, selection:Object})
defineEmits(['close'])
const page = ref(1)
const decimal = n => n==null ? '—' : Number(n.toFixed(6))
const {data,loading,error,reload} = useQuery('/change-analysis/details',()=>({
  ...settings(), ...props.selection.params, page:page.value, expected:props.analysis.fingerprint,
}))
</script>
<template>
  <div class="drawer-backdrop" @click.self="$emit('close')">
    <section class="drawer change-details" role="dialog" aria-modal="true" aria-labelledby="detail-name">
      <div class="drawer-heading">
        <div><h2 id="detail-name">{{ metrics[analysis.metric] }}复算</h2><p>{{ selection.title }}</p></div>
        <button type="button" class="icon-btn" aria-label="关闭复算" @click="$emit('close')"><X :size="18"/></button>
      </div>
      <DataState v-if="error||loading" :error="error" :loading="loading" @retry="reload"/>
      <template v-else-if="data">
        <div class="detail-total">
          <strong>{{ value(data.total.value,analysis.metric) }}</strong>
          <span>{{ fraction(data.total,analysis.metric) }}<template v-if="data.total.small"> · 样本不足</template></span>
        </div>
        <p>{{ formula(analysis) }}。{{ selection.params.paired?'仅计两期共同用户的有效记录。':'按全部匹配日志复算。' }}计入列是该行对分子的贡献，“—” 表示分子和分母均不计入。</p>
        <Pagination :total="data.total.rows" v-model:page="page" :size="data.size"/>
        <div class="table-scroll" tabindex="0" aria-label="复算明细，可横向滚动">
          <table>
            <thead><tr><th>观测期</th><th>用户 / 视频 ID</th><th>分组</th><th>观看 / 时长（秒）</th><th>观看比例</th><th>点赞</th><th>计入</th></tr></thead>
            <tbody><tr v-for="row in data.items" :key="row.id">
              <td>{{ row.period }}</td><td>{{ row.user_id }} / {{ row.video_id }}</td>
              <td>{{ row.label }}</td><td :title="[row.watch_time,row.duration].join(' / ')">{{ decimal(row.watch_time) }} / {{ decimal(row.duration) }}</td>
              <td :title="String(row.watch_ratio??'')">{{ value(row.watch_ratio,'completion_rate') }}</td>
              <td>{{ row.liked==null?'未知':row.liked?'是':'否' }}</td><td><strong>{{ decimal(row.score) }}</strong></td>
            </tr></tbody>
          </table>
        </div>
        <p>版本 {{ analysis.source.version }} · 每页 {{ number(data.size) }} 条</p>
      </template>
    </section>
  </div>
</template>
<style scoped>
.drawer.change-details{width:min(100%,1010px);font-variant-numeric:tabular-nums}
.change-details p{margin:6px 0 12px;color:var(--muted);font-size:13px;line-height:1.7}
.detail-total{display:flex;align-items:baseline;gap:18px;flex-wrap:wrap}
.detail-total strong{font-size:28px;color:var(--accent)}
.change-details th,.change-details td{white-space:nowrap;padding:12px 10px}
.change-details th:last-child,.change-details td:last-child{text-align:right}
</style>
