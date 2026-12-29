import type { components } from './schema'
import { readInbox, readStream, type Frame } from './stream'

export type Api = components['schemas']
export type Profile = Api['Login']['profile']
export type Tenant = Api['LoginResult']['tenant']
// 切换企业会重新装载应用，旧请求续签仍限定在原来的身份和企业。
export const tenant: Tenant = sessionStorage.getItem('copilot-tenant') === 'branch' ? 'branch' : 'demo'
export const companyNames = {demo:'海岚科技', branch:'青禾制造'} satisfies Record<Tenant, string>
export class ApiError extends Error {
  code: string
  retryable: boolean
  fields: string[]
  constructor(error: Api['Error']) {
    super(error.message)
    this.code = error.code
    this.retryable = error.retryable
    this.fields = error.fields ?? []
  }
}

const base = '/api/v1'
let token = ''
let profile: Profile = sessionStorage.getItem('profile') === 'knowledge_admin' ? 'knowledge_admin' : 'employee'
let renewing: Promise<void> | null = null

async function checked(response: Response) {
  if (response.ok) return response
  const raw = await response.json().catch(() => null)
  throw new ApiError(raw?.code ? raw : { code: 'NETWORK', message: '服务暂不可用，请检查连接。', retryable: true, request_id: '' })
}

export async function login(selected = profile) {
  const response = await checked(await fetch(base + '/demo/login', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ profile: selected, tenant }),
  }))
  const user: Api['LoginResult'] = await response.json()
  if (user.tenant !== tenant || user.role !== selected) throw new Error('登录身份与当前选择不一致，请刷新页面。')
  token = user.access_token
  profile = user.role
  sessionStorage.setItem('profile', profile)
}

async function request(path: string, options: RequestInit = {}, renew = true): Promise<Response> {
  const result = await fetch(base + path, {
    ...options,
    headers: {
      ...(options.body && !(options.body instanceof FormData) ? { 'Content-Type': 'application/json' } : {}),
      ...(token ? {Authorization:'Bearer ' + token} : {}), ...options.headers,
    },
  })
  if (renew && result.status === 401) {
    renewing ??= login().finally(() => { renewing = null })
    await renewing
    return request(path, options, false)
  }
  return checked(result)
}

export async function uploadDocument(form: FormData) {
  const response = await request('/documents', {method:'POST', body:form})
  return {created:response.status === 201, document:await response.json() as Api['Document']}
}

export async function get<T>(path: string): Promise<T> {
  return (await request(path)).json()
}

export async function post<T>(path: string, body?: unknown, method = 'POST', headers: Record<string,string> = {}): Promise<T> {
  const response = await request(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) })
  return response.json()
}

export async function pages<T>(path: string): Promise<T[]> {
  const all: T[] = []
  let cursor: string | null = null
  do {
    const query: string = '?limit=100' + (cursor ? '&cursor=' + encodeURIComponent(cursor) : '')
    const page: { items: T[]; next_cursor: string | null } = await get(path + query)
    all.push(...page.items)
    cursor = page.next_cursor
  } while (cursor)
  return all
}

export async function watchInbox(signal:AbortSignal, onPulse:(revision:string)=>void) {
  const response = await request('/inbox/events', {headers:{Accept:'text/event-stream'},signal})
  if (!response.body || !response.headers.get('content-type')?.startsWith('text/event-stream')) {
    throw new Error('未能连接站内提醒。')
  }
  await readInbox(response.body,onPulse)
}

export async function sendStream(id: string, payload: Api['MessageInput'], onFrame: (frame: Frame) => void, signal: AbortSignal) {
  let seq = 0
  let run = ''
  let complete = false
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      const response = await request('/sessions/' + id + '/messages', {
        method: 'POST', body: JSON.stringify(payload), signal,
        headers: { Accept: 'text/event-stream', 'Last-Event-ID': String(seq) },
      })
      if (!response.body || !response.headers.get('content-type')?.includes('text/event-stream')) {
        throw new Error('服务未返回事件流')
      }
      await readStream(response.body, frame => {
        if (run && frame.data.run_id !== run) throw new Error('恢复时执行编号不一致')
        run = frame.data.run_id
        seq = frame.data.seq
        complete = frame.event === 'done'
        onFrame(frame)
      }, seq)
      return
    } catch (error) {
      if (complete) return
      if (signal.aborted || error instanceof ApiError || attempt === 1) throw error
    }
  }
}

export function describe(error: unknown) {
  if (error instanceof ApiError) return error.message
  if (error instanceof TypeError) return '无法连接本地服务，请稍后重试。'
  return error instanceof Error ? error.message : '操作失败，请稍后重试。'
}
