<script setup lang="ts">
import {computed,onMounted,ref} from 'vue'
import { BookOpen, Search, ChevronRight, FileText, Upload, RotateCcw, CircleOff, FilePenLine, CheckCircle2 } from '@lucide/vue'
import { describe, pages, post, uploadDocument, type Api } from '../api/client'
import {label} from '../ui'
import Sheet from './Sheet.vue'

const props=defineProps<{admin:boolean;health?:Api['Health']}>()
const emit = defineEmits<{source:[citation:Api['Citation']]}>()
type Doc=Api['Document']
const docs=ref<Doc[]>([])
const chosen=ref<Doc>()
const sections=ref<Api['Chunk'][]>([])
const query=ref('')
const asOf=ref('')
const mode=ref<NonNullable<Api['SearchInput']['mode']>>(props.health?.retrieval ?? 'bm25')
const result=ref<Api['SearchResult']>()
const loading=ref(false)
const failure=ref('')
const notice=ref('')
const operation=ref<'upload'|'retire'>()
const current=ref<Doc>()
const formFailure=ref('')
const saving=ref(false)
const filename=ref('')
const title=ref('')
const version=ref('')
const visibility=ref<Doc['visibility']>('employees')
const sectionLimit=ref(30)
const activeOnly=ref(false)
const visible=computed(()=>docs.value.filter(d=>!activeOnly.value || d.status==='active'))
const states={processing:'解析中',active:'已启用',inactive:'已停用',failed:'解析失败'}
const indexStates={ready:'索引就绪',building:'索引构建中',failed:'索引失败',disabled:'无索引'}
const scores:Record<string,string>={bm25:'BM25',bm25_rank:'关键词名次',vector:'向量相似度',vector_rank:'向量名次',rrf:'RRF',rerank:'重排分数'}
const today=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'}).format(new Date())
const startDate=ref(today)
const endDate=ref('')
const uploadFile=ref<File>()
async function browse(keepNotice=false) {
  loading.value=true
  query.value=''
  asOf.value=''
  chosen.value=result.value=undefined
  failure.value=''
  if (!keepNotice) notice.value=''
  try { docs.value=await pages<Doc>('/documents') }
  catch (e) { failure.value=describe(e) }
  finally {loading.value=false}
}
async function search() {
  if (!query.value.trim() || loading.value) return
  loading.value=true
  chosen.value=result.value=undefined
  failure.value=notice.value=''
  try {
    result.value=await post<Api['SearchResult']>('/knowledge/search',{
      query:query.value.trim(),as_of:asOf.value || undefined,mode:mode.value,limit:5,
    })
  } catch (e) {failure.value=describe(e)}
  finally {loading.value=false}
}
async function read(doc:Doc) {
  if (loading.value) return
  loading.value=true
  failure.value=notice.value=''
  sectionLimit.value=30
  try {
    sections.value=await pages<Api['Chunk']>('/documents/'+doc.document_row_id+'/chunks')
    chosen.value=doc
  } catch (e) { failure.value=describe(e) }
  finally {loading.value=false}
}
function prepare(kind:'upload'|'retire',doc?:Doc) {
  formFailure.value=''
  current.value=doc
  filename.value=''
  uploadFile.value=undefined
  title.value=doc?.title || ''
  version.value=doc?'':'v1'
  visibility.value=doc?.visibility || 'employees'
  startDate.value=today
  endDate.value=''
  operation.value=kind
}
function selectFile(event:Event){
  const file=(event.target as HTMLInputElement).files?.[0]
  uploadFile.value=file
  filename.value=file?.name || ''
  formFailure.value=file && file.size>10*1024*1024?'文件不能超过 10 MiB。':''
}
async function save() {
  const file=uploadFile.value
  if (!props.admin || saving.value || !file) return
  if (file.size>10*1024*1024) {formFailure.value='文件不能超过 10 MiB。';return}
  const form=new FormData()
  form.set('file',file)
  form.set('title',title.value.trim())
  form.set('version',version.value.trim())
  form.set('visibility',visibility.value)
  form.set('effective_from',startDate.value)
  if(endDate.value) form.set('effective_to',endDate.value)
  if(current.value) form.set('replaces_id',current.value.document_row_id)
  saving.value=true
  formFailure.value=''
  try{
    const {created,document:doc}=await uploadDocument(form)
    operation.value=undefined
    activeOnly.value=false
    notice.value=doc.status==='failed' ? '处理失败。'+doc.last_error : !created ? '相同内容已存在，已保留原记录。'
      : doc.status==='active' ? doc.title+' '+doc.version+' 已启用。' : '已接收文件，请刷新查看进度。'
    await browse(true)
  }catch(e){formFailure.value=describe(e)}
  finally{saving.value=false}
}
async function maintain(doc:Doc,action:'reindex'|'deactivate'){
  if (!props.admin || saving.value) return
  saving.value=true
  failure.value=formFailure.value=notice.value=''
  try {
    const found=await post<Doc>('/documents/'+doc.document_row_id+'/'+action)
    operation.value=undefined
    notice.value=action==='deactivate'?'已停用该版本。历史引用和工单快照保留。':
      found.index_status==='ready'?'索引已重建。':found.last_error || '正在构建，请稍后刷新。'
    await browse(true)
  } catch(e){ if(operation.value) formFailure.value=describe(e); else failure.value=describe(e) }
  finally {saving.value=false}
}
onMounted(()=>browse())
</script>

<template>
  <div class="page-content knowledge-page">
    <div class="page-title between"><div><h1>制度知识库</h1><p>按适用日查找模拟制度，查看引用和检索分数。</p></div>
      <button v-if="admin" class="primary" :disabled="saving || loading" @click="prepare('upload')"><Upload :size="16"/>上传资料</button>
    </div>
    <form class="knowledge-search" @submit.prevent="search">
      <label class="search-box"><Search :size="17"/><input v-model="query" maxlength="1000" aria-label="搜索制度" placeholder="搜索城市、费用类型或条款" /></label>
      <input type="date" aria-label="适用日期" v-model="asOf"/>
      <select aria-label="检索方式" v-model="mode">
        <option value="bm25">BM25 关键词</option><option value="vector">中文向量</option>
        <option value="hybrid">混合检索</option><option value="rerank">融合重排</option>
      </select>
      <button type="submit" class="primary" :disabled="loading || !query.trim()">检索</button>
      <button v-if="chosen || result || failure" type="button" class="secondary" :disabled="loading" @click="browse()">全部制度</button>
    </form>
    <p v-if="failure" class="error-text" role="alert">{{failure}}</p>
    <p v-if="notice" class="notice" role="status" :class="{warning:notice.includes('失败')}">{{notice}}</p>
    <p v-if="loading" class="muted">正在读取本地制度…</p>
    <template v-else-if="chosen">
      <h2>{{chosen.title}} · {{chosen.version}}</h2>
      <p class="muted">{{chosen.trust==='policy'?'受控制度':'参考资料'}} · {{chosen.clause_count}} 条 · {{indexStates[chosen.index_status]}}</p>
      <article v-for="part in sections.slice(0,sectionLimit)" :key="part.chunk_id" class="source-text">
        <div class="eyebrow">{{chosen.document_id}} {{chosen.version}} · {{part.effective_from}} 至 {{part.effective_to || '长期有效'}}</div>
        <p>{{part.body}}</p><small>{{part.chunk_id}}</small>
      </article>
      <button class="secondary" v-if="sections.length>sectionLimit" @click="sectionLimit+=30">更多分块</button>
    </template>
    <template v-else-if="result">
      <h3>检索结果 · {{result.hits.length}}</h3>
      <p class="muted">规范化查询 {{result.normalized_query}} · {{result.as_of}} · {{label(result.actual_mode)}}</p>
      <p v-if="result.degraded_reason" class="notice warning">{{result.degraded_reason}}</p>
      <p v-if="result.outcome==='conflict'" class="notice warning">发现冲突条款，请联系管理员核对。</p>
      <p v-if="!result.hits.length" class="empty">未找到可用依据，试试“高铁二等座”或更改日期。</p>
      <button class="search-hit" v-for="hit in result.hits" :key="hit.citation.chunk_id" @click="emit('source',hit.citation)">
        <b>{{hit.rank}}. {{hit.citation.title}} · {{hit.citation.version}}</b>
        <p>{{hit.citation.excerpt}}</p>
        <span class="score-chips"><span class="tag" v-for="(v,k) in hit.scores" :key="k">{{scores[k]||k}} {{Number(v.toFixed(6))}}</span></span>
      </button>
      <p v-if="result.hits.length" class="metric-caption">分数用于排序。业务判断还需核对条款、适用范围与日期。</p>
    </template>
    <template v-else>
      <div class="between doc-list-head">
        <h3>全部制度 <span class="muted">{{visible.length}}</span></h3>
        <label v-if="admin"><input type="checkbox" v-model="activeOnly"/> 仅启用</label>
        <button class="plain" :disabled="saving" @click="browse()"><RotateCcw :size="14"/>刷新</button>
      </div>
      <p v-if="!visible.length" class="empty">暂无可见资料。</p>
      <div class="listing" v-else>
        <div class="library-record" v-for="doc in visible" :key="doc.document_row_id">
          <button class="row-link" :disabled="!doc.clause_count || saving" @click="read(doc)">
            <span class="list-icon"><BookOpen v-if="doc.trust==='policy'" :size="21"/><FileText v-else :size="21"/></span>
            <span class="row-body"><b>{{doc.title}}</b><small>{{doc.document_id}} · {{doc.version}} · {{doc.clause_count}} 条</small>
              <small v-if="doc.effective_from">{{doc.effective_from}} 至 {{doc.effective_to || '长期有效'}}</small></span>
            <span class="tag" :class="{warning:doc.status==='failed',neutral:doc.status==='inactive'}">{{doc.status==='active' ? (doc.trust==='policy' ? '模拟制度' : '参考资料') : states[doc.status]}}</span>
            <ChevronRight :size="17"/>
          </button>
          <div v-if="admin" class="doc-maintain">
            <small><CheckCircle2 v-if="doc.index_status==='ready'" class="green" :size="13"/>
              {{doc.visibility==='admin'?'仅管理员':'员工可见'}} · {{states[doc.status]}} · {{indexStates[doc.index_status]}}
              <template v-if="doc.index_model"> · {{doc.index_model}} · {{doc.dimension}} 维</template>
              <template v-else-if="doc.index_version"> · {{doc.index_version}}</template>
            </small>
            <span v-if="doc.last_error" class="amber">{{doc.last_error}}</span>
            <div v-if="doc.status==='active'">
              <button class="plain accent" v-if="doc.can_update" :disabled="saving" @click="prepare('upload',doc)"><FilePenLine :size="14"/>更新版本</button>
              <button class="plain" :disabled="saving" @click="maintain(doc,'reindex')"><RotateCcw :size="14"/>重建索引</button>
              <button class="plain" :disabled="saving" @click="prepare('retire',doc)"><CircleOff :size="14"/>停用</button>
            </div>
          </div>
        </div>
      </div>
    </template>
    <Sheet v-if="operation && admin" :title="operation==='retire'?'停用版本':current?'更新参考资料':'上传参考资料'" :busy="saving" @close="!saving && (operation=undefined)">
      <template v-if="operation==='retire' && current">
        <h3>{{current.title}} · {{current.version}}</h3>
        <p class="notice warning">停用后新查询和预审不再使用该版本，未提交的草稿需要重新核对。已创建的工单仍保留原快照。本地工作台不提供重新启用操作。</p>
        <div class="panel-actions"><button class="secondary" :disabled="saving" @click="operation=undefined">返回</button>
          <button class="primary danger" :disabled="saving" @click="maintain(current,'deactivate')">确定停用</button></div>
      </template>
      <form v-else class="editor upload-editor" @submit.prevent="save">
        <p class="notice">仅上传虚构材料。普通参考资料不能改变计费标准。{{current?'新版处理成功后将立即停用 '+current.version+'。':''}}</p>
        <label>资料文件<input required type="file" accept=".txt,.md,.docx,.pdf" @change="selectFile"/>
          <small>{{filename || 'Markdown、TXT、带文本层的 PDF 或 DOCX，限 10 MiB'}}</small></label>
        <label>资料标题<input required maxlength="200" v-model="title" placeholder="如会议室预约指引"/></label>
        <div class="form-grid">
          <label>版本号<input required maxlength="128" v-model="version" pattern="[A-Za-z0-9_.\-]+" placeholder="v2"/></label>
          <label>可见范围<select v-model="visibility"><option value="employees">员工可见</option><option value="admin">仅管理员</option></select></label>
          <label>生效日期<input type="date" required v-model="startDate"/></label>
          <label>失效日期（含，可选）<input type="date" v-model="endDate" :min="startDate"/></label>
        </div>
        <button class="primary" :disabled="saving || !uploadFile || !title.trim() || !version.trim()" type="submit">{{saving?'正在解析…':'上传并解析'}}</button>
      </form>
      <p role="alert" class="error-text" v-if="formFailure">{{formFailure}}</p>
    </Sheet>
  </div>
</template>
