<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { ArrowUpRight, Building2, ChartNoAxesColumn, ClipboardList, LoaderCircle, Play, RefreshCw } from '@lucide/vue'
import { companyNames, describe, get, post, tenant, type Api } from '../api/client'
import { amount, label } from '../ui'
import type { Report } from '../review'
import FlowEditor from './FlowEditor.vue'
import ReviewResults from './ReviewResults.vue'
import SandboxPanel from './SandboxPanel.vue'

const props = defineProps<{tickets:Api['Ticket'][];scope:string}>()
const ticketId = defineModel<string>('ticketId',{required:true})
const emit = defineEmits<{ticket:[id:string];sample:[text:string];inbox:[];toast:[text:string]}>()
const example = '2026 年 12 月 20 日去深圳做项目验收，当天入住，22 日退房返回，住 2 晚每晚 480 元，去回当天坐高铁二等座，往返共 860 元，只报这两项，普通票据齐了。'
const cacheNames = {disabled:'缓存关闭',ready:'Redis 可用',unavailable:'Redis 不可用，直读数据库'}
const ticket = computed(()=>props.tickets.find(t=>t.ticket_id===ticketId.value) ?? props.tickets[0])
const flow = ref<Api['FlowHistory']>()
const reports = ref<Report[]>([])
const selected = ref('')
const sandbox = ref<Api['SandboxState']>()
const action = ref<'load'|'save'|'single'|'team'|'dispatch'>()
const busy = computed(() => !!action.value)
const locked = ref(false)
const error = ref('')
const current = computed(() => flow.value?.versions[0])
const team = computed(() => reports.value.find(r=>r.strategy==='team' && r.workflow_version===current.value?.version))
const base = computed(() => '/tickets/' + ticket.value?.ticket_id)
const cost = (t:Api['Ticket']) => amount(t.snapshot.summary?.known_cny ?? t.snapshot.fields.budget?.max_cny)
const root = ref<HTMLElement>()
let sequence = 0
let locate = false
async function reveal(target:string) {
  await nextTick()
  root.value?.querySelector(target)?.scrollIntoView({block:'nearest'})
}
function locateDelivery() {
  locate = true
  if (!busy.value) void reload()
}
defineExpose({locateDelivery,locked})

// 每次切单都废弃前一次读取。修改后的状态仅通过 GET 恢复，断线也不重送写请求。
async function reload(reset = false, warning = '') {
  const k = ++sequence
  if (reset) {
    reports.value = []
    selected.value = ''
    sandbox.value = undefined
    locked.value = false
    flow.value = undefined
  }
  if (!busy.value) action.value = 'load'
  error.value = warning
  try {
    const [data, history, state] = await Promise.all([
      get<Api['FlowHistory']>('/review/workflow'),
      ticket.value ? get<Api['ReviewList']>(base.value + '/reviews') : undefined,
      ticket.value ? get<Api['SandboxState']>(base.value + '/sandbox') : undefined,
    ])
    if (sequence !== k) return
    if (data.tenant !== tenant) throw new Error('企业信息与当前登录不一致，请重新登录。')
    flow.value = data
    reports.value = history?.items ?? []
    selected.value = reports.value[0]?.review_id ?? ''
    sandbox.value = state
  } catch (err) {
    if (sequence === k) {
      sandbox.value = undefined
      error.value = (warning ? warning+' ' : '') + describe(err) + ' 请刷新核对最新状态。'
    }
  } finally {
    if (sequence === k) {
      const kind = action.value
      action.value = undefined
      if (error.value) void reveal('.error-text')
      else if (locate || kind==='dispatch') void reveal('.delivery-panel')
      else if (kind==='team' || kind==='single') void reveal('.review-outcome')
      locate = false
    }
  }
}
async function change(kind:'save'|'single'|'team'|'dispatch', work:()=>Promise<unknown>) {
  if (busy.value) return
  const k = sequence
  action.value = kind
  error.value = ''
  let warning = ''
  try {
    await work()
    if (sequence === k && kind === 'save') emit('toast','已保存新版本，请用新流程重新复核')
  } catch (err) {
    warning = describe(err) + ' 已请求核对最新状态，请检查记录后再操作。'
  } finally {
    if (kind === 'dispatch') emit('inbox')
    if (k === sequence) await reload(false,warning)
  }
}
function run(strategy:'single'|'team') {
  if (!ticket.value || !current.value || locked.value) return
  const body: Api['RunReview'] = {strategy, workflow_version:current.value.version}
  void change(strategy, () => post<Report>(base.value + '/reviews',body))
}
function save(body:Api['SaveFlow']) {
  void change('save', () => post<Api['Revision']>('/review/workflow',body))
}
function dispatch(path:string,body:Api['SendSandbox']|Api['RecallSandbox']|Api['RetrySandbox'],headers:Record<string,string>) {
  void change('dispatch', () => post<Api['Delivery']>(base.value + '/sandbox' + path,body,'POST',headers))
}
watch(() => ticket.value?.ticket_id, id => {
  if (id) ticketId.value=id
  void reload(true)
},{immediate:true})
onBeforeUnmount(() => { sequence++ })
</script>

<template>
  <div ref="root" class="page-content review-page">
    <div class="page-title between">
      <div>
        <h1>协作复核</h1>
        <p><Building2 :size="15"/> {{companyNames[tenant]}}<template v-if="flow"> · {{flow.database==='sqlite'?'SQLite':'PostgreSQL'}} · {{cacheNames[flow.cache]}}</template></p>
      </div>
      <button class="icon" title="刷新复核记录" aria-label="刷新复核记录" :disabled="busy || locked" @click="reload()"><RefreshCw :size="17" :class="{spin:action==='load'}"/></button>
    </div>
    <div class="review-subject" v-if="ticket">
      <span class="list-icon"><ClipboardList :size="22"/></span>
      <div class="subject-info">
        <select v-model="ticketId" aria-label="选择复核工单" :disabled="busy || locked">
          <option v-for="item in tickets" :key="item.ticket_id" :value="item.ticket_id">{{item.snapshot.fields.city}} · {{item.snapshot.fields.purpose}} · {{label(item.snapshot.kind)}} · {{item.ticket_id.slice(-8)}}</option>
        </select>
        <small>草稿 v{{ticket.draft_version}} · {{label(ticket.status)}} · 仅复核已确认的快照</small>
      </div>
      <strong>{{cost(ticket)}}</strong>
      <button class="plain accent" :disabled="busy" @click="emit('ticket',ticket.ticket_id)">查看原单<ArrowUpRight :size="15"/></button>
    </div>
    <div v-else class="review-subject">
      <span class="list-icon"><ClipboardList :size="22"/></span>
      <div class="subject-info"><b>还没有可复核的工单</b><p class="muted">先在对话中预审报销，再由你确认建单。也可以先编辑下方的流程。</p></div>
      <button class="secondary" :disabled="locked || busy" @click="emit('sample',example)">填入深圳示例<ArrowUpRight :size="15"/></button>
    </div>
    <div v-if="!flow && busy" class="loading"><LoaderCircle class="spin" :size="20"/>正在读取流程…</div>
    <div v-if="flow" class="review-box flow-box">
      <FlowEditor v-model:locked="locked" :versions="flow.versions" :busy="busy" :team="team" @save="save"/>
      <div v-if="!locked" class="flow-bottom">
        <div class="review-hint">
          <p>{{team?'图中耗时来自本版最近一次协作。':'各角色仅能调用自己的只读工具。'}}</p>
          <small>单流程直接调用同组检查，两种方式都不会投递。</small>
        </div>
        <div class="review-actions">
          <button class="secondary" :disabled="!ticket || busy" @click="run('single')">
            <LoaderCircle v-if="action==='single'" class="spin" :size="16"/><ChartNoAxesColumn v-else :size="16"/>单流程对照
          </button>
          <button class="primary" :disabled="!ticket || busy" @click="run('team')">
            <LoaderCircle v-if="action==='team'" class="spin" :size="16"/><Play v-else :size="15"/>运行协作复核
          </button>
        </div>
      </div>
    </div>
    <div v-if="error" class="error-text" role="alert">{{error}} <button class="plain" :disabled="busy || locked" @click="reload()">刷新记录</button></div>
    <template v-if="!locked">
      <ReviewResults v-if="reports.length" v-model:selection="selected" :busy="busy" :items="reports"/>
      <SandboxPanel v-if="sandbox && ticket" :key="ticket.ticket_id" :state="sandbox" :selection="selected" :scope="scope"
        :busy="busy" @dispatch="dispatch" @refresh="reload()"/>
    </template>
  </div>
</template>
