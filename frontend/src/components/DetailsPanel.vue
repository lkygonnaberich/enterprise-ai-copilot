<script setup lang="ts">
import { ref, watch, computed, type UnwrapNestedRefs } from 'vue'
import { CheckCircle2, ChevronRight, FileCheck2, Pencil, RotateCcw, Trash2 } from '@lucide/vue'
import type { Api } from '../api/client'
import type { Panel, useWorkspace } from '../stores/workspace'
import { label, recheckMessage, showTime } from '../ui'
import ReviewDetails from './ReviewDetails.vue'
import DraftEditor from './DraftEditor.vue'
import Sheet from './Sheet.vue'

const { s } = defineProps<{s:UnwrapNestedRefs<ReturnType<typeof useWorkspace>>}>()
const editing = ref(false)
const askCancel = ref(false)
const previous = ref<Panel>()
const comment = ref('')
const issue = ref<Api['FeedbackInput']['issue_type']>('incorrect')
const titles:Record<Panel,string>={help:'使用指南',source:'制度原文',trace:'执行记录',draft:'草稿预览',ticket:'工单详情',feedback:'反馈问题'}
const draft = computed(()=>s.draft?.draft)
watch([() => s.panel, () => draft.value?.version], () => {
  askCancel.value = false
  editing.value = false
  if (s.panel === 'feedback') {
    comment.value = ''
    issue.value = 'incorrect'
  }
  if (s.panel !== 'source') previous.value = undefined
})
function reference(c:Api['Citation']) {
  previous.value=s.panel
  void s.showSource(c,s.panel==='ticket')
}
function close() {
  if (s.saving) return
  previous.value=undefined
  s.panel=undefined
  s.failure=''
}
</script>

<template>
  <Sheet v-if="s.panel" :key="s.panel" :title="editing ? '修改草稿' : titles[s.panel]" :busy="s.saving" :back="!!previous" @close="close" @previous="s.panel=previous">
    <template v-if="s.panel==='source' && s.source">
      <span class="tag">{{ previous==='ticket' ? '提交时的制度快照' : s.source.source_path.startsWith('uploads/') ? '上传的参考资料' : '模拟制度' }}</span>
      <h2>{{s.source.title}}</h2>
      <dl class="facts"><dt>文件版本</dt><dd>{{s.source.document_id}} {{s.source.version}}</dd>
        <dt>生效区间</dt><dd>{{s.source.effective_from}} 至 {{s.source.effective_to || '长期有效'}}</dd>
        <dt>适用日期</dt><dd>{{s.source.as_of}}</dd></dl>
      <article class="source-text"><small>{{s.source.clause_id}}</small>
        <p v-for="(line,i) in s.original.split('\n')" :key="i"><mark v-if="i===s.original.split('\n').length-1">{{line}}</mark><template v-else>{{line}}</template></p>
      </article>
      <details class="hash"><summary>查看来源与指纹</summary><p>{{s.source.source_path}}</p><p>{{s.source.chunk_id}}</p><p>SHA-256<br>{{s.source.content_hash}}</p></details>
    </template>
    <template v-if="s.panel==='trace' && s.trace">
      <div class="between"><h3>本次执行</h3><span class="tag">{{label(s.trace.status)}}</span></div>
      <small class="run-id">{{s.trace.run_id}}</small>
      <p class="muted">实际模式 · {{s.trace.actual_mode==='llm'?'模型辅助':'本地规则'}}<template v-if="s.trace.retrieval"> · {{label(s.trace.retrieval)}}</template></p>
      <p v-if="s.trace.degraded_reason" class="notice warning">{{s.trace.degraded_reason}}</p>
      <div v-if="s.trace.feedback" class="notice">
        <b>{{s.trace.feedback.source==='demo'?'演示反馈':s.trace.feedback.source==='test'?'测试反馈':'用户反馈'}} · {{s.trace.feedback.input.helpful?'有用':'需改进'}}</b>
        <p v-if="s.trace.feedback.input.issue_type">{{s.trace.feedback.input.issue_type==='other'?'其他':label(s.trace.feedback.input.issue_type)}}</p>
        <p v-if="s.trace.feedback.input.comment">{{s.trace.feedback.input.comment}}</p>
      </div>
      <dl class="facts">
        <dt>任务</dt><dd>{{label(s.trace.intent)}} · {{showTime(s.trace.started_at)}}</dd>
        <dt>执行步骤</dt><dd>{{s.trace.nodes.length}} 个节点 · {{s.trace.tools.length}} 次工具执行</dd>
        <template v-if="s.trace.missing?.length"><dt>待补</dt><dd>{{s.trace.missing.map(label).join('、')}}</dd></template>
      </dl>
      <details class="run-debug" v-if="s.trace.nodes.length">
        <summary>查看节点</summary>
        <p v-for="(node,i) in s.trace.nodes" :key="i">{{label(node.node)}} · {{label(node.status)}} {{node.reason}}</p>
      </details>
      <details class="run-debug" v-if="s.trace.model_calls?.length" open>
        <summary>模型请求 · {{s.trace.model_calls.length}} 次</summary>
        <div v-for="(call,i) in s.trace.model_calls" :key="i">
          <b>{{i+1}}. {{label(call.prompt)}} v{{call.version}} · {{call.source==='model'?'模型实测':'模拟测试'}}</b>
          <p>{{call.model}} · {{call.duration_ms}} ms · {{label(call.status)}}</p>
          <p v-if="call.tool">{{label(call.tool)}} · {{call.paired?'已配对':'未配对'}} <small>{{call.tool_call_id}}</small></p>
          <p v-if="call.prompt_tokens!=null && call.completion_tokens!=null">输入 {{call.prompt_tokens}} · 输出 {{call.completion_tokens}} token</p>
          <p class="amber">{{call.reason}}</p>
        </div>
      </details>
      <ol class="timeline">
        <li v-for="call in s.trace.tools" :key="call.step">
          <CheckCircle2 :size="18" :class="call.status==='ok'?'green':'amber'"/>
          <div><strong>{{label(call.tool)}}</strong> <small>{{call.duration_ms}} ms</small>
            <code>{{call.tool}}</code><p v-if="call.parameters">输入摘要 · {{call.parameters}}</p><p>{{call.summary}}</p></div>
        </li>
      </ol>
      <p class="muted" v-if="!s.trace.tools.length">本次执行未调用工具。</p>
      <p v-if="s.trace.error" role="alert">{{s.trace.error.message}}</p>
      <h3 v-if="s.trace.citations.length">可核对的依据</h3>
      <button class="trace-source" v-for="c in s.trace.citations" :key="c.chunk_id+c.as_of" @click="reference(c)">{{c.as_of}} · {{c.clause_id}} <ChevronRight :size="14"/></button>
      <button class="secondary" v-if="s.view==='runs'" @click="s.openSession(s.trace.session_id)">回到关联会话</button>
    </template>
    <template v-if="s.panel==='draft' && draft">
      <DraftEditor v-if="editing" :draft="draft" :saving="s.saving" :stale="s.draftStale"
        @save="s.changeDraft('save',$event)" @back="editing=false;s.failure=''" @reload="s.showDraft(draft.draft_id)"/>
      <template v-else>
        <div class="between"><span class="tag">版本 {{draft.version}}</span><small>更新于 {{showTime(draft.updated_at)}}</small></div>
        <div v-if="draft.needs_recheck" class="notice warning" role="status">
          {{ recheckMessage(draft.recheck_reason) }}。下方是原版本，需要重新核对。
        </div>
        <ReviewDetails :record="draft" @source="reference"/>
        <div v-if="draft.missing.length" class="notice warning">暂不可确认 {{draft.missing.map(label).join('、')}}</div>
        <div v-else-if="!draft.needs_recheck && draft.route==='exception'" class="notice warning">此申请含超标费用，仅可发起例外人工复核。缺失的例外材料仍需补交。</div>
        <p class="notice">仅创建本地模拟工单。不会自动通过审批或付款。</p>
        <div v-if="draft.status==='active'" class="panel-actions">
          <button v-if="s.draftStale" class="primary" :disabled="s.saving" @click="s.showDraft(draft.draft_id)">重新预览</button>
          <template v-else-if="askCancel">
            <button class="secondary" @click="askCancel=false">返回</button>
            <button class="primary danger" :disabled="s.saving" @click="s.changeDraft('cancel')">确定取消草稿</button>
          </template>
          <template v-else>
            <button class="plain" :disabled="s.saving" @click="askCancel=true"><Trash2 :size="15"/>取消草稿</button>
            <button class="secondary" :disabled="s.saving" @click="editing=true;s.failure=''"><Pencil :size="15"/>修改草稿</button>
            <button v-if="draft.needs_recheck" class="primary" @click="s.changeDraft('refresh')" :disabled="s.saving"><RotateCcw :size="15"/>重新计算</button>
            <button v-else-if="draft.can_confirm && !s.draft?.preview_ref" class="primary" @click="s.showDraft(draft.draft_id)">重新预览</button>
            <button v-else class="primary" :disabled="!draft.can_confirm || s.saving" @click="s.changeDraft('confirm')">
              {{draft.route==='exception' ? '确认发起复核' : '确认创建工单'}}
            </button>
          </template>
        </div>
      </template>
    </template>
    <template v-if="s.panel==='ticket' && s.ticket">
      <div class="ticket-heading"><FileCheck2 :size="26"/><div><strong>{{s.ticket.ticket_id}}</strong>
        <small>本地模拟工单 · {{showTime(s.ticket.created_at)}}</small></div><span class="tag">{{label(s.ticket.status)}}</span></div>
      <ReviewDetails :record="s.ticket.snapshot" @source="reference"/>
      <div class="panel-actions">
        <button class="secondary" :disabled="s.saving" @click="close();s.view='tickets'">查看工单列表</button>
        <button class="primary" :disabled="s.saving" @click="s.openReview(s.ticket.ticket_id)">进入协作复核</button>
      </div>
    </template>
    <form v-if="s.panel==='feedback'" class="editor" @submit.prevent="s.vote(s.feedbackRun,false,comment,issue)">
      <label>问题类型<select v-model="issue"><option value="incorrect">结论或金额有误</option><option value="citation">依据不准确</option>
        <option value="missing">信息遗漏</option><option value="workflow">流程问题</option><option value="other">其他</option></select></label>
      <label>补充说明（可选）<textarea v-model="comment" rows="5" maxlength="1000" placeholder="请勿提供真实身份或票据信息"></textarea></label>
      <button class="primary" type="submit">保存演示反馈</button>
    </form>
    <template v-if="s.panel==='help'">
      <h2>用一笔差旅费试试</h2>
      <ol class="guide">
        <li>选择“查住宿标准”，发送后点击引用，查看制度原文及生效区间。</li>
        <li>选择“预审报销”，查看逐晚房价、超标原因和待核的高铁费用。</li>
        <li>补充“酒店改为每晚 480 元”，再补充“高铁是二等座，票据齐了”。</li>
        <li>在“预览草稿”中修改实际日期、申报范围和事由，保存后再确认。也可用下方的模拟行程补齐信息。</li>
        <li>从已建工单进入“协作复核”，切换流程并比较检查结果。符合条件时可单独确认投递至本机沙箱，右上角查看站内通知。</li>
      </ol>
      <button class="secondary" @click="s.input='2026 年 12 月 20 日去深圳做项目验收，当天入住，22 日退房返回。去回当天坐高铁，只报这两项，帮我提交。';s.view='chat';close()">填入模拟行程</button>
      <h3>使用范围</h3>
      <p class="muted">适用普通员工境内单人出差。支持深圳、上海、长沙、武汉的住宿和高铁场景。未覆盖的制度需人工核对。</p>
      <p class="muted">{{s.health?.actual_mode==='llm'?'当前启用模型辅助，问题与本轮必要信息会发送到配置的模型服务。':'当前使用本地规则。'}}仅输入模拟信息。可通过左下角切换演示身份。</p>
    </template>
    <p v-if="s.failure" role="alert" class="error-text">{{s.failure}}</p>
  </Sheet>
</template>
