import { amounts, button, capture, corrected, expect, navigate, noOverflow, question, send, test } from './fixture'

const complete = '2026年12月20日去深圳出差，当天入住，22日退房返回，住2晚每晚400元，只报住宿，事由是项目验收，普通票据齐全。'

test('T17/T20/T30 跨日打开草稿，先提示重算，保留历史且不自动建单', async ({ page, demo }) => {
  await send(page, complete)
  await expect(button(page, '预览并确认')).toBeVisible()
  await demo.advanceDay()
  await page.reload()
  await expect(page.locator('.draft-chip')).toContainText('申请日期已变化')
  await expect(button(page, '重新核对草稿')).toBeVisible()
  await expect(button(page, '预览并确认')).toHaveCount(0)
  await amounts(page.locator('article.assistant'), ['800.00', '800.00', '0.00', '0.00'])
  await navigate(page, '业务工单')
  await expect(page.locator('.row-link')).toContainText('待重算')
  await page.locator('.row-link').click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('版本 1')
  await expect(dialog).toContainText('申请日期已变化')
  await expect(button(dialog, '确认创建工单')).toHaveCount(0)
  await noOverflow(page)
  await capture(page, 'draft-recheck')
  expect(demo.row('SELECT count(*) AS n FROM draft_versions').n).toBe(1)
  await button(dialog, '重新计算').click()
  await expect(dialog).toContainText('版本 2')
  await expect(button(dialog, '确认创建工单')).toBeEnabled()
  expect(demo.row('SELECT count(*) AS n FROM draft_versions').n).toBe(2)
  expect(demo.row('SELECT count(*) AS n FROM tickets').n).toBe(0)
  await button(dialog, '确认创建工单').click()
  await expect(dialog).toHaveAccessibleName('工单详情')
  expect(demo.row('SELECT count(*) AS n FROM tickets').n).toBe(1)
})

test('T20 重启进程、重新登录、接着修订同一份草稿', async ({ page, demo }) => {
  await send(page, question)
  const before = demo.row('SELECT id, session_id FROM drafts')
  expect(before.id).toBeTruthy()
  await demo.restart()
  await page.reload()
  const reply = page.locator('article.assistant')
  await expect(reply).toHaveCount(1)
  await amounts(reply, ['2,160.00', '1,000.00', '300.00', '860.00'])
  await expect(reply).toContainText('报销预审草稿 · v1')
  await amounts(await send(page, corrected), ['1,820.00', '960.00', '0.00', '860.00'])
  expect(demo.row('SELECT id, session_id FROM drafts')).toEqual(before)
  expect(demo.row('SELECT count(*) AS n FROM sessions').n).toBe(1)
  expect(demo.row('SELECT count(*) AS n FROM drafts').n).toBe(1)
  expect(demo.row('SELECT count(*) AS n FROM tickets').n).toBe(0)
  expect(demo.row('SELECT version, known_fen, pending_fen FROM draft_versions ORDER BY version DESC'))
    .toMatchObject({ version: 2, known_fen: 182000, pending_fen: 86000 })
})

test('T24 在中文字符中间截断真实 SSE，使用相同请求和最后完整帧续传', async ({ page, demo }) => {
  const attempts: { body: string | null; after: string }[] = []
  let delivered = 0
  const ids: number[] = []
  // 只损坏第一次响应的传输，所有事件均由本地业务服务实际生成。
  await page.route('**/api/v1/sessions/*/messages', async route => {
    const req = route.request()
    attempts.push({ body: req.postData(), after: req.headers()['last-event-id'] })
    const response = await route.fetch()
    expect(response.status()).toBe(200)
    const bytes = await response.body()
    const first = attempts.length === 1
    const answer = bytes.indexOf('event: answer_delta')
    const split = bytes.findIndex((byte, i) => i > answer && byte >= 0xe0 && byte < 0xf0)
    if (first) {
      expect(answer).toBeGreaterThan(0)
      expect(split).toBeGreaterThan(answer)
    }
    const body = first ? bytes.subarray(0, split + 1) : bytes
    const frames = body.toString().split('\n\n').slice(0,-1)
    for (const frame of frames) ids.push(Number(frame.match(/^id: (\d+)/)?.[1]))
    if (first) delivered = ids.at(-1)!
    await route.fulfill({ response, body })
  })
  const answer = await send(page, question)
  await expect(answer).toContainText('高铁是什么席别')
  await expect(answer).not.toContainText('�')
  await amounts(answer, ['2,160.00', '1,000.00', '300.00', '860.00'])
  expect(attempts).toHaveLength(2)
  expect(delivered).toBeGreaterThan(1)
  expect(attempts[0].after).toBe('0')
  expect(attempts[1]).toEqual({ body: attempts[0].body, after: String(delivered) })
  expect(ids).toEqual(Array.from({ length: ids.length }, (_, i) => i + 1))
  expect(demo.row('SELECT count(*) AS n FROM run_events').n).toBe(ids.length)
  expect(demo.row("SELECT count(*) AS n FROM run_events WHERE event='done'").n).toBe(1)
  for (const [table, n] of [['runs', 1], ['messages', 2], ['draft_versions', 1], ['tickets', 0]]) {
    expect(demo.row('SELECT count(*) AS n FROM ' + table).n, String(table)).toBe(n)
  }
})

test('T17 在另一连接改价后旧预览不可提交，重新预览可见新金额', async ({ page, demo, request }) => {
  const dialog = page.getByRole('dialog')
  await button(await send(page, complete), '预览草稿').click()
  await amounts(dialog, ['800.00', '800.00', '0.00', '0.00'])
  const api = demo.origin + '/api/v1'
  const user = await request.post(api + '/demo/login', { data: { profile: 'employee' } })
  const token = (await user.json()).access_token
  const edit = await request.patch(api + '/drafts/' + demo.row('SELECT id FROM drafts').id, {
    headers: { Authorization: 'Bearer ' + token },
    data: { version: 1, patch: { hotel_rate_cny: '480.00' } },
  })
  expect(edit.status()).toBe(200)
  const stale = page.waitForResponse(r => r.url().endsWith('/confirm'))
  await button(dialog, '确认创建工单').click()
  expect((await stale).status()).toBe(409)
  await expect(dialog.getByRole('alert')).toContainText('内容已更新')
  expect(demo.row('SELECT count(*) AS n FROM tickets').n).toBe(0)
  await button(dialog, '重新预览').click()
  await expect(dialog).toContainText('版本 2')
  await amounts(dialog, ['960.00', '960.00', '0.00', '0.00'])
  await button(dialog, '关闭详情').click()
  await expect(page.locator('.draft-chip')).toContainText('v2')
  await page.reload()
  await expect(page.locator('.assistant')).toContainText('历史预审 · v1')
  await amounts(page.locator('.assistant'), ['800.00', '800.00', '0.00', '0.00'])
  await expect(page.locator('.draft-chip')).toContainText('当前已知支出 ¥960.00')
  await expect(page.locator('.draft-amounts')).toBeInViewport({ratio: 1})
  await noOverflow(page)
  await capture(page, 'draft-after-edit')
  expect(demo.row('SELECT count(*) AS n FROM tickets').n).toBe(0)
  await button(page, '预览草稿').click()
  await button(dialog, '确认创建工单').click()
  await expect(dialog).toHaveAccessibleName('工单详情')
  await amounts(dialog, ['960.00', '960.00', '0.00', '0.00'])
  await button(dialog, '关闭详情').click()
  await page.reload()
  await expect(page.locator('.version-note')).toContainText('已提交 v2')
  await expect(page.locator('.ticket-link')).toContainText('¥960.00')
  await expect(page.locator('.draft-chip')).toHaveCount(0)
  expect(demo.row('SELECT count(*) AS n FROM tickets').n).toBe(1)
  await noOverflow(page)
})

test('T17 编辑缺资料的草稿时遇到冲突，可直接取回另一窗口保存的版本', async ({ page, demo, request }) => {
  const dialog = page.getByRole('dialog')
  await button(await send(page, question), '预览草稿').click()
  await expect(button(dialog, '确认创建工单')).toBeDisabled()
  await button(dialog, '修改草稿').click()
  const price = dialog.getByLabel('每晚含税房价')
  await price.fill('475')
  const api = demo.origin + '/api/v1'
  const user = await request.post(api + '/demo/login', { data: { profile: 'employee' } })
  const other = await request.patch(api + '/drafts/' + demo.row('SELECT id FROM drafts').id, {
    headers: { Authorization: 'Bearer ' + (await user.json()).access_token },
    data: { version: 1, patch: { hotel_rate_cny: '480.00' } },
  })
  expect(other.status()).toBe(200)
  const save = page.waitForResponse(r => r.request().method() === 'PATCH')
  await button(dialog, '保存并重新计算').click()
  expect((await save).status()).toBe(409)
  await expect(dialog.getByRole('alert')).toContainText('内容已更新')
  await expect(price).toHaveValue('475')
  await button(dialog, '放弃本次修改，重新预览').click({timeout: 3500})
  await expect(dialog).toHaveAccessibleName('草稿预览')
  await expect(dialog).toContainText('版本 2')
  await amounts(dialog, ['1,820.00', '960.00', '0.00', '860.00'])
  await expect(button(dialog, '确认创建工单')).toBeDisabled()
  expect(demo.row('SELECT count(*) AS n FROM draft_versions').n).toBe(2)
  expect(demo.row('SELECT count(*) AS n FROM tickets').n).toBe(0)
})

test('T28 真实提交已落库但响应丢失，再点确认复用同一幂等键和原号', async ({ page, demo }) => {
  const dialog = page.getByRole('dialog')
  await button(await send(page, complete), '预览草稿').click()
  const requests: { body: string | null; key: string; status: number }[] = []
  await page.route('**/api/v1/drafts/*/confirm', async route => {
    const response = await route.fetch()
    const req = route.request()
    requests.push({ body: req.postData(), key: req.headers()['idempotency-key'], status: response.status() })
    if (requests.length === 1) await route.abort('failed')
    else await route.fulfill({ response })
  })
  await button(dialog, '确认创建工单').click()
  await expect(dialog.getByRole('alert')).toContainText('无法连接')
  const first = demo.row('SELECT id FROM tickets').id
  expect(first).toBeTruthy()
  await button(dialog, '确认创建工单').click()
  await expect(dialog).toHaveAccessibleName('工单详情')
  await expect(dialog).toContainText(String(first))
  expect(requests[0].key).toBeTruthy()
  expect(requests[0].status).toBe(201)
  expect(requests.slice(1)).toEqual([{ ...requests[0], status: 200 }])
  expect(demo.row('SELECT count(*) AS n FROM tickets').n).toBe(1)
  expect(demo.row('SELECT count(*) AS n FROM confirmation_keys').n).toBe(1)
})

test('T20/T24 点击停止后保留已确认字段，冻结原预览直到重新计算', async ({ page, demo }) => {
  await send(page, '下周一从长沙到上海出差3天，做项目验收，预算1800元。')
  const original = demo.row('SELECT * FROM draft_versions')
  expect(original.route).toBe('standard')
  const input = page.getByRole('textbox', { name: '输入差旅问题' })
  const stopped = page.waitForResponse(r => r.url().endsWith('/cancel'))
  await demo.holdRuns()
  try {
    await input.fill('预算改为1000元。')
    await button(page, '发送消息').click()
    await button(page, '停止生成').click()
    const response = await stopped
    expect(response.status()).toBe(200)
    expect((await response.json()).status).toBe('cancelled')
    await expect(input).toBeEnabled()
  } finally {
    await demo.releaseRuns()
  }
  await expect(page.locator('.draft-chip')).toContainText('上次执行未完成')
  expect(demo.row('SELECT needs_recheck FROM drafts').needs_recheck).toBe(1)
  expect(demo.row('SELECT * FROM draft_versions')).toEqual(original)
  expect(demo.row("SELECT count(*) AS n FROM runs WHERE status='cancelled'").n).toBe(1)
  expect(demo.row("SELECT count(*) AS n FROM run_events WHERE event='done'").n).toBe(2)
  const reply = await send(page, '帮我提交。')
  await expect(reply).toContainText('重新计算')
  await button(reply, '预览草稿').click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('¥1,800.00 至 ¥1,800.00')
  await expect(button(dialog, '确认创建工单')).toHaveCount(0)
  await button(dialog, '重新计算').click()
  await expect(dialog).toContainText('版本 2')
  await expect(button(dialog, '确认创建工单')).toBeEnabled()
  expect(demo.row('SELECT count(*) AS n FROM tickets').n).toBe(0)
})
