import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { existsSync } from 'node:fs'
import { resolve } from 'node:path'
import { createInterface } from 'node:readline'
import { DatabaseSync } from 'node:sqlite'
import { expect, test as base, type APIRequestContext, type Locator, type Page } from '@playwright/test'

const root = resolve(process.cwd(), '..')
const python = resolve(root, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')

/** 每个测试都有自己的文件库和子进程。重启保留端口和文件，更换进程与登录凭据。 */
async function startServer(path: string, request: APIRequestContext, port = 0, fault = '', overlap = false, lostReceipt = false) {
  const fixture = overlap ? 'overlap' : lostReceipt ? 'lost-receipt' : 'baseline'
  const service = spawn(python, ['-B', '-m', 'backend.tests.browser_server', path, String(port),fault,fixture], {
    cwd: root, env: { ...process.env, PYTHONUTF8: '1' }, stdio: 'pipe',
  })
  let errors = ''
  service.stderr.on('data', chunk => { errors += chunk.toString() })
  const exit = once(service, 'close')
  const output = createInterface({ input: service.stdout })
  async function control(command: 'hold' | 'release' | 'next-day') {
    const ack = once(output, 'line')
    service.stdin.write(command + '\n')
    const [reply] = await Promise.race([ack, exit])
    expect(reply).toBe('ok')
  }
  async function close() {
    if (!service.stdin.destroyed) service.stdin.end()
    const timer = setTimeout(() => service.kill(), 5000)
    try {
      const [code] = await exit
      expect(code, errors || '测试服务未正常退出').toBe(0)
    } finally { clearTimeout(timer) }
  }
  try {
    const [bound] = await Promise.race([
      once(output, 'line'), exit.then(() => { throw new Error(errors || '服务启动失败') }),
    ])
    const origin = 'http://127.0.0.1:' + Number(bound)
    await expect.poll(async () => {
      try {
        const response = await request.get(origin + '/api/v1/health', { timeout: 1500 })
        return await response.json()
      } catch { return null }
    }, { timeout: 15_000 }).toMatchObject({
      actual_mode: fault?'llm':'demo', service: 'ok', index: 'ready', embedding: 'disabled', rerank: 'disabled',
    })
    return { origin, port: Number(bound), close, control }
  } catch (err) {
    await close()
    throw err
  }
}

interface Demo {
  origin: string
  restart: () => Promise<void>
  holdRuns: () => Promise<void>
  releaseRuns: () => Promise<void>
  advanceDay: () => Promise<void>
  row: (sql: string) => Record<string, unknown>
}

export const test = base.extend<{ demo: Demo; modelFault: string; overlap: boolean; lostReceipt:boolean }>({
  modelFault:['',{option:true}],
  overlap:[false,{option:true}],
  lostReceipt:[false,{option:true}],
  demo: async ({ context, page, request,modelFault,overlap,lostReceipt }, use, info) => {
    if (!existsSync(python) || !existsSync(resolve(root, 'frontend/dist/index.html'))) {
      throw new Error('请先在项目根目录运行 scripts/setup.py 并构建当前前端。')
    }
    const db = info.outputPath('demo.sqlite3')
    let server = await startServer(db, request,0,modelFault,overlap,lostReceipt)
    const forbidden: string[] = []
    const errors: string[] = []
    page.on('pageerror', err => errors.push(err.message))
    await context.route('**/*', route => {
      const target = new URL(route.request().url())
      if (target.origin === server.origin) return route.continue()
      forbidden.push(target.origin)
      return route.abort('blockedbyclient')
    })
    try {
      await page.goto(server.origin)
      await expect(page.getByRole('heading', { name: /差旅助手/ })).toBeVisible()
      await expect(page.locator('.mode')).toContainText(modelFault?'模型模式':'规则与关键词检索')
      await use({
        origin: server.origin,
        holdRuns: () => server.control('hold'),
        releaseRuns: () => server.control('release'),
        advanceDay: () => server.control('next-day'),
        async restart() {
          const port = server.port
          await server.close()
          server = await startServer(db, request, port,modelFault,overlap)
        },
        row(sql) {
          const connection = new DatabaseSync(db, { readOnly: true })
          try { return connection.prepare(sql).get() ?? {} }
          finally { connection.close() }
        },
      })
    } finally {
      await server.close()
      expect(forbidden, '页面不应访问应用之外的地址').toEqual([])
      expect(errors, '页面不应出现未处理的异常').toEqual([])
    }
  },
})

export { expect }
export async function capture(page: Page, key: string) {
  const folder = process.env.COPILOT_E2E_SCREENSHOTS
  if (!folder) return
  await page.mouse.move(1, 1)
  await expect(page.getByRole('tooltip')).toHaveCount(0)
  await page.screenshot({path:resolve(folder, test.info().project.name + '-' + key + '.png')})
}

export const question = '深圳出差 3 天 2 晚，每晚 650 元，高铁往返共 860 元，能报多少？'
export const corrected = '酒店改为每晚 480 元。'
export const declared = '高铁是二等座，普通票据齐了。'
export const details = '2026 年 12 月 20 日去深圳做项目验收，当天入住，22 日退房返回。去回当天坐高铁，只报这两项，帮我提交。'
export const trip = '下周一从长沙到上海出差 3 天，做项目验收。'

export const button = (scope: Page | Locator, name: string | RegExp) =>
  scope.getByRole('button', { name, exact: typeof name === 'string' })

export async function navigate(page: Page, name: string) {
  if (await button(page, '展开导航').isVisible()) await button(page, '展开导航').click()
  await button(page.locator('aside'), new RegExp('^' + name)).click()
}

export async function send(page: Page, text?: string) {
  const input = page.getByRole('textbox', {name: '输入差旅问题'})
  const replies = page.locator('article.assistant')
  const before = await replies.count()
  if (text !== undefined) await input.fill(text)
  await button(page, '发送消息').click()
  await expect(replies).toHaveCount(before + 1)
  await expect(input).toBeEnabled()
  await expect(page.getByRole('alert')).toHaveCount(0)
  return replies.last()
}

export async function amounts(parent: Locator, values: string[]) {
  await expect(parent.locator('.metric-row b')).toHaveText(values.map(v => '¥' + v))
}

export async function noOverflow(page: Page) {
  const errors = await page.locator('body, main, .scroll-area, .thread, .sheet-body, .page-content')
    .evaluateAll(elements => elements
      .filter(el => el.scrollWidth > el.clientWidth + 1)
      .map(el => [el.className, el.clientWidth, el.scrollWidth]))
  expect(errors).toEqual([])
}
