import { amounts, button, expect, noOverflow, send, test } from './fixture'

const full = '2026年12月20日去深圳出差，当天入住，22日退房返回，住2晚每晚400元，只报住宿，事由是项目验收，普通票据齐全。'

test('T06/T07/T08/T26 区分合计和明细，核对上限、异地及分币', async ({page, demo}) => {
  const sum = await send(page,'深圳住宿两晚共1000元，只报住宿')
  await amounts(sum, ['1,000.00','0.00','0.00','1,000.00'])
  await expect(sum).toContainText('各晚')
  const actual = await send(page,'两晚分别400元和600元')
  await amounts(actual,['1,000.00','900.00','100.00','0.00'])
  await button(actual,'查看逐晚公式').click()
  await expect(actual.locator('.formulas')).toContainText('min(600.00, 500.00)')
  await noOverflow(page)

  await button(page,'新建任务').click()
  const exact = await send(page,'深圳每晚500元住2晚，只核住宿')
  await amounts(exact, ['1,000.00','1,000.00','0.00','0.00'])
  await expect(exact).not.toContainText('负责人审批记录')
  await button(page,'新建任务').click()
  const another = await send(page,'武汉出差4天住3晚，每晚499.50元，只报酒店')
  await amounts(another, ['1,498.50','1,140.00','358.50','0.00'])
  await button(page,'新建任务').click()
  const split = await send(page,'深圳 2026年9月30日入住，10月2日退房，住宿合计1000.01元，按均价结算，只报住宿，项目验收，普通票据齐了。')
  await amounts(split, ['1,000.01','950.00','50.01','0.00'])
  await button(split,'查看逐晚公式').click()
  await expect(split.locator('.formulas p').first()).toContainText('min(500.01, 450.00)')
  await expect(split.locator('.formulas p').last()).toContainText('min(500.00, 500.00)')
  await noOverflow(page)
  expect(demo.row('SELECT count(*) AS n FROM tickets').n).toBe(0)
})

test.describe('隔离的冲突制度', () => {
  test.use({overlap:true})
  test('T18 同城同日两条冲突制度，展示双方依据并停止确认', async ({page,demo}) => {
    const question = await send(page, '深圳住宿上限是多少？')
    await expect(question).toContainText('冲突')
    await expect(question.locator('.citations button')).toHaveCount(2)
    for (const version of ['v2.0', 'v2.1']) {
      await expect(question.locator('.citations')).toContainText(version)
    }
    await expect(question.locator('.reply')).not.toContainText('500.00')
    const preflight = await send(page,full)
    await expect(preflight).toContainText('冲突')
    await button(preflight,'预览草稿').click()
    await expect(button(page.getByRole('dialog'),'确认创建工单')).toBeDisabled()
    expect(demo.row("SELECT count(*) AS n FROM runs WHERE status='conflict'").n).toBe(2)
    await noOverflow(page)
  })
})

test('T13 两次并发确认和一次重放只产生一个工单',async({page,demo})=>{
  const dialog=page.getByRole('dialog')
  await button(await send(page,full),'预览草稿').click()
  const codes:number[]=[]
  const identifiers:string[]=[]
  await page.route('**/api/v1/drafts/*/confirm', async route=>{
    const results=await Promise.all([route.fetch(),route.fetch()])
    results.push(await route.fetch())
    for (const response of results){
      codes.push(response.status())
      identifiers.push((await response.json()).ticket_id)
    }
    await route.fulfill({response:results[0]})
  })
  await button(dialog,'确认创建工单').click()
  await expect(dialog).toHaveAccessibleName('工单详情')
  expect(codes.slice(0,2).sort()).toEqual([200,201])
  expect(codes[2]).toBe(200)
  expect(new Set(identifiers).size).toBe(1)
  expect(identifiers[0]).toMatch(/^EC-[0-9A-F]{12}$/)
  expect(demo.row('SELECT count(*) AS n FROM tickets').n).toBe(1)
  expect(demo.row('SELECT count(*) AS n FROM confirmation_keys').n).toBe(1)
  await noOverflow(page)
})

test('T19/T30 预览后制度停用，拒绝确认，重算时无适用依据',async({page,demo,request})=>{
  const dialog=page.getByRole('dialog')
  await button(await send(page,full),'预览草稿').click()
  const api=demo.origin+'/api/v1'
  const admin=await request.post(api+'/demo/login',{data:{profile:'knowledge_admin'}})
  const headers={Authorization:'Bearer '+(await admin.json()).access_token}
  const active=demo.row("SELECT id FROM documents WHERE document_id='TRAVEL' AND version='v2.1'").id
  const result=await request.post(api+'/documents/'+active+'/deactivate',{headers})
  expect(result.status()).toBe(200)
  const stale=page.waitForResponse(response=>response.url().endsWith('/confirm'))
  await button(dialog,'确认创建工单').click()
  expect((await (await stale).json()).code).toBe('POLICY_CHANGED')
  await expect(dialog).toContainText('需要重新核对')
  await button(dialog,'重新计算').click()
  await expect(button(dialog,'确认创建工单')).toBeDisabled()
  expect(demo.row('SELECT count(*) AS n FROM tickets').n).toBe(0)
  expect(demo.row('SELECT count(*) AS n FROM draft_versions').n).toBe(2)
  await noOverflow(page)
})
