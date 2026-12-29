<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import { ArrowUp, Square, CornerDownLeft, ShieldCheck, ListRestart } from '@lucide/vue'
import { ElTooltip } from 'element-plus'

const input = defineModel<string>({ required:true })
const props = defineProps<{ busy:boolean; canSend:boolean; active:boolean; stopping:boolean; modelEnabled:boolean }>()
const emit = defineEmits<{send:[newTask:boolean];stop:[]}>()
const editor = ref<HTMLTextAreaElement>()
const separate = ref(false)

function focus() { editor.value?.focus() }
function send() {
  if (props.canSend) {
    emit('send',separate.value)
    separate.value = false
  }
}
function keydown(event: KeyboardEvent) {
  if (event.key==='Enter' && !event.shiftKey && !event.isComposing && event.keyCode!==229) {
    event.preventDefault()
    send()
  }
}
watch(input, async () => {
  await nextTick()
  if (editor.value) {
    editor.value.style.height = 'auto'
    editor.value.style.height = Math.min(152,editor.value.scrollHeight) + 'px'
  }
})
watch(() => props.active, () => { separate.value=false })
defineExpose({focus})
</script>

<template>
  <div class="compose-block">
    <div class="composer">
      <textarea v-model="input" ref="editor" rows="2" maxlength="4000" :disabled="busy"
        aria-label="输入差旅问题" :placeholder="active && !separate ? '继续补充费用、修改条件或查询制度…' : '输入差旅问题，或描述你的行程和费用…'"
        @keydown="keydown"></textarea>
      <div class="composer-bar">
        <ElTooltip v-if="active" placement="top" content="开启后发送消息将结束上一份活动草稿，不会创建工单">
          <button class="plain separate" :aria-pressed="separate" :disabled="busy" @click="separate=!separate"><ListRestart :size="16"/> {{separate ? '下条消息新建任务' : '新建任务'}}</button>
        </ElTooltip>
        <span class="key-hint"><CornerDownLeft :size="13"/> 发送<span>Shift + Enter 换行</span></span>
        <small v-if="input.length>3600">{{input.length}} / 4000</small>
        <button v-if="busy" type="button" class="send" aria-label="停止生成" :disabled="stopping" @click="emit('stop')"><Square :size="15" fill="currentColor"/></button>
        <button v-else class="send" type="button" :disabled="!canSend" aria-label="发送消息" @click="send"><ArrowUp :size="22" :stroke-width="2.4"/></button>
      </div>
    </div>
    <div class="disclaimer">
      <ShieldCheck :size="14"/>
      <span v-if="modelEnabled">问题会发往模型服务，可能计费。仅用虚构数据。</span>
      <span v-else>模拟企业制度，仅供预审参考，不产生真实审批或付款</span>
    </div>
  </div>
</template>
