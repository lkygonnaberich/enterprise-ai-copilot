import { amounts, button, capture, expect, noOverflow, question, send, test } from './fixture'

test('T23 小屏费用明细与表单无需横向滚动，切换屏宽保留现场', async ({ page, demo }, info) => {
  const mobile = info.project.name === 'mobile'
  const sizes = mobile ? [[320, 568], [375, 667], [390, 844]] : [[768, 1024], [1024, 768], [1440, 900]]
  await capture(page,'home')
  const reply = await send(page, question)
  await amounts(reply, ['2,160.00','1,000.00','300.00','860.00'])
  await expect(reply.locator('.reply')).toBeInViewport({ratio:0.95})
  await capture(page,'overview')
  await button(reply, '查看逐晚公式').click()
  async function checkWidths() {
    for (const [width, height] of sizes) {
      await page.setViewportSize({ width, height })
      await noOverflow(page)
      const longRows = await page.locator('.fee-scroll, .formulas, .draft-chip, .form-grid, .sheet-inner, .panel-actions')
        .evaluateAll(nodes => nodes.filter(n => n.scrollWidth > n.clientWidth + 1).map(n => n.className))
      expect(longRows, width + 'px').toEqual([])
    }
  }
  await checkWidths()
  await reply.locator('.fees').evaluate(el => el.scrollIntoView({block:'start'}))
  await capture(page,'fees')
  await button(reply, '预览草稿').click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toBeVisible()
  await checkWidths()
  await capture(page,'preview')
  await button(dialog, '修改草稿').click()
  await expect(dialog.getByLabel('目的地')).toBeVisible()
  await checkWidths()
  await capture(page,'edit')
  expect(demo.row('SELECT count(*) AS n FROM tickets').n).toBe(0)
})
