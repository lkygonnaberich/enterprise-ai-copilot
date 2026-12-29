<script setup lang="ts">
import {computed, nextTick, onMounted, reactive, ref, watch} from 'vue'
import { Activity, Boxes, ChartNoAxesColumn, ArrowUpRight, BookOpen, ChevronDown, CircleHelp, ClipboardList, History, LoaderCircle,
         Menu, MessageCircle, MessageSquareText, PanelLeft, Plus, Search, X, RotateCcw, UserRound, Check, Workflow } from '@lucide/vue'
import { ElPopover } from 'element-plus'
import { useWorkspace, type View } from './stores/workspace'
import { companyNames } from './api/client'
import { amount, examples, label } from './ui'
import FlightArt from './components/FlightArt.vue'
import ExampleIcon from './components/ExampleIcon.vue'
import Composer from './components/Composer.vue'
import AssistantMessage from './components/AssistantMessage.vue'
import Knowledge from './components/Knowledge.vue'
import Orders from './components/Orders.vue'
import Diagnostics from './components/Diagnostics.vue'
import Evaluations from './components/Evaluations.vue'
import DetailsPanel from './components/DetailsPanel.vue'
import Notifications from './components/Notifications.vue'
import ReviewWorkspace from './components/ReviewWorkspace.vue'

const s = reactive(useWorkspace())
const nav = [
  { id:'chat', name:'智能对话', icon: MessageSquareText },
  { id:'knowledge', name:'制度知识库', icon:BookOpen },
  { id:'tickets', name:'业务工单', icon:ClipboardList },
  { id:'review', name:'协作复核', icon:Workflow },
  { id:'runs', name:'运行记录', icon:Activity },
  { id:'skills', name:'技能目录', icon:Boxes },
  { id:'evaluation', name:'评测中心', icon:ChartNoAxesColumn },
] as const
const composer = ref<InstanceType<typeof Composer>>()
const review = ref<InstanceType<typeof ReviewWorkspace>>()
const notifications = ref<InstanceType<typeof Notifications>>()
const scroller = ref<HTMLElement>()
const collapsed = ref(false)
const mobile = ref(false)
const filter = ref('')
const search = ref(false)
const historyInput = ref<HTMLInputElement>()
const current = computed(() => nav.find(n=>n.id === s.view)?.name)
const empty = computed(() => !s.chat?.messages.length && !s.busy)
const history = computed(() => s.sessions.filter(item=>item.title.includes(filter.value)))
const active = computed(() => s.chat?.state.draft_id===s.draft?.draft.draft_id ? s.draft?.draft : undefined)
const confirmed = computed(() => s.tickets.find(t=>s.drafts.some(d=>d.session_id===s.chat?.session.session_id && d.draft_id===t.draft_id)))
const lastAnswer = computed(() => s.chat?.messages.filter(m=>m.role==='assistant').at(-1)?.message_id)

async function openNotification(id:string) {
  if(review.value?.locked) {
    s.toast('请先保存或取消流程编辑，或返回当前版本')
    return
  }
  await s.openReview(id)
  await nextTick()
  review.value?.locateDelivery()
}
function toggleSearch() {
  search.value=!search.value
  filter.value=''
  if (search.value) void nextTick(()=>historyInput.value?.focus())
}
function fresh() {
  mobile.value=false
  s.fresh()
  void nextTick(()=>composer.value?.focus())
}
async function go(view:View) {
  if (s.busy) return
  mobile.value=false
  s.clear()
  s.view=view
  if(view==='tickets' || view==='review') await s.reloadLists().catch(s.fail)
  if(view==='chat' && s.chat) await s.openSession(s.chat.session.session_id)
  if(view==='chat') await bottom()
  else if(scroller.value) scroller.value.scrollTop=0
}
function fill(text:string) {
  s.input=text
  void nextTick(()=>composer.value?.focus())
}
function feedback(id:string,positive:boolean) {
  if(positive) return s.vote(id,true)
  s.feedbackRun=id
  s.panel='feedback'
}
async function bottom() {
  await nextTick()
  const area = scroller.value
  if (!area || s.view !== 'chat') return
  const latest = area.querySelector('article.assistant:last-child')
  // 长回答从结论开始读，避免窄屏刚收到回复就直接显示材料或操作按钮。
  if (latest && latest.clientHeight + 24 > area.clientHeight) {
    area.scrollTop += latest.getBoundingClientRect().top - area.getBoundingClientRect().top - 12
  } else area.scrollTop = area.scrollHeight
}
watch([()=>s.chat?.session.revision,()=>s.chat?.session.session_id,()=>s.busy,()=>s.delta,()=>s.loading],bottom)
watch([()=>s.view,()=>s.reviewTicketId],()=>{
  if(s.view==='review' && scroller.value) scroller.value.scrollTop=0
})
onMounted(s.boot)
</script>

<template>
  <div class="app-layout" :class="{collapsed, mobile}" @keydown.esc="mobile=false">
    <button v-if="mobile" class="scrim" aria-label="关闭导航" @click="mobile=false"></button>
    <aside class="sidebar">
      <div class="brand"><img src="/mark.svg" alt=""/>Enterprise Copilot<button class="icon mobile-only" aria-label="收起导航" @click="mobile=false"><X :size="20"/></button></div>
      <button class="new-chat primary" :disabled="s.loading || s.busy" @click="fresh"><Plus :size="19"/>新对话</button>
      <nav aria-label="主要功能">
        <button v-for="item in nav" :key="item.id" :aria-current="s.view===item.id?'page':undefined" :disabled="s.busy" @click="go(item.id)">
          <component :is="item.icon" :size="18"/>{{item.name}}
          <span v-if="item.id==='tickets' && s.tickets.length" class="count">{{s.tickets.length}}</span>
        </button>
      </nav>
      <div class="history-heading">近期会话<button class="icon" title="搜索会话" aria-label="搜索会话" @click="toggleSearch"><X v-if="search" :size="15"/><Search v-else :size="15"/></button></div>
      <input v-if="search" ref="historyInput" v-model="filter" class="history-input" placeholder="输入会话标题" aria-label="会话标题"/>
      <div class="history">
        <button v-for="h in history" :key="h.session_id" :title="h.title" :class="{selected:s.view==='chat' && h.session_id===s.chat?.session.session_id}"
          :disabled="s.busy" @click="s.openSession(h.session_id);mobile=false"><MessageCircle :size="15"/><span>{{h.title}}</span></button>
        <div v-if="!history.length && !s.loading" class="no-history"><History :size="16"/>{{ filter ? '未找到相关会话' : '暂无历史会话' }}</div>
      </div>
      <ElPopover placement="top-start" trigger="click" :width="212" :show-arrow="false" popper-class="switcher">
        <template #reference>
          <button class="user" :disabled="s.busy || s.saving" aria-label="切换演示身份"><span class="user-avatar"><UserRound :size="18"/></span>
            <span><b>{{s.profile==='employee'?'演示员工':'知识管理员'}}</b><small>{{companyNames[s.tenant]}} · 本地演示</small></span><ChevronDown :size="16"/>
          </button>
        </template>
        <div class="profile-menu"><small>选择本地演示身份</small>
          <button @click="s.switchProfile('employee')">演示员工 <Check v-if="s.profile==='employee'" :size="15"/></button>
          <button @click="s.switchProfile('knowledge_admin')">知识管理员 <Check v-if="s.profile==='knowledge_admin'" :size="15"/></button>
          <small>选择模拟企业</small>
          <button v-for="(name,key) in companyNames" :key="key" @click="s.switchTenant(key)">{{name}} <Check v-if="s.tenant===key" :size="15"/></button>
        </div>
      </ElPopover>
    </aside>

    <main>
      <header class="topbar">
        <button class="icon desktop-only" aria-label="切换侧栏" @click="collapsed=!collapsed"><PanelLeft :size="19"/></button>
        <button class="icon mobile-only" aria-label="展开导航" @click="mobile=true"><Menu :size="21"/></button>
        <b>{{current}}</b>
        <div class="spacer"></div>
        <span class="mode" :class="{degraded:s.health?.service!=='ok'}" :title="s.health?.degraded_reason"><i></i>
          {{ !s.health ? '正在连接' : s.health.service==='unavailable' ? '服务暂不可用' : s.health.actual_mode==='llm' ? '模型模式' : '本地演示' }}<span v-if="s.health?.service!=='unavailable' && s.health"> · {{s.tenant==='branch' ? companyNames[s.tenant] + ' · ' : ''}}{{s.health.actual_mode==='llm' ? s.health.model : s.health.retrieval==='bm25' ? '规则与关键词检索' : label(s.health.retrieval)}}</span>
        </span>
        <Notifications v-if="s.signedIn" ref="notifications" :disabled="s.loading || s.busy || s.saving" @open="openNotification"/>
        <button class="icon" title="使用指南" aria-label="使用指南" @click="s.panel='help'"><CircleHelp :size="19"/></button>
      </header>
      <div v-if="s.health?.degraded_reason" class="status-bar">{{s.health.degraded_reason}}</div>
      <div v-if="s.failure && !s.panel" class="error-bar" role="alert">
        {{s.failure}}<button class="plain" @click="s.retry ? s.send(s.retry) : s.boot()"><RotateCcw :size="14"/>重试</button>
        <button class="icon" @click="s.failure=''" aria-label="关闭提示"><X :size="16"/></button>
      </div>
      <div class="scroll-area" ref="scroller" :class="{start:s.view==='chat' && empty}">
        <div v-if="s.loading" class="loading"><LoaderCircle class="spin" :size="20"/>正在读取本地数据…</div>
        <template v-else-if="s.view==='chat'">
          <div v-if="empty" class="welcome">
            <FlightArt/>
            <h1>你好，我是<span>差旅助手</span></h1>
            <p>查制度、核费用、准备出差申请，从这里开始。</p>
            <div class="examples">
              <button class="example" v-for="item in examples" :key="item.name" @click="fill(item.text)">
                <ExampleIcon :name="item.name"/><ArrowUpRight class="open-arrow" :size="17"/>
                <b>{{item.title}}</b><span>{{item.text}}</span>
              </button>
            </div>
          </div>
          <div v-else class="thread">
            <button class="plain more" v-if="s.chat?.next_cursor" @click="s.more">查看更早消息</button>
            <template v-for="m in s.chat?.messages" :key="m.message_id">
              <div v-if="m.role==='user'" class="user-bubble">{{m.body}}</div>
              <AssistantMessage v-else :message="m" :draft="m.message_id===lastAnswer && !s.busy ? active : undefined"
                :submitted="m.message_id===lastAnswer && !active ? confirmed : undefined"
                :vote="s.votes[m.run_id] ?? m.feedback_helpful" @source="s.showSource" @trace="s.showRun" @feedback="feedback" @preview="s.showDraft"/>
            </template>
            <button v-if="confirmed && !active && !s.busy" class="ticket-link" @click="s.showTicket(confirmed.ticket_id)">
              <Check :size="16"/><span>已创建模拟工单 {{confirmed.ticket_id}}<template v-if="confirmed.snapshot.summary"> · {{amount(confirmed.snapshot.summary.known_cny)}}</template></span><ArrowUpRight :size="15"/>
            </button>
            <template v-if="s.busy">
              <div class="user-bubble">{{s.pending}}</div>
              <div class="assistant pending" aria-live="polite"><img src="/mark.svg" class="avatar" alt=""/><LoaderCircle class="spin" :size="16"/>{{s.delta || s.progress}}</div>
            </template>
          </div>
        </template>
        <Knowledge v-else-if="s.view==='knowledge'" :admin="s.profile==='knowledge_admin'" :health="s.health" @source="s.showSource"/>
        <Diagnostics v-else-if="s.view==='runs' || s.view==='skills'" :key="s.view" :view="s.view" :sessions="s.sessions" @trace="s.showRun" @fresh="fresh"/>
        <Evaluations v-else-if="s.view==='evaluation'" :health="s.health"/>
        <ReviewWorkspace ref="review" v-else-if="s.view==='review'" :tickets="s.tickets" :scope="s.scope" v-model:ticket-id="s.reviewTicketId"
          @ticket="s.showTicket" @sample="fresh();fill($event)" @inbox="notifications?.refresh()" @toast="s.toast"/>
        <Orders v-else :tickets="s.tickets" :drafts="s.drafts" @ticket="s.showTicket" @draft="s.showDraft" @fresh="fresh"/>
      </div>
      <div v-if="s.view==='chat' && !s.loading" class="composer-wrap" :class="{home:empty}">
        <div class="prompts" v-if="!empty && !s.busy">
          <button v-if="!active" @click="fill(examples[1].text)">预审报销</button>
          <button v-if="active?.fields.hotel_rate_cny && active.fields.hotel_rate_cny!=='480.00'" @click="fill('酒店改为每晚 480 元。')">修改房价</button>
          <button v-if="active?.missing.includes('train_seat')" @click="fill('高铁是二等座，普通票据齐了。')">补充席别和票据</button>
          <button v-if="active?.can_confirm" @click="s.showDraft(active.draft_id)">预览并确认</button>
          <button v-if="active?.needs_recheck" @click="s.showDraft(active.draft_id)">重新核对草稿</button>
          <button v-else-if="active?.missing.length" @click="s.showDraft(active.draft_id)">完善申请</button>
          <button @click="fill(examples[0].text)">查住宿标准</button>
          <button v-if="!active" @click="fill(examples[2].text)">准备出差申请</button>
        </div>
        <Composer ref="composer" v-model="s.input" :active="!!active" :busy="s.busy" :can-send="s.canSend" :stopping="s.stopRequested"
          :model-enabled="s.health?.actual_mode==='llm'" @send="s.send(undefined,$event)" @stop="s.stop"/>
      </div>
    </main>
    <DetailsPanel :s="s"/>
    <div v-if="s.notice && !s.panel" class="toast" role="status">{{s.notice}}</div>
  </div>
</template>
