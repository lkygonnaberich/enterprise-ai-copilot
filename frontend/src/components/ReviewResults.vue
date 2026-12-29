<script setup lang="ts">
import { computed } from 'vue'
import { CircleCheck, CircleAlert, ChevronDown, Columns2, Info } from '@lucide/vue'
import { compareReports, elapsed, flagged, levels, plans, roles, strategy, tools, verdicts, type Report } from '../review'
import { showTime } from '../ui'

const props = defineProps<{items:Report[];busy:boolean}>()
const selection = defineModel<string>('selection',{required:true})
const item = computed(()=>props.items.find(r=>r.review_id===selection.value) ?? props.items[0])
const comparison = computed(()=>compareReports(props.items, item.value))
const requests = computed(()=>item.value.traces.reduce((n,t)=>n+t.model_requests,0))
const checks = computed(()=>item.value.traces.reduce((n,t)=>n+t.checks.length,0))
</script>

<template>
  <section class="review-box review-outcome" aria-label="复核结果">
    <div class="report-toolbar">
      <h2>复核结果</h2>
      <span class="tag" :class="item.verdict==='clear'?'success':'warning'" role="status">{{verdicts[item.verdict]}}</span>
      <div class="spacer"></div>
      <select v-model="selection" aria-label="复核历史" :disabled="busy">
        <option v-for="(entry,i) in items" :key="entry.review_id" :value="entry.review_id">
          {{i===0?'最新 · ':''}}{{strategy(entry)}} v{{entry.workflow_version}} · {{showTime(entry.created_at)}} · {{entry.review_id.slice(-4)}}
        </option>
      </select>
    </div>
    <div :key="item.review_id">
      <p class="muted">草稿 v{{item.draft_version}} · 流程 v{{item.workflow_version}} · {{checks}} 项检查 · {{requests}} 次模型请求 · 总耗时 {{elapsed(item.elapsed_ms)}}</p>
      <div v-if="comparison" class="compare-note">
        <Columns2 :size="16"/><b>{{comparison.match?'两种方式的检查结果一致':'两种方式未能确认一致'}}</b>
        <span>{{strategy(item)}} {{elapsed(item.elapsed_ms)}} · {{strategy(comparison.other)}} {{elapsed(comparison.other.elapsed_ms)}}</span>
      </div>
      <p v-else class="compare-note"><Columns2 :size="16"/>用同版流程再运行一次{{item.strategy==='single'?'协作复核':'单流程对照'}}可比较结论和耗时。</p>
      <details v-for="t in item.traces" :key="t.node" class="report-row" :open="flagged(t)">
        <summary>
          <CircleAlert v-if="flagged(t)" class="warning" :size="17"/>
          <CircleCheck v-else class="green" :size="17"/>
          <b>{{roles[t.node].name}}</b>
          <small>{{plans[t.planner]}} · {{t.transport==='mcp'?'MCP':'本地'}} · {{t.checks.length}} 项</small>
          <span>{{elapsed(t.elapsed_ms)}}</span><ChevronDown :size="16"/>
        </summary>
        <div class="check-list">
          <p v-if="t.model_requests" class="muted">模型请求 {{t.model_requests}} 次 · 输入 {{t.input_tokens ?? '未报告'}} token · 输出 {{t.output_tokens ?? '未报告'}} token</p>
          <p v-if="t.error" class="error-text">{{t.error}}</p>
          <div v-for="c in t.checks" :key="c.tool">
            <small :class="{warning:c.level==='manual'||c.level==='blocked'}">{{tools[c.tool]}} · {{levels[c.level]}}</small>
            <p>{{c.detail}}</p>
          </div>
        </div>
      </details>
      <p class="review-caution"><Info :size="14"/>仅核对快照和本人声明，未验真票据。审批状态以原工单为准。</p>
    </div>
  </section>
</template>
