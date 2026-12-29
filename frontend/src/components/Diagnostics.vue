<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { Activity, ArrowUpRight, BookOpenCheck, ChevronDown, CircleAlert, CircleCheck, FileCheck2, Layers, MessageSquareText, RefreshCw, Search } from '@lucide/vue'
import { describe, get, pages, type Api } from '../api/client'
import { label, showTime } from '../ui'

const props=defineProps<{view:'runs'|'skills';sessions:Api['SessionHeader'][]}>()
defineEmits<{trace:[id:string];fresh:[]}>()
const runs=ref<Api['Run'][]>([])
const skills=ref<Api['Skill'][]>([])
const loading=ref(false)
const failure=ref('')
const query=ref('')
const segment=ref('all')
const expanded=ref('')
const titles=computed(()=>new Map(props.sessions.map(s=>[s.session_id,s.title])))
const hasIssue=(r:Api['Run'])=>!!r.degraded_reason || ['failed','conflict','interrupted','no_evidence','cancelled'].includes(r.status)
const title=(r:Api['Run'])=>titles.value.get(r.session_id) || label(r.intent)
const matched=computed(()=>runs.value.filter(r=>{
  if (segment.value==='feedback' && !r.feedback) return false
  if (segment.value==='issue' && !hasIssue(r)) return false
  if (segment.value==='model' && !r.model_calls?.length) return false
  return [title(r),r.run_id,r.feedback?.input.comment,label(r.intent),label(r.status),r.session_id]
    .some(word=>word?.toLowerCase().includes(query.value.trim().toLowerCase()))
}))
const available=computed(()=>skills.value.filter(s=>
  [s.name,s.description,s.example].some(word=>word.toLowerCase().includes(query.value.trim().toLowerCase()))
  && (segment.value==='all' || s.model_callable===(segment.value==='model'))))
const runTabs=[['all','全部'],['feedback','含反馈'],['issue','异常与降级'],['model','模型调用']] as const
const skillTabs=[['all','全部'],['model','模型可请求'],['internal','仅限流程']] as const
const duration=(r:Api['Run'])=>{
  if (!r.ended_at) return '执行中'
  const ms=Math.max(0,Date.parse(r.ended_at)-Date.parse(r.started_at))
  return ms>=1000 ? (ms/1000).toFixed(1)+' 秒' : ms+' ms'
}
function summary(schema:object) {
  const data=schema as {title?:string; required?:string[];type?:string}
  return [data.title ?? data.type,...(data.required ?? [])].join(' · ')
}
async function reload() {
  loading.value=true
  failure.value=''
  try {
    if (props.view==='runs') runs.value=await pages<Api['Run']>('/runs')
    else skills.value=(await get<Api['SkillList']>('/skills')).items
  } catch(e) { failure.value=describe(e) }
  finally { loading.value=false }
}
onMounted(reload)
</script>

<template>
  <div class="page-content diagnostic">
    <div class="between page-title">
      <div v-if="view==='runs'">
        <h1>运行记录</h1>
        <p>只显示当前身份的对话。打开一轮执行，核对工具、依据与反馈。</p>
      </div>
      <div v-else>
        <h1>技能目录</h1>
        <p>查看后端工具的调用前提、业务参数与返回格式。</p>
      </div>
      <button class="secondary" :disabled="loading" @click="reload"><RefreshCw :size="15" :class="{spin:loading}"/>刷新</button>
    </div>
    <p v-if="failure" class="error-text" role="alert">{{failure}}</p>
    <p v-else-if="loading" class="muted">正在获取记录…</p>
    <template v-else>
      <div class="metrics-strip" v-if="view==='runs'">
        <div><Activity :size="18"/><small>全部执行</small><b>{{runs.length}}</b></div>
        <div><MessageSquareText :size="18"/><small>演示反馈</small><b>{{runs.filter(r=>r.feedback?.source==='demo').length}}</b></div>
        <div><CircleAlert :size="18"/><small>异常与降级</small><b>{{runs.filter(hasIssue).length}}</b></div>
      </div>
      <div v-else class="hint-block"><BookOpenCheck :size="18"/><div><b>{{skills.length}} 项注册技能，{{skills.filter(s=>s.model_callable).length}} 项允许模型请求</b>
        <p>模型只能请求当前流程允许的工具，业务参数由后端核对。建单需要本人确认。</p></div></div>
      <div class="diag-filter">
        <div class="segmented">
          <button v-for="[id,name] in view==='runs'?runTabs:skillTabs" :key="id" :aria-pressed="segment===id" @click="segment=id">{{name}}</button>
        </div>
        <label class="search-box"><Search :size="16"/><input v-model="query" type="search" :aria-label="view==='runs'?'查找记录':'查找技能'" :placeholder="view==='runs'?'会话、运行编号或反馈':'技能名称或用途'"/></label>
      </div>
      <template v-if="view==='runs'">
        <p class="empty" v-if="!runs.length">还没有执行记录。<button class="plain accent" @click="$emit('fresh')">开始对话 <ArrowUpRight :size="14"/></button></p>
        <p class="empty" v-else-if="!matched.length">没有符合条件的记录。<button class="plain accent" @click="segment='all';query=''">重置筛选</button></p>
        <div v-else class="listing">
          <button v-for="r in matched" :key="r.run_id" class="row-link run-row" @click="$emit('trace',r.run_id)">
            <span class="list-icon" :class="{attention:hasIssue(r)}">
              <CircleAlert v-if="hasIssue(r)" :size="19"/><FileCheck2 v-else-if="r.intent==='expense_review'" :size="19"/><Activity v-else :size="19"/>
            </span>
            <span class="row-body"><b>{{title(r)}}</b>
              <small>{{showTime(r.started_at)}} · {{label(r.intent)}} · {{r.actual_mode==='llm'?'模型辅助':'本地规则'}} · {{r.tools.length}} 步 · {{duration(r)}}</small>
              <small v-if="r.feedback" class="feedback-note">{{r.feedback.source==='demo'?'演示反馈':r.feedback.source==='test'?'测试反馈':'用户反馈'}} · {{r.feedback.input.helpful?'有用':'需改进'}} {{r.feedback.input.comment}}</small>
              <small v-if="r.degraded_reason || r.error" class="amber">{{r.degraded_reason || r.error?.message}}</small>
              <small v-else-if="r.missing?.length">待补 {{r.missing.slice(0,3).map(label).join('、')}}</small>
            </span>
            <span class="tag" :class="{warning:hasIssue(r)}">{{label(r.status)}}</span><ArrowUpRight :size="16"/>
          </button>
        </div>
      </template>
      <template v-else>
        <div v-if="!available.length" class="empty">没有匹配的技能。</div>
        <div class="skill-row" v-for="item in available" :key="item.name">
          <button class="row-link" :aria-expanded="expanded===item.name" @click="expanded=expanded===item.name?'':item.name">
            <span class="list-icon"><Layers v-if="item.model_callable" :size="19"/><CircleCheck v-else :size="19"/></span>
            <span class="row-body"><b>{{item.description}}</b><small>{{item.name}}</small></span>
            <span class="tag" :class="{neutral:!item.model_callable}">{{item.model_callable?'模型可请求':'仅限流程'}}</span>
            <ChevronDown :size="17"/>
          </button>
          <div v-if="expanded===item.name" class="skill-spec">
            <dl class="facts"><dt>调用前提</dt><dd>{{item.precondition}}</dd><dt>用例</dt><dd>{{item.example}}</dd>
              <dt>错误与分支</dt><dd>{{item.errors.join(' · ')}}</dd></dl>
            <details v-for="[name,spec] in ([['输入',item.input_schema],['输出',item.output_schema]] as const)" :key="name">
              <summary>{{name}} Schema <small>{{summary(spec)}}</small></summary>
              <pre>{{JSON.stringify(spec,null,2)}}</pre>
            </details>
          </div>
        </div>
      </template>
    </template>
  </div>
</template>
