<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { Bell, CheckCheck, ChevronRight, Inbox, Undo2 } from '@lucide/vue'
import { describe, get, post, watchInbox, type Api } from '../api/client'
import { showTime } from '../ui'
import Sheet from './Sheet.vue'

defineProps<{disabled: boolean}>()
const emit = defineEmits<{open:[ticket:string]}>()
const open = ref(false)
const busy = ref(false)
const error = ref('')
const inbox = ref<Api['Inbox']>()
const live = ref<'off'|'connecting'|'ready'|'retry'>('off')
const labels = {off:'仅手动刷新',connecting:'正在连接…',ready:'实时提醒已开启',retry:'连接中断，正在重连…'}
let stream:AbortController | undefined
let timer = 0
let generation = 0

function stop() {
  stream?.abort()
  window.clearTimeout(timer)
  stream = undefined
  live.value = 'off'
}
function start() {
  stop()
  const controller = stream = new AbortController()
  live.value = 'connecting'
  let last = ''
  async function subscribe() {
    let delay = 100
    try {
      await watchInbox(controller.signal, revision=>{
        if (controller.signal.aborted) return
        live.value = 'ready'
        if (last!==revision) {
          // 只有列表也读到后才消费这个标识。丢包时下一次握手仍会补读，绝不重发写操作。
          void refresh().then(loaded=>{
            if (controller.signal.aborted) return
            if (loaded) last = revision
            else if (loaded === false) live.value = 'retry'
          })
        }
      })
    } catch {
      if (controller.signal.aborted) return
      delay = 2500
      last = ''
      live.value = 'retry'
    }
    if (!controller.signal.aborted) timer = window.setTimeout(subscribe,delay)
  }
  void subscribe()
}
onBeforeUnmount(stop)
async function refresh(cursor?: string | null) {
  const current = ++generation
  busy.value = true
  error.value = ''
  try {
    const path = '/inbox?limit=20' + (cursor ? '&cursor=' + encodeURIComponent(cursor) : '')
    const next = await get<Api['Inbox']>(path)
    if (current !== generation) return
    if (cursor && inbox.value) next.items.unshift(...inbox.value.items)
    inbox.value = next
    return true
  } catch (err) {
    if (current !== generation) return
    error.value = describe(err)
    return false
  } finally {
    if (current === generation) busy.value = false
  }
}
async function mark(item: Api['Notification']) {
  if (busy.value || item.read_at) return
  busy.value = true
  error.value = ''
  try {
    const saved = await post<Api['Notification']>('/inbox/' + item.notification_id + '/read')
    if (inbox.value?.items.includes(item)) {
      item.read_at = saved.read_at
      inbox.value.unread = Math.max(0, inbox.value.unread - 1)
    }
  } catch (err) { error.value = describe(err) }
  finally { busy.value = false }
}
onMounted(() => refresh())
defineExpose({refresh})
</script>

<template>
  <button class="icon mail-bell" :disabled="disabled" aria-label="站内通知" :title="'站内通知 · ' + (inbox?.unread ?? 0) + ' 条未读'"
    @click="open=true;refresh()">
    <Bell :size="19"/><i v-if="live==='ready'" aria-hidden="true"></i><span v-if="inbox?.unread">{{inbox.unread > 99 ? '99+' : inbox.unread}}</span>
  </button>
  <Teleport to="body">
    <Sheet v-if="open" title="站内通知" @close="open=false">
      <div class="between"><span class="muted">仅本机可见 · {{inbox?.unread ?? 0}} 条未读</span>
        <button class="plain accent" :disabled="busy" @click="refresh()">刷新通知</button>
      </div>
      <div class="mail-live">
        <small role="status">{{labels[live]}}<br/>只在当前页面生效</small>
        <button class="plain accent" :aria-pressed="live!=='off'" @click="live==='off' ? start() : stop()">{{live==='off'?'开启实时提醒':'关闭实时提醒'}}</button>
      </div>
      <p v-if="error" class="error-text" role="alert">{{error}}</p>
      <div v-else-if="!busy && !inbox?.items.length" class="empty">
        <Inbox :size="38" :stroke-width="1.5"/><h3>暂无站内通知</h3><p>模拟投递或撤回后，可在这里查看回执。</p>
      </div>
      <article v-for="item in inbox?.items" :key="item.notification_id" class="mail-item">
        <span class="list-icon"><CheckCheck v-if="item.action==='submit'" :size="20"/><Undo2 v-else :size="19"/></span>
        <div>
          <div class="between"><h3>{{item.action==='submit'?'财务沙箱已收件':'模拟投递已撤回'}}</h3><small>{{showTime(item.created_at)}}</small></div>
          <p class="muted">{{item.ticket_id}}</p>
          <div class="between"><small v-if="item.read_at">已读</small>
            <button v-else class="plain" :disabled="busy" @click="mark(item)">标为已读</button>
            <button class="plain accent" @click="open=false;emit('open',item.ticket_id)">查看投递记录 <ChevronRight :size="14"/></button>
          </div>
        </div>
      </article>
      <button v-if="inbox?.next_cursor" class="plain more" :disabled="busy" @click="refresh(inbox.next_cursor)">查看更早通知</button>
      <p v-if="busy" role="status" class="muted">更新中…</p>
    </Sheet>
  </Teleport>
</template>
