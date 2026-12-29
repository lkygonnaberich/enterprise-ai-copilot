import type { components } from './schema'

type S = components['schemas']
interface Events {
  run_started: S['RunStarted']
  tool_started: S['ToolStarted']
  tool_finished: S['ToolFinished']
  citation: S['CitationEvent']
  answer_delta: S['AnswerDelta']
  needs_input: S['NeedsInput']
  draft_ready: S['DraftReady']
  error: S['ErrorEvent']
  done: S['Done']
}
export type Frame = { [K in keyof Events]: { event: K; data: Events[K] } }[keyof Events]

export class IncompleteStream extends Error {}

// TypeScript 类型在浏览器中已擦除。先校验事件名、终态和页面会读取的字段，再推进续读游标。
const terminal = new Set<Exclude<S['State'], 'running'>>([
  'completed', 'needs_info', 'no_evidence', 'conflict', 'manual_review',
  'out_of_scope', 'failed', 'cancelled', 'interrupted',
])
const mode = (value: unknown) => value === 'demo' || value === 'llm'
const textList = (value: unknown) => Array.isArray(value) && value.every(item => typeof item === 'string')
const checks: { [K in keyof Events]: (p: Events[K]) => boolean } = {
  run_started: p => mode(p.actual_mode),
  tool_started: p => typeof p.tool === 'string' && Number.isSafeInteger(p.step),
  tool_finished: p => typeof p.tool === 'string' && Number.isSafeInteger(p.step) &&
    ['ok', 'failed', 'cancelled'].includes(p.status),
  citation: p => typeof p.citation?.chunk_id === 'string',
  answer_delta: p => typeof p.text === 'string',
  needs_input: p => textList(p.missing) && typeof p.question === 'string',
  draft_ready: p => typeof p.draft_id === 'string' && Number.isSafeInteger(p.version) &&
    typeof p.can_confirm === 'boolean',
  error: p => typeof p.error?.message === 'string',
  done: p => p.status !== 'running' && terminal.has(p.status) && mode(p.actual_mode) &&
    Number.isSafeInteger(p.revision) && p.revision >= 0 && textList(p.missing),
}

export async function readStream(
  stream: ReadableStream<Uint8Array>,
  onFrame: (frame: Frame) => void,
  after = 0,
) {
  let run = '', last = after, ended = false
  await readEvents(stream, (name, id, raw) => {
    const payload = JSON.parse(raw)
    if (!Number.isSafeInteger(payload?.seq) || payload.seq < 1 || String(payload.seq) !== id ||
        typeof payload.run_id !== 'string' || !/^[A-Za-z0-9_.-]{1,128}$/.test(payload.run_id) ||
        (run && run !== payload.run_id)) throw new Error('事件标识不匹配')
    run = payload.run_id
    if (payload.seq > last) {
      if (ended || payload.seq !== last + 1) throw new IncompleteStream('事件流序号中断')
      if (!Object.hasOwn(checks, name) || !checks[name as keyof Events](payload)) {
        throw new Error('事件类型或内容不符合约定')
      }
      onFrame({ event: name, data: payload } as Frame)
      last = payload.seq
      ended = name === 'done'
    }
  })
  if (!ended) throw new IncompleteStream('连接中断，正在恢复上次执行')
}

export async function readInbox(stream:ReadableStream<Uint8Array>, onPulse:(revision:string)=>void) {
  let received = false
  await readEvents(stream,(name,id,raw)=>{
    const data:S['InboxPulse'] = JSON.parse(raw)
    if (name!=='inbox_changed' || id || !data || Object.keys(data).length!==1 ||
      typeof data.revision!=='string' || !/^pulse_[0-9a-f]{24}$/.test(data.revision)) {
      throw new Error('通知事件不符合约定')
    }
    received = true
    onPulse(data.revision)
  })
  if (!received) throw new IncompleteStream('未收到通知同步提示')
}

// 消息和站内提醒共用分帧，分别校验事件内容和结束条件。
async function readEvents(
  stream:ReadableStream<Uint8Array>, onEvent:(name:string,id:string,raw:string)=>void,
) {
  const reader = stream.getReader()
  const decoder = new TextDecoder('utf-8', {fatal:true})
  let buffer = '', id = '', name = ''
  let data:string[] = []
  function line(value:string) {
    if (value === '') {
      if (data.length) onEvent(name,id,data.join('\n'))
      name = ''
      data = []
      id = ''
      return
    }
    const colon = value.indexOf(':')
    if (colon < 1) return
    const key = value.slice(0, colon)
    const field = value.slice(colon + 1).replace(/^ /, '')
    if (key === 'event') name = field
    if (key === 'id') id = field
    if (key === 'data') data.push(field)
  }

  try {
    while (true) {
      const { value, done } = await reader.read()
      buffer += decoder.decode(value, { stream: !done })
      let start = 0
      for (let i = 0; i < buffer.length; i++) {
        if (buffer[i] !== '\r' && buffer[i] !== '\n') continue
        if (buffer[i] === '\r' && i === buffer.length - 1 && !done) break
        line(buffer.slice(start, i))
        if (buffer[i] === '\r' && buffer[i+1] === '\n') i++
        start = i+1
      }
      buffer = buffer.slice(start)
      if (done) break
    }
  } finally {
    reader.releaseLock()
  }
}
