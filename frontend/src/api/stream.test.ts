import { describe, expect, it } from 'vitest'
import { IncompleteStream, readInbox, readStream } from './stream'

const message = 'id: 1\nevent: answer_delta\ndata: {"seq":1,"text":"跨期住宿",\ndata: "run_id":"r"}\n\n'
const done = 'id: 2\nevent: done\ndata: {"seq":2,"run_id":"r","status":"completed","actual_mode":"demo","revision":1,"missing":[]}\n\n'

function source(text: string, bytewise = false) {
  return new ReadableStream<Uint8Array>({
    start(controller) {
      const bytes = new TextEncoder().encode(text)
      if (bytewise) for (const b of bytes) controller.enqueue(Uint8Array.of(b))
      else controller.enqueue(bytes)
      controller.close()
    },
  })
}

describe('SSE 按事件而非网络分块解析', () => {
  for (const separator of ['\n','\r','\r\n']) {
    it('跨字节、粘包与换行 ' + JSON.stringify(separator), async () => {
      const frames: string[] = []
      await readStream(source((': 注释\n' + message + done).replaceAll('\n', separator), true), frame => {
        frames.push(frame.event === 'answer_delta' ? frame.data.text : frame.event)
      })
      expect(frames).toEqual(['跨期住宿', 'done'])
    })
  }
  it('续读时丢弃已处理的 seq', async () => {
    const results: number[] = []
    await readStream(source(message + done), f => results.push(f.data.seq), 1)
    expect(results).toEqual([2])
  })
  it('末帧不完整或序号跳跃时请求恢复', async () => {
    await expect(readStream(source(message + done.trim()), () => {})).rejects.toThrow(IncompleteStream)
    await expect(readStream(source(done), () => {})).rejects.toThrow(IncompleteStream)
  })
  it('不允许跨运行拼接', async () => {
    await expect(readStream(source(message + done.replace('"r"', '"other"')), () => {})).rejects.toThrow('事件标识')
  })
  it('明确处理错误与取消终态', async () => {
    const events: string[] = []
    const error = 'id: 1\nevent: error\ndata: {"seq":1,"run_id":"r","error":{"code":"CANCELLED","message":"已取消","retryable":false,"request_id":"req_a"}}\n\n'
    await readStream(source(error + done.replace('completed','cancelled')),
      f => events.push(f.event === 'done' ? f.data.status : f.event))
    expect(events).toEqual(['error','cancelled'])
  })
  it.each([
    ['序号为零', message.replace('id: 1', 'id: 0').replace('"seq":1', '"seq":0')],
    ['运行标识非字符串', message.replace('"r"', '42')],
    ['未知事件', message.replace('answer_delta', 'unknown')],
    ['回答非文本', message.replace('"跨期住宿"', '1234')],
    ['错误没有消息正文', message.replace('answer_delta', 'error')],
  ])('不派发非法帧并保留上次游标 · %s', async (_, invalid) => {
    const seen: number[] = []
    await expect(readStream(source(invalid + done), f => seen.push(f.data.seq))).rejects.toThrow('事件')
    expect(seen).toEqual([])
  })
  it.each(['running', 'undefined'])('拒绝不完整的终态 · %s', async status => {
    const seen: number[] = []
    await expect(readStream(source(message + done.replace('completed', status)),
      f => seen.push(f.data.seq))).rejects.toThrow('事件')
    expect(seen).toEqual([1])
  })
})

describe('独立的站内提醒协议',()=>{
  const version='pulse_'+'e'.repeat(24)
  const frame='event: inbox_changed\r\ndata: {"revision":"'+version+'"}\r\n\r\n'
  it('逐字节恢复，允许连接结束和合并多条变更', async()=>{
    const seen:string[]=[]
    await readInbox(source(frame+frame,true), value=>seen.push(value))
    expect(seen).toEqual([version,version])
  })
  it('缺首帧、伪造事件与包含业务字段均不能作为通知',async()=>{
    for(const s of ['',frame.replace('inbox_changed','done'),frame.replace('}',',"amount":50}'),frame.replace(version,'invalid')]) {
      await expect(readInbox(source(s),()=>undefined)).rejects.toThrow()
    }
  })
})
