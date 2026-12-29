<script setup lang="ts">
import { computed, ref } from 'vue'
import { Building2, CircleAlert, CircleCheck, History, Inbox, RefreshCw, Send, Undo2 } from '@lucide/vue'
import { companyNames, tenant, type Api } from '../api/client'
import { amount, showTime } from '../ui'
import Sheet from './Sheet.vue'

const props = defineProps<{state:Api['SandboxState'];selection:string;scope:string;busy:boolean}>()
const emit = defineEmits<{
  refresh:[]
  dispatch:[path:string,body:Api['SendSandbox']|Api['RecallSandbox']|Api['RetrySandbox'],headers:Record<string,string>]
}>()
const delivery = computed(()=>props.state.delivery)
const preview = computed(()=>props.state.preview)
const pending = computed(()=>delivery.value?.events.find(e=>e.state!=='received'))
const statuses = {sending:'等待财务回执', received:'沙箱已收件', withdrawing:'撤回处理中', withdrawn:'模拟投递已撤回'}
const actions = {submit:'投递',withdraw:'撤回'}
const channels = {finance:'财务沙箱',inbox:'站内通知'}
const states = {queued:'待处理', received:'已收件', retry:'待重试'}
const intent = ref<'submit'|'withdraw'>()

function headers(ref:string) {
  const name = ['sandbox',props.scope,intent.value,ref].join('-')
  const key = sessionStorage.getItem(name) ?? crypto.randomUUID()
  sessionStorage.setItem(name,key)
  return {'Idempotency-Key':key}
}
function confirm() {
  if (props.busy) return
  const p = preview.value
  const d = delivery.value
  if (intent.value==='submit' && p && p.review_id===props.selection) {
    emit('dispatch','',{confirmed:true,review_id:p.review_id,preview_ref:p.preview_ref},headers(p.preview_ref))
  } else if (intent.value==='withdraw' && d?.status==='received') {
    emit('dispatch','/withdraw',{confirmed:true, delivery_id:d.delivery_id},headers(d.delivery_id))
  }
  intent.value=undefined
}
</script>

<template>
  <section class="review-box delivery-panel" aria-label="本机财务沙箱">
    <div class="report-toolbar">
      <h2>财务沙箱</h2><span class="tag neutral">仅本机</span>
      <div class="spacer"></div>
      <button class="icon" aria-label="刷新投递状态" title="刷新投递状态" :disabled="busy" @click="emit('refresh')"><RefreshCw :size="16" :class="{spin:busy}"/></button>
    </div>
    <p v-if="state.reason" class="muted">{{state.reason}}</p>
    <template v-else-if="preview">
      <p v-if="selection!==preview.review_id" class="muted">正在查看历史复核。请切回最新结果后预览模拟投递。</p>
      <div v-else class="sandbox-ready">
        <div><b>{{amount(preview.amount_cny)}}</b><p class="muted">需本人再次确认。仅模拟收件与通知，不会审批或付款。</p></div>
        <button class="primary" :disabled="busy" @click="intent='submit'"><Send :size="16"/>预览模拟投递</button>
      </div>
    </template>
    <template v-if="delivery">
      <div class="sandbox-ready">
        <div><b role="status">{{statuses[delivery.status]}}</b> · {{amount(delivery.amount_cny)}}
          <p class="muted">对应复核 {{delivery.review_id.slice(-8)}} · 原工单保持不变</p></div>
        <button v-if="delivery.status==='received'" class="secondary" :disabled="busy" @click="intent='withdraw'"><Undo2 :size="16"/>撤回模拟投递</button>
      </div>
      <div v-if="pending" class="notice warning">
        {{channels[pending.channel]}}{{pending.state==='retry'?'未返回有效回执':'仍有未处理的事件'}}。可按原事件编号重试，不会重复收件。
        <button class="plain" :disabled="busy" @click="emit('dispatch','/retry',{delivery_id:delivery.delivery_id},{})"><RefreshCw :size="14"/>重试待处理事件</button>
      </div>
      <ol class="receipt-list">
        <li v-for="e in delivery.events" :key="e.event_id">
          <Building2 v-if="e.channel==='finance'" :size="17"/><Inbox v-else :size="17"/>
          <div><b>{{channels[e.channel]}} · {{actions[e.action]}}</b>
            <small>{{showTime(e.updated_at)}} · 尝试 {{e.attempts}} 次</small>
          </div>
          <span :class="e.state==='received'?'green':'warning'">
            <CircleCheck v-if="e.state==='received'" :size="15"/><CircleAlert v-else :size="15"/> {{states[e.state]}}
          </span>
        </li>
      </ol>
      <details class="delivery-log">
        <summary><History :size="16"/> 查看回执与审计记录</summary>
        <p>投递编号 {{delivery.delivery_id}}</p><p>复核编号 {{delivery.review_id}}</p>
        <div v-for="e in delivery.events" :key="e.event_id" class="receipt-code">
          <b>{{channels[e.channel]}} · {{actions[e.action]}}</b>
          <p>事件 {{e.event_id}}</p><p>回执 {{e.receipt_id || '尚未返回'}}</p>
        </div>
        <p v-for="e in delivery.audit" :key="e.sequence" class="log-entry">
          {{e.sequence}} · {{showTime(e.created_at)}} · {{actions[e.action]}} · {{channels[e.channel]}} · {{states[e.state]}}
        </p>
      </details>
    </template>
    <Teleport to="body">
      <Sheet v-if="intent" :title="intent==='submit'?'模拟投递预览':'撤回模拟投递'" :busy="busy" @close="intent=undefined">
        <span class="tag neutral">{{companyNames[tenant]}} · 本地沙箱</span>
        <h2>{{intent==='submit'?'请核对本次投递':'确认撤回本次投递'}} · {{amount(preview?.amount_cny ?? delivery?.amount_cny)}}</h2>
        <dl class="facts">
          <dt>原工单</dt><dd>{{preview?.ticket_id ?? delivery?.ticket_id}}</dd>
          <dt>复核编号</dt><dd>{{preview?.review_id ?? delivery?.review_id}}</dd>
          <template v-if="preview"><dt>版本</dt><dd>草稿 v{{preview.draft_version}} · 流程 v{{preview.workflow_version}}</dd></template>
          <template v-if="delivery"><dt>投递编号</dt><dd>{{delivery.delivery_id}}</dd></template>
        </dl>
        <h3>收件范围</h3>
        <p>财务沙箱只接收事件编号、投递编号、动作{{intent==='submit'?'及金额':''}}。站内通知只接收编号和动作，仅本人可见。</p>
        <p v-if="intent==='withdraw'" class="notice warning">撤回后保留审计记录，该工单无法再次投递。原工单不会取消。</p>
        <p v-else class="notice">仅模拟收件，原工单保持待审核。不会发出外部消息、审批或付款。</p>
        <div class="panel-actions">
          <button class="secondary" :disabled="busy" @click="intent=undefined">取消</button>
          <button class="primary" :class="{danger:intent==='withdraw'}" :disabled="busy" @click="confirm">{{intent==='submit'?'确认模拟投递':'确认撤回'}}</button>
        </div>
      </Sheet>
    </Teleport>
  </section>
</template>
