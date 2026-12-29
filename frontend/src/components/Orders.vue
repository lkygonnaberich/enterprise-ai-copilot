<script setup lang="ts">
import {computed, ref, watch} from 'vue'
import { ChevronRight, ClipboardList, FilePenLine } from '@lucide/vue'
import type { Api } from '../api/client'
import { amount, label, showTime } from '../ui'

const props = defineProps<{ tickets:Api['Ticket'][];drafts:Api['Draft'][] }>()
const emit = defineEmits<{draft:[id:string]; ticket:[id:string];fresh:[]}>()
const active = computed(() => props.drafts.filter(d => d.status==='active'))
const tab = ref<'tickets'|'drafts'>(!props.tickets.length && active.value.length ? 'drafts':'tickets')
watch(() => props.tickets.length, (count, before) => {
  if (count > before) tab.value = 'tickets'
})
</script>

<template>
  <div class="page-content">
    <div class="page-title"><h1>业务工单</h1><p>查看个人草稿与已确认申请。所有工单仅保存在本机。</p></div>
    <div class="tabs">
      <button :aria-pressed="tab==='tickets'" @click="tab='tickets'">已提交 {{ tickets.length }}</button>
      <button :aria-pressed="tab==='drafts'" @click="tab='drafts'">草稿 {{ active.length }}</button>
    </div>
    <div v-if="tab==='tickets' && tickets.length" class="listing">
      <button v-for="t in tickets" :key="t.ticket_id" class="row-link" @click="emit('ticket',t.ticket_id)">
        <span class="list-icon"><ClipboardList :size="21"/></span>
        <span class="row-body"><b>{{ t.snapshot.fields.city }} · {{ t.snapshot.fields.purpose }} · {{ label(t.snapshot.kind) }}</b>
          <small>{{ t.ticket_id }} · {{ showTime(t.created_at) }}</small></span>
        <strong>{{ amount(t.snapshot.summary?.known_cny ?? t.snapshot.fields.budget?.max_cny) }}</strong>
        <span class="tag" :class="{warning:t.status==='pending_manual_review'}">{{ label(t.status) }}</span>
        <ChevronRight :size="17"/>
      </button>
    </div>
    <div v-else-if="tab==='drafts' && active.length" class="listing">
      <button v-for="d in active" :key="d.draft_id" class="row-link" @click="emit('draft',d.draft_id)">
        <span class="list-icon"><FilePenLine :size="21"/></span>
        <span class="row-body"><b>{{ d.fields.city || '目的地待补' }} · {{ label(d.kind) }}</b><small>版本 {{ d.version }} · {{ showTime(d.updated_at) }}</small></span>
        <span class="tag" :class="{warning:d.needs_recheck}">{{ d.needs_recheck ? '待重算' : d.can_confirm ? '待确认' : '待补充' }}</span>
        <ChevronRight :size="17"/>
      </button>
    </div>
    <div v-else class="empty">
      <ClipboardList :size="44" :stroke-width="1.5"/>
      <h3>暂无{{ tab==='tickets' ? '已提交工单' : '待处理草稿' }}</h3>
      <p>在智能对话中描述行程和费用，即可生成申请草稿。</p>
      <button class="secondary" @click="emit('fresh')">开始对话</button>
    </div>
  </div>
</template>
