<script setup lang="ts">
import { computed, ref } from 'vue'
import { ChevronDown } from '@lucide/vue'
import type { Api } from '../api/client'
import { amount, label } from '../ui'

const props = defineProps<{ summary: Api['ExpenseSummary']; citations: Api['Citation'][] }>()
defineEmits<{ source: [citation: Api['Citation']] }>()
const details = ref(false)
const showRail = computed(() => props.summary.rail_status !== 'not_in_scope' && props.summary.rail_cny !== null)
// 同一条款可以覆盖多晚，点击时还要对应当晚的适用日期。
const rows = computed(() => {
  const refs = new Map(props.citations.map(c => [c.clause_id + '/' + c.as_of, c]))
  return props.summary.nights.map(n => ({
    ...n, source: n.clause_id ? refs.get(n.clause_id + '/' + n.as_of) : undefined,
  }))
})
</script>

<template>
  <div class="fees">
    <div class="metric-row">
      <div><span>已知支出</span><b>{{ amount(summary.known_cny) }}</b></div>
      <div class="green"><span>预计标准内</span><b>{{ amount(summary.within_cny) }}</b></div>
      <div :class="{ amber: summary.excess_cny && summary.excess_cny !== '0.00' }"><span>超标</span><b>{{ amount(summary.excess_cny) }}</b></div>
      <div :class="{ accent: summary.pending_cny && summary.pending_cny !== '0.00' }"><span>待核</span><b>{{ amount(summary.pending_cny) }}</b></div>
    </div>
    <div v-if="rows.length || showRail" class="fee-scroll">
      <table aria-label="逐项费用">
        <thead><tr><th>费用项目</th><th>实付</th><th>上限</th><th>标准内</th><th>超标 / 状态</th></tr></thead>
        <tbody>
          <tr v-for="n in rows" :key="n.night_index">
            <td>住宿 · {{ n.stay_date?.slice(5) || '第 ' + n.night_index + ' 晚' }}</td>
            <td data-label="实付">{{ amount(n.paid_cny) }}</td>
            <td data-label="上限">{{ n.cap_cny === null ? '待核' : amount(n.cap_cny) }}</td>
            <td data-label="标准内">{{ n.within_cny === null ? '—' : amount(n.within_cny) }}</td>
            <td data-label="超标" :class="{ amber:n.excess_cny && n.excess_cny !== '0.00' }">
              {{ n.excess_cny === null ? '待核' : n.excess_cny === '0.00' ? '未超标' : amount(n.excess_cny) }}
            </td>
          </tr>
          <tr v-if="showRail">
            <td>高铁 · 合计</td><td data-label="实付">{{ amount(summary.rail_cny) }}</td>
            <td data-label="上限">{{ summary.rail_status === 'estimated_within' ? '按实付' : '—' }}</td>
            <td data-label="标准内">{{ summary.rail_status==='estimated_within' ? amount(summary.rail_cny) : '—' }}</td>
            <td data-label="状态" :class="{accent:summary.rail_status==='pending'}">{{ label(summary.rail_status) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-if="summary.unknown_items.length" class="small">尚未计入 {{ summary.unknown_items.map(k => k==='rail' ? '高铁' : '住宿').join('、') }}费用</p>
    <p v-if="summary.conditional_cny" class="small">若{{ summary.condition }}，预计合计 {{ amount(summary.conditional_cny) }}</p>
    <button v-if="rows.length" class="plain fee-toggle" :aria-expanded="details" @click="details = !details">
      {{ details ? '收起计算过程' : '查看逐晚公式' }}<ChevronDown :size="14" :class="{flip:details}"/>
    </button>
    <div v-if="details" class="formulas">
      <p v-for="n in rows" :key="n.night_index">
        第 {{ n.night_index }} 晚 · {{ n.as_of }}{{ n.stay_date ? '' : ' 暂估' }} ·
        <button v-if="n.source" class="source-link" :aria-label="'查看第 ' + n.night_index + ' 晚依据'"
          @click="$emit('source', n.source)">{{ n.clause_id }}</button>
        <span v-else>暂无唯一适用条款</span><br>
        {{ n.formula }}<template v-if="n.within_cny !== null"> = {{ amount(n.within_cny) }}，超标 {{ amount(n.excess_cny) }}</template>
      </p>
    </div>
  </div>
</template>
