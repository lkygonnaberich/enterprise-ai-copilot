<script setup lang="ts">
import {computed, onMounted, ref, watch} from 'vue'
import { ArrowDownRight, ChartNoAxesColumn, Check, CircleAlert, RefreshCw } from '@lucide/vue'
import { describe, pages, type Api } from '../api/client'
import {showTime} from '../ui'

type Result=Api['Evaluation']
const props=defineProps<{health?:Api['Health']}>()
const results=ref<Result[]>([])
const failure=ref('')
const loading=ref(false)
const dataset=ref('')
const variant=ref('')
const batch=ref('')
const split=ref('test')
const selectedId=ref('')
const stage=ref('')
const variants=['B0','V0','V1','V2','V3','workflow'] as const
const names: Record<string,string>={B0:'关键词',V0:'无资料回答',V1:'向量',V2:'混合检索',V3:'融合重排',workflow:'工作流'}
const namesByBatch:Record<string,string>={original:'原始关键词',expanded:'扩展关键词',first:'首次工作流',regression:'修复后回归',controlled:'模型对照',improved:'提示词复测',anchored:'引用约束复测',offline:'离线环境'}
const sources:Record<string,string>={offline:'离线实测',model:'模型实测',simulated:'模拟测试'}
const statuses:Record<string,string>={completed:'已完成',failed:'失败',not_run:'未运行'}
const stages:Record<string,string>={retrieval:'检索',decision:'答复类型',phrases:'结论短语',citation:'引用',citations:'引用',provider:'模型服务',intent:'意图',answer:'结论',fields:'字段',amount:'金额',permission:'权限',ask:'追问',refuse:'拒答',tools:'工具',status:'状态',intermediate:'中间步骤',missing:'缺项',forbidden:'禁止动作',confirmation:'确认',stale:'旧预览',write:'工单写入'}
const captions:Record<string,string>={
  recall_at_1:'Recall@1',recall_at_3:'Recall@3',recall_at_5:'Recall@5',mrr_at_10:'MRR@10',
  exact_amount:'金额精确匹配',tools_and_args:'工具及参数匹配',end_to_end:'端到端成功',guard:'保护检查',
  clarification:'正确追问',refusal:'拒答类型与内容',decision_match:'类型匹配',citation_set:'引用集合匹配',key_points:'类型与短语匹配',
  first_ms_p50:'首个有效响应 P50',first_ms_p95:'首个有效响应 P95',done_ms_p50:'全链路 P50',done_ms_p95:'全链路 P95',
  retrieval_ms_p50:'检索 P50',retrieval_ms_p95:'检索 P95',rerank_ms_p50:'重排 P50',rerank_ms_p95:'重排 P95',
  prompt_tokens:'输入 token',completion_tokens:'输出 token',cost:'模型费用',errors:'请求错误',timeouts:'超时',blocked_attempts:'已拦截尝试',unauthorized_writes:'越权写入',
}
const rates=new Set(['recall_at_1','recall_at_3','recall_at_5','exact_amount','tools_and_args','end_to_end','guard','clarification','refusal','decision_match','citation_set','key_points'])
const datasets=computed(()=>Array.from(new Set(results.value.map(r=>r.dataset_version))))
const batches=computed(()=>Array.from(new Set(results.value.flatMap(r=>r.tag?[r.tag]:[]))))
const modelReady=computed(()=>props.health?.actual_mode==='llm')
// 固定单一问答方案时，按实验顺序对照输出约束。检索宏平均不能换算成通过题数。
const compareCounts=computed(()=>variant.value==='workflow'||variant.value.startsWith('V'))
const columns=computed<[string,string][]>(()=>{
  if(variant.value==='workflow') return [['exact_amount','金额匹配'],['tools_and_args','工具参数'],['guard','保护检查']]
  if(variant.value.startsWith('V')) return [['decision_match','答复类型'],['citation_set','引用集合'],['refusal','拒答检查']]
  if(variant.value==='B0') return [['recall_at_1','Recall@1'],['recall_at_3','Recall@3'],['mrr_at_10','MRR@10']]
  return [['recall_at_3','Recall@3'],['mrr_at_10','MRR@10'],['refusal','拒答检查']]
})
const rows=computed(()=>results.value.filter(r=>
  (!dataset.value || r.dataset_version===dataset.value) && (!variant.value || r.variant===variant.value) &&
  (!batch.value || r.tag===batch.value) && (!split.value || r.split===split.value))
  .sort((a,b)=>variant.value?a.created_at.localeCompare(b.created_at):variants.indexOf(a.variant)-variants.indexOf(b.variant)))
const selected=computed(()=>rows.value.find(r=>r.evaluation_id===selectedId.value) ?? rows.value[0])
const categories=computed(()=>Array.from(new Set(selected.value?.failures?.map(f=>f.stage))))
const errors=computed(()=>selected.value?.failures?.filter(f=>!stage.value || f.stage===stage.value) ?? [])
watch(()=>selected.value?.evaluation_id,()=>{stage.value=''})
function value(row:Result,key:string) {
  const v=row.metrics[key]
  if (v==null) return '—'
  if (key.includes('_ms_')) return v.toLocaleString('zh-CN',{maximumFractionDigits:2})+' ms'
  if (rates.has(key)) return (100*v).toLocaleString('zh-CN',{maximumFractionDigits:2})+'%'
  return v.toLocaleString('zh-CN',{maximumFractionDigits:4})
}
function compareValue(row:Result,key:string) {
  if(!compareCounts.value) return value(row,key)
  const n=row.denominators?.[key]
  const score=row.metrics[key]
  return n && score!=null ? Math.round(score*n)+' / '+n : '—'
}
function summary(row:Result){
  if (row.status!=='completed') return statuses[row.status]
  return row.source?sources[row.source]:'来源未注明'
}
function clear() { variant.value='';batch.value='';split.value='';selectedId.value='';dataset.value=datasets.value[0]??'' }
async function fetchReports(){
  loading.value=true
  failure.value=''
  try{
    results.value=await pages<Result>('/evaluations')
    if (!dataset.value) dataset.value=datasets.value[0]??''
    if (!rows.value.length && results.value.length) clear()
  } catch(e){ failure.value=describe(e) }
  finally {loading.value=false}
}
onMounted(fetchReports)
</script>

<template>
  <div class="page-content diagnostic eval-page">
    <div class="between page-title">
      <div><h1>评测中心</h1><p>按版本查看合成场景的实测记录。点击一行，核对分母和失败样本。</p></div>
      <button class="secondary" :disabled="loading" @click="fetchReports"><RefreshCw :size="15" :class="{spin:loading}"/>刷新</button>
    </div>
    <div class="capabilities">
      <b>当前服务</b>
      <span :class="{enabled:modelReady}">回答模型{{modelReady?'已配置':'未启用'}}</span>
      <span :class="{enabled:health?.embedding==='ready'}">向量{{health?.embedding==='ready'?'就绪':health?.embedding==='unavailable'?'不可用':'未启用'}}</span>
      <span :class="{enabled:health?.rerank==='ready'}">重排{{health?.rerank==='ready'?'就绪':health?.rerank==='unavailable'?'不可用':'未启用'}}</span>
      <small>以下为历史报告</small>
    </div>
    <p v-if="failure" class="error-text" role="alert">{{failure}}</p>
    <p v-else-if="loading" class="muted">正在读取报告…</p>
    <div v-else-if="!results.length" class="empty"><ChartNoAxesColumn :size="23"/><p>暂无评测报告。可运行离线评测并重启服务。</p>
      <code>python -m evaluation.run --out evaluation/results/reports</code></div>
    <template v-else>
      <div class="report-filters">
        <label>数据版本<select v-model="dataset"><option v-for="d in datasets" :key="d">{{d}}</option></select></label>
        <label>集合<select v-model="split"><option value="test">测试集</option><option value="dev">开发集</option><option value="all">完整集</option><option value="">全部集合</option></select></label>
        <label>评测方案<select v-model="variant"><option value="">全部方案</option><option v-for="v in variants" :key="v" :value="v">{{ v==='workflow'?'工作流':v+' · '+names[v] }}</option></select></label>
        <label>实验批次<select v-model="batch"><option value="">全部批次</option><option v-for="b in batches" :value="b" :key="b">{{namesByBatch[b] || b}}</option></select></label>
      </div>
      <div v-if="!rows.length" class="empty">没有符合条件的报告。<button class="plain accent" @click="clear">重置筛选</button></div>
      <template v-else-if="selected">
        <div class="comparison">
          <div class="comparison-row column-labels"><span>方案 / 批次</span><span>样本</span><span v-for="[key,label] in columns" :key="key">{{label}}</span><span>失败样本</span><span>来源</span></div>
          <button class="comparison-row" v-for="r in rows" :key="r.evaluation_id" :aria-pressed="selected===r" @click="selectedId=r.evaluation_id">
            <span><b>{{r.variant==='workflow'?'工作流':r.variant+' · '+names[r.variant]}}</b>
              <small>{{r.split==='test'?'测试':r.split==='dev'?'开发':'全部'}} · {{namesByBatch[r.tag??''] || r.tag}}</small>
              <small v-if="r.metrics.end_to_end!=null">端到端成功 {{value(r,'end_to_end')}}</small>
              <small v-else-if="compareCounts && r.metrics.key_points!=null">类型与短语匹配 {{value(r,'key_points')}}</small>
              <small v-else-if="r.metrics.decision_match!=null">回答类型匹配 {{value(r,'decision_match')}}</small></span>
            <span data-col="样本">{{r.sample_count}}</span>
            <span v-for="[key,label] in columns" :key="key" :data-col="label">{{compareValue(r,key)}}</span>
            <span data-col="失败" :class="{amber:r.failed_sample_ids.length>0}">{{r.status==='not_run'?'—':r.failed_sample_ids.length}}</span>
            <span><span class="tag" :class="{neutral:r.source==='offline',warning:r.status!=='completed'||r.source==='simulated'}">{{summary(r)}}</span></span>
          </button>
        </div>
        <p class="metric-caption">{{compareCounts?'分数为通过数 / 适用数。':'只比较同一集合、同一条件的方案。'}}失败样本按自动检查去重。— 表示无适用数据。模型答复未经人工复核，编号匹配不能证明内容正确。</p>
        <section class="report-detail" :key="selected.evaluation_id">
          <div class="between"><h2><ArrowDownRight :size="19"/> {{selected.variant}} · {{names[selected.variant]}}</h2><small>{{showTime(selected.created_at)}}</small></div>
          <p class="muted">{{selected.config_summary}}</p>
          <small>{{selected.evaluation_id}}</small>
          <div v-if="selected.reason" class="notice warning">{{selected.reason}}</div>
          <div v-if="selected.status!=='not_run'" class="measures">
            <div v-for="(_,key) in selected.metrics" :key="key">
              <small>{{captions[key] || key}}</small><b>{{value(selected,String(key))}}</b>
              <small v-if="selected.denominators?.[key]">样本数 {{selected.denominators[key]}}</small>
              <small v-else>不适用</small>
            </div>
          </div>
          <div class="between" v-if="selected.failures?.length">
            <h3>失败与待核查 · {{selected.failed_sample_ids.length}} 条样本</h3>
            <select v-model="stage" aria-label="失败环节"><option value="">全部环节</option><option v-for="s in categories" :key="s" :value="s">{{stages[s] || s}}</option></select>
          </div>
          <p v-else-if="selected.status==='completed'" class="green"><Check :size="15"/> 本次自动检查没有失败项。</p>
          <details class="sample" v-for="(f,i) in errors" :key="f.sample_id+'-'+f.stage+'-'+i">
            <summary><CircleAlert :size="14"/> {{f.sample_id}} · {{stages[f.stage]||f.stage}}　{{f.reason}}</summary>
            <p>{{f.query}}</p>
            <dl class="facts"><dt>预期</dt><dd>{{f.expected || '—'}}</dd><dt>实际</dt><dd>{{f.actual || '—'}}</dd></dl>
          </details>
        </section>
      </template>
    </template>
  </div>
</template>
