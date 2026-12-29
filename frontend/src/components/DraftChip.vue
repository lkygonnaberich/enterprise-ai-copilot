<script setup lang="ts">
import { ArrowRight, FilePenLine } from '@lucide/vue'
import type { Api } from '../api/client'
import { amount, label, recheckMessage } from '../ui'

defineProps<{ draft: Api['Draft']; revised?: boolean }>()
defineEmits<{ preview: [id: string] }>()
</script>

<template>
  <div class="draft-chip">
    <FilePenLine :size="21"/>
    <div>
      <b>{{ label(draft.kind) }}草稿 · v{{ draft.version }}</b>
      <template v-if="revised && !draft.needs_recheck">
        <span v-if="draft.summary" class="draft-amounts">
          <span>当前已知支出 {{ amount(draft.summary.known_cny) }}</span>
          <span>预计标准内 {{ amount(draft.summary.within_cny) }}</span>
        </span>
        <span v-else-if="draft.fields.budget">当前预算 {{ amount(draft.fields.budget.min_cny) }} 至 {{ amount(draft.fields.budget.max_cny) }}</span>
      </template>
      <small v-if="draft.needs_recheck" class="amber">{{ recheckMessage(draft.recheck_reason) }}</small>
      <small v-else-if="draft.missing.length">待补 {{ draft.missing.slice(0,3).map(label).join('、') }}{{ draft.missing.length > 3 ? ' 等' : '' }}</small>
      <small v-else>{{ draft.route === 'exception' ? '超标例外，待人工复核' : '请核对当前版本' }}</small>
    </div>
    <button class="plain accent" @click="$emit('preview', draft.draft_id)">预览草稿 <ArrowRight :size="15"/></button>
  </div>
</template>
