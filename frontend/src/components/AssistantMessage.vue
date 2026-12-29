<script setup lang="ts">
import {computed} from 'vue'
import { BookOpen, Activity, ThumbsUp, ThumbsDown } from '@lucide/vue'
import DraftChip from './DraftChip.vue'
import FeeTable from './FeeTable.vue'
import { showTime } from '../ui'
import type { Api } from '../api/client'

const props=defineProps<{ message:Api['Message']; draft?:Api['Draft']; submitted?:Api['Ticket']; vote?:boolean }>()
const revised = computed(() => {
  const origin = props.message.draft_origin
  if (!origin) return false
  if (props.draft?.draft_id === origin.draft_id) return props.draft.version > origin.version
  return props.submitted?.draft_id === origin.draft_id && props.submitted.draft_version > origin.version
})
const prominent = computed(() => revised.value || props.draft?.needs_recheck)
defineEmits<{ source:[citation:Api['Citation']]; trace:[run:string]; feedback:[run:string,positive:boolean];preview:[id:string] }>()
const citations = computed(() => Array.from(new Map(props.message.citations.map(c => [c.clause_id, c])).values())
  .sort((a,b)=>Number(b.document_id==='TRAVEL') - Number(a.document_id==='TRAVEL')))
</script>

<template>
  <article class="assistant">
    <img class="avatar" src="/mark.svg" alt="" />
    <div class="response">
      <div class="author">差旅助手 <time>{{ showTime(message.created_at).slice(-5) }}</time></div>
      <DraftChip v-if="draft?.status==='active' && prominent" :draft="draft" :revised="revised" @preview="$emit('preview', $event)" />
      <div v-if="revised" class="version-note">
        {{ message.summary ? '历史预审' : '历史申请' }} · v{{ message.draft_origin?.version }}
        <span v-if="submitted">已提交 v{{ submitted.draft_version }}</span>
        <span v-else>以下为修改前的回答</span>
      </div>
      <p v-if="message.degraded_reason" class="notice warning">{{message.degraded_reason}}</p>
      <p v-else-if="message.actual_mode==='llm'" class="muted">模型辅助 · 业务规则已核对</p>
      <p class="reply">{{ message.body }}</p>
      <FeeTable v-if="message.summary" :summary="message.summary" :citations="message.citations" @source="$emit('source', $event)" />
      <div v-if="citations.length" class="citations">
        <button v-for="c in citations" :key="c.clause_id" @click="$emit('source',c)">
          <BookOpen :size="14"/>{{ c.source_path.startsWith('uploads/') ? c.title : c.document_id }} {{ c.version }}<template v-if="c.title.includes(' · ')"> · {{ c.title.split(' · ')[1] }}</template>
        </button>
      </div>
      <DraftChip v-if="draft?.status==='active' && !prominent" :draft="draft" @preview="$emit('preview', $event)" />
      <div class="message-actions">
        <button class="plain" @click="$emit('trace',message.run_id)"><Activity :size="15"/>执行记录</button>
        <button class="icon" title="有用" aria-label="有用" :aria-pressed="vote===true" @click="$emit('feedback',message.run_id,true)"><ThumbsUp :size="15"/></button>
        <button class="icon" title="无用" aria-label="无用" :aria-pressed="vote===false" @click="$emit('feedback',message.run_id,false)"><ThumbsDown :size="15"/></button>
      </div>
    </div>
  </article>
</template>
