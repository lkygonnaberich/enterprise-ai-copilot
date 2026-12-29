import { computed, ref, watch } from 'vue'
import { ApiError, describe, get, login, pages, post, sendStream, tenant, type Api, type Profile, type Tenant } from '../api/client'
import { label } from '../ui'

export type View = 'chat' | 'knowledge' | 'tickets' | 'runs' | 'skills' | 'evaluation' | 'review'
export type Panel = 'help' | 'source' | 'trace' | 'draft' | 'ticket' | 'feedback'
type Pending = { id: string; body: Api['MessageInput'] }

export function useWorkspace() {
  const profile = ref<Profile>(sessionStorage.getItem('profile') === 'knowledge_admin' ? 'knowledge_admin' : 'employee')
  const scope = tenant === 'demo' ? profile.value : tenant + '-' + profile.value
  const cacheKey = 'copilot-session-' + scope
  const viewKey = 'copilot-view-' + scope
  const reviewKey = 'copilot-review-' + scope
  const reviewTicketId = ref(sessionStorage.getItem(reviewKey) ?? '')
  watch(reviewTicketId, value => sessionStorage.setItem(reviewKey, value))
  const lastView = sessionStorage.getItem(viewKey)
  const view = ref<View>(lastView === 'tickets' || lastView === 'knowledge' || lastView === 'runs' || lastView === 'skills' || lastView === 'evaluation' || lastView === 'review' ? lastView : 'chat')
  watch(view, value => sessionStorage.setItem(viewKey, value))
  const health = ref<Api['Health']>()
  const signedIn = ref(false)
  const loading = ref(true)
  const busy = ref(false)
  const saving = ref(false)
  const failure = ref('')
  const notice = ref('')
  const sessions = ref<Api['SessionHeader'][]>([])
  const chat = ref<Api['SessionDetail']>()
  const draft = ref<Api['DraftPreview']>()
  const draftStale = ref(false)
  const tickets = ref<Api['Ticket'][]>([])
  const drafts = ref<Api['Draft'][]>([])
  const ticket = ref<Api['Ticket']>()
  const source = ref<Api['Citation']>()
  const original = ref('')
  const trace = ref<Api['Run']>()
  const feedbackRun = ref('')
  const votes = ref<Record<string, boolean>>({})
  const panel = ref<Panel>()
  const input = ref('')
  const pending = ref('')
  const delta = ref('')
  const progress = ref('')
  const runId = ref('')
  const stopRequested = ref(false)
  const retry = ref<Pending>()
  const canSend = computed(() => !!input.value.trim() && !loading.value && !busy.value)
  let serial = 0
  let noticeTimer = 0
  function toast(text: string) {
    window.clearTimeout(noticeTimer)
    notice.value = text
    noticeTimer = window.setTimeout(() => { notice.value = '' }, 3400)
  }
  function fail(err: unknown) {
    failure.value = describe(err)
  }
  function clear() {
    failure.value = ''
    notice.value = ''
    panel.value = undefined
  }
  async function reloadLists() {
    const [history, orders, versions] = await Promise.all([
      pages<Api['SessionHeader']>('/sessions'), pages<Api['Ticket']>('/tickets'), pages<Api['Draft']>('/drafts'),
    ])
    sessions.value = history
    tickets.value = orders
    drafts.value = versions
  }
  async function loadSession(id: string, wait = false) {
    const current = ++serial
    let data = await get<Api['SessionDetail']>('/sessions/' + id)
    // 服务可能仍在完成已提交的消息。只刷新状态，不自动重发新消息。
    if (wait) {
      for (let n = 0; n < 310 && data.messages.at(-1)?.role === 'user'; n++) {
        const last = await get<Api['Run']>('/runs/' + data.messages.at(-1)!.run_id)
        if (last.status !== 'running') {
          if (last.status !== 'completed' && last.status !== 'needs_info') {
            toast(last.error?.message || label(last.status))
          }
          data = await get<Api['SessionDetail']>('/sessions/' + id)
          break
        }
        await new Promise(resolve => setTimeout(resolve, 400))
        data = await get<Api['SessionDetail']>('/sessions/' + id)
      }
    }
    const nextDraft = data.state.draft_id ? await get<Api['DraftPreview']>('/drafts/' + data.state.draft_id) : undefined
    if (serial !== current) return
    chat.value = data
    draft.value = nextDraft
    localStorage.setItem(cacheKey, id)
  }
  async function boot() {
    loading.value = true
    clear()
    try {
      health.value = await get<Api['Health']>('/health')
      await login(profile.value)
      signedIn.value = true
      if (tenant !== 'demo') health.value = await get<Api['Health']>('/health')
      await reloadLists()
      const last = localStorage.getItem(cacheKey)
      if (last && sessions.value.some(s => s.session_id === last)) await loadSession(last, true)
    } catch (err) {
      failure.value = err instanceof ApiError && err.code === 'NOT_FOUND' ?
        '演示账户未启用，请使用 --demo 启动本地服务。' : describe(err)
    } finally {
      loading.value = false
    }
  }
  function switchProfile(next: Profile) {
    if (busy.value || saving.value) return
    sessionStorage.setItem('profile', next)
    location.reload()
  }
  function switchTenant(next: Tenant) {
    if (busy.value || saving.value) return
    sessionStorage.setItem('copilot-tenant', next)
    location.reload()
  }
  async function openReview(id: string) {
    if (busy.value || saving.value) return
    clear()
    try {
      if (!tickets.value.some(t => t.ticket_id === id)) await reloadLists()
      if (!tickets.value.some(t => t.ticket_id === id)) throw new Error('该工单暂时无法查看。')
      reviewTicketId.value = id
      view.value = 'review'
    } catch (err) { fail(err) }
  }
  async function openSession(id: string) {
    if (busy.value) return
    clear()
    retry.value = undefined
    input.value = ''
    view.value = 'chat'
    loading.value = true
    try { await loadSession(id, true) } catch (err) { fail(err) }
    finally { loading.value = false }
  }
  function fresh() {
    if (busy.value || loading.value) return
    serial++
    clear()
    retry.value = undefined
    input.value = ''
    chat.value = undefined
    draft.value = undefined
    localStorage.removeItem(cacheKey)
    view.value = 'chat'
  }
  async function more() {
    const current = chat.value
    if (!current?.next_cursor) return
    try {
      const older = await get<Api['SessionDetail']>('/sessions/' + current.session.session_id +
        '?cursor=' + encodeURIComponent(current.next_cursor))
      if (chat.value === current) {
        current.messages.unshift(...older.messages)
        current.next_cursor = older.next_cursor
      }
    } catch (err) { fail(err) }
  }
  async function stop() {
    stopRequested.value = true
    if (runId.value) {
      try { await post('/runs/' + runId.value + '/cancel') } catch (err) { fail(err) }
    }
  }
  async function send(replay?: Pending, newTask = false) {
    if (busy.value || (!replay && !canSend.value)) return
    clear()
    busy.value = true
    runId.value = ''
    stopRequested.value = false
    progress.value = '正在接收消息'
    pending.value = replay?.body.text ?? input.value.trim()
    input.value = ''
    delta.value = ''
    let work = replay
    try {
      if (!work) {
        const session = chat.value?.session ?? await post<Api['SessionHeader']>('/sessions', {})
        localStorage.setItem(cacheKey,session.session_id)
        work = { id:session.session_id, body: { text: pending.value, client_request_id: crypto.randomUUID(),
          expected_revision:session.revision, start_new_task:newTask } }
      }
      retry.value = undefined
      const abort = new AbortController()
      const timer = window.setTimeout(() => abort.abort(), 125000)
      try {
        await sendStream(work.id, work.body, frame => {
          runId.value = frame.data.run_id
          if (frame.event === 'run_started') {
            if (frame.data.actual_mode === 'llm') progress.value='正在识别问题与本轮变更'
            if (stopRequested.value) void stop()
          }
          if (frame.event === 'tool_started') progress.value = label(frame.data.tool)
          if (frame.event === 'answer_delta') delta.value += frame.data.text
          if (frame.event === 'error') failure.value = frame.data.error.message
          if (frame.event === 'done' && frame.data.status === 'cancelled') {
            toast(chat.value?.state.draft_id ? '已停止，原草稿已保留' : '本次执行已停止')
          }
        }, abort.signal)
      } finally { window.clearTimeout(timer) }
      await Promise.all([loadSession(work.id), reloadLists()])
    } catch (err) {
      fail(err)
      if (work) {
        if (!(err instanceof ApiError) || err.retryable) retry.value = work
        else input.value = work.body.text
        await loadSession(work.id, true).catch(() => {})
      } else input.value = pending.value
    } finally {
      busy.value = false
      pending.value = ''
      delta.value = ''
    }
  }
  async function showSource(citation: Api['Citation'], historical = false) {
    source.value = citation
    original.value = citation.excerpt
    panel.value = 'source'
    if (historical) return
    try {
      const result = await get<Api['ChunkPage']>('/documents/' + citation.document_row_id + '/chunks?chunk_id=' + citation.chunk_id)
      if (source.value?.chunk_id === citation.chunk_id) original.value = result.items[0]?.body ?? citation.excerpt
    } catch { toast('原文暂不可访问，当前显示当时的引用快照。') }
  }
  async function showRun(id: string) {
    try {
      trace.value = await get<Api['Run']>('/runs/' + id)
      panel.value = 'trace'
    } catch (err) { fail(err) }
  }
  async function vote(id: string, helpful: boolean, comment?:string, issue?:Api['FeedbackInput']['issue_type']) {
    try {
      await post('/feedback',{run_id:id,helpful,comment,issue_type:issue})
      votes.value[id] = helpful
      panel.value = undefined
      toast('已保存本次演示反馈')
    } catch (err) { fail(err) }
  }
  async function showDraft(id: string) {
    clear()
    try {
      const preview = await get<Api['DraftPreview']>('/drafts/' + id)
      const latest = preview.draft
      if (chat.value?.session.session_id === latest.session_id &&
          (chat.value.state.draft_version !== latest.version || latest.status !== 'active')) {
        // 另一页面已修改或关闭草稿，需要同步会话修订号才能继续发送。
        await Promise.all([loadSession(latest.session_id), reloadLists()])
      } else draft.value = preview
      draftStale.value = false
      if (latest.status !== 'active') {
        toast('草稿已关闭，请查看最新记录。')
        return
      }
      panel.value = 'draft'
    } catch (err) { fail(err) }
  }
  async function showTicket(id: string) {
    try {
      ticket.value = await get<Api['Ticket']>('/tickets/' + id)
      panel.value = 'ticket'
    } catch (err) { fail(err) }
  }
  async function changeDraft(action: 'save'|'confirm'|'cancel'|'refresh', patch?:Api['Fields']) {
    if (!draft.value || draftStale.value || saving.value || busy.value) return
    saving.value = true
    failure.value = ''
    const {draft:active,preview_ref} = draft.value
    const url = '/drafts/' + active.draft_id
    const version = active.version
    try {
      if (action === 'confirm') {
        if (!preview_ref || !active.can_confirm) throw new Error('请重新查看草稿')
        const cache = 'confirm-' + scope + '-' + active.draft_id + '-' + version
        const key = sessionStorage.getItem(cache) ?? crypto.randomUUID()
        sessionStorage.setItem(cache, key)
        ticket.value = await post<Api['Ticket']>(url + '/confirm', { version, preview_ref, confirmed:true },
          'POST', { 'Idempotency-Key':key })
        panel.value = 'ticket'
        toast('已创建本地模拟工单')
      } else if (action === 'cancel') {
        await post(url + '/cancel', {version})
        panel.value = undefined
        toast('草稿已取消')
      } else {
        const payload = action === 'refresh' ? {version,recalculate:true} : {version,patch}
        await post(url, payload, 'PATCH')
        draft.value = await get<Api['DraftPreview']>(url)
        toast('草稿已更新，请重新核对')
      }
      await reloadLists()
      if (chat.value?.session.session_id === active.session_id) await loadSession(active.session_id)
    } catch (err) {
      fail(err)
      if (err instanceof ApiError && ['VERSION_CONFLICT','POLICY_CHANGED','PREVIEW_STALE','DRAFT_CLOSED'].includes(err.code)) {
        if (draft.value) draft.value.preview_ref = null
        if (err.code === 'POLICY_CHANGED' && draft.value) {
          draft.value.draft.can_confirm = false
          draft.value.draft.needs_recheck = true
          draft.value.draft.recheck_reason = 'policy_changed'
        } else draftStale.value = true
      }
    } finally {saving.value = false}
  }
  return {profile, view, health, signedIn, loading,busy,saving,failure,notice,sessions,chat,draft,draftStale,drafts,ticket,tickets,
    source,original,trace,feedbackRun,votes,panel,input,pending,delta,progress,retry,canSend,stopRequested,
    boot, switchProfile, switchTenant, tenant, scope, reviewTicketId, openReview, reloadLists, openSession, fresh, more, stop, send, showSource,showRun,vote,showDraft,
    showTicket,changeDraft,fail,clear,toast}
}
