<script setup lang="ts">
import { BookMarked, Check, Minus } from '@lucide/vue'
import { computed } from 'vue'
import type { Api } from '../api/client'
import { label, amount } from '../ui'
import FeeTable from './FeeTable.vue'

const props = defineProps<{ record:Api['Draft'] | Api['TicketSnapshot'] }>()
defineEmits<{source:[citation:Api['Citation']]}>()
const f = computed(() => props.record.fields)
const references = computed(() => Array.from(new Map(props.record.citations.map(c => [c.clause_id,c])).values()))
</script>

<template>
  <h3>{{ label(record.kind) }} · {{ f.city || '目的地待补' }}</h3>
  <dl class="facts">
    <dt>出差事由</dt><dd>{{ f.purpose || '待补充' }}</dd>
    <dt v-if="f.origin">行程</dt><dd v-if="f.origin">{{ f.origin }} → {{ f.city }}</dd>
    <dt>起止日期</dt><dd>{{ f.start_date || '待补' }} 至 {{ f.end_date || '待补' }}</dd>
    <dt v-if="f.budget">预算范围</dt><dd v-if="f.budget">{{ amount(f.budget.min_cny) }} 至 {{ amount(f.budget.max_cny) }}</dd>
    <template v-if="record.summary">
      <dt>申报范围</dt><dd>{{ f.expense_scope ? label(f.expense_scope) : '根据已列费用预审' }}</dd>
      <template v-if="f.expense_scope !== 'rail' && (record.summary.nights.length || f.check_in || f.check_out)">
        <dt>入住与退房</dt><dd>{{ f.check_in || '待补' }} 至 {{ f.check_out || '待补' }}</dd>
      </template>
      <template v-if="f.expense_scope !== 'hotel' && f.train_round_trip_total_cny && f.train_round_trip_total_cny !== '0.00'">
        <dt>交通席别</dt><dd>{{ label(f.train_seat) }}</dd>
        <dt>乘车日期</dt><dd>{{ f.rail_dates?.join('、') || '待补' }}</dd>
      </template>
      <dt>普通票据</dt><dd>{{ label(f.receipt_status) }}</dd>
    </template>
  </dl>
  <FeeTable v-if="record.summary" :summary="record.summary" :citations="record.citations" @source="$emit('source', $event)"/>
  <template v-if="record.materials.required.length">
    <h3>材料清单</h3>
    <div v-for="key in record.materials.required" :key="key" class="material">
      <span>{{ label(key) }}</span>
      <span v-if="record.materials.declared.includes(key)" class="green"><Check :size="15"/>已声明，待核验</span>
      <span v-else class="amber"><Minus :size="15"/>缺失</span>
    </div>
  </template>
  <h3>适用依据</h3>
  <div class="citations">
    <button v-for="c in references" :key="c.chunk_id" @click="$emit('source',c)">
      <BookMarked :size="14"/>{{ c.document_id }} {{ c.version }} · {{ c.title.split(' · ')[1] }}
    </button>
  </div>
</template>
