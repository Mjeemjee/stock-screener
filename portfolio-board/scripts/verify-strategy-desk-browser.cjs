/* Usage: node verify-strategy-desk-browser.cjs <site root URL> */
const assert = require('node:assert/strict')
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright')

async function checkViewport(browser, width, library, snapshot) {
  const mobile = width <= 760
  const context = await browser.newContext({
    viewport: { width, height: 850 }, hasTouch: mobile, reducedMotion: 'reduce',
  })
  const page = await context.newPage()
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  try {
    await page.goto(library)
    const rows = page.locator('button[data-strategy]')
    await rows.first().waitFor()
    assert.equal(await rows.count(), snapshot.cards.length)
    if (mobile) {
      assert.equal(await page.locator('#cards').evaluate(node => node.scrollHeight === node.clientHeight), true)
      await page.locator('[data-strategy="nasdaq-monthly"]').click()
      await page.locator('#case-detail').waitFor()
      await page.goBack()
      await page.waitForFunction(() => document.activeElement.dataset.strategy === 'nasdaq-monthly')
      assert.equal(await page.locator('#case-detail').isVisible(), false)
      await page.goForward()
      await page.waitForFunction(() => document.activeElement.id === 'case-detail')
      assert.match(await page.locator('#case-detail h3').innerText(), /03086/)
      await page.getByRole('button', { name: '返回策略列表' }).click()
      await page.waitForFunction(() => document.activeElement.dataset.strategy === 'nasdaq-monthly')
      await page.locator('#strategy-filter-toggle').click()
    }
    await page.locator('#strategy-market').selectOption('hk')
    await page.locator('#strategy-search').fill('03086')
    assert.equal(await rows.count(), 1)
    const hkRow = page.locator('[data-strategy="nasdaq-monthly"]')
    await hkRow.focus()
    await page.keyboard.press('Enter')
    await page.locator('#case-detail').waitFor()
    const share = page.url()
    assert.equal(new URL(share).searchParams.get('case'), 'nasdaq-monthly')
    const fresh = await browser.newPage({ viewport: { width, height: 850 } })
    try {
      await fresh.goto(share)
      await fresh.locator('#case-detail').waitFor()
      assert.match(await fresh.locator('#case-detail h3').innerText(), /03086/)
    } finally { await fresh.close() }

    const ledger = page.locator('#case-detail a[href="#paper-03086"]')
    await ledger.click()
    await page.waitForFunction(() => document.activeElement.id === 'paper-03086')
    assert.equal(await page.locator('.masthead [aria-current]').getAttribute('href'), '#evidence-section')
    await page.goBack()
    if (mobile) await page.getByRole('button', { name: '返回策略列表' }).click()
    await page.waitForFunction(() => document.activeElement.dataset.strategy === 'nasdaq-monthly')
    await page.locator('.site-back').click()
    await page.getByRole('link', { name: '策略库', exact: true }).click()
    await page.waitForFunction(() => document.activeElement.dataset.strategy === 'nasdaq-monthly')
    assert.equal(await page.locator('#strategy-search').inputValue(), '03086')
    await page.locator('#strategy-search').fill('no matching case')
    await page.getByRole('button', { name: '清除所有筛选' }).click()
    assert.equal(await rows.count(), snapshot.cards.length)

    await page.locator('.masthead a[href="#factor-section"]').click()
    for (const [status, label] of [['clue','统计线索'], ['source_blocked','数据受限'], ['rejected','已筛退']]) {
      const wanted = snapshot.factor_research.items.filter(item => item.status === status).length
      await page.locator('#factor-overview [data-group="'+status+'"]').click()
      assert.equal(await page.locator('#factor-list details').count(), wanted)
      await page.locator('#factor-reset').click()
      await page.locator('#factor-search').fill(label)
      assert.equal(await page.locator('#factor-list details').count(), wanted)
      await page.locator('#factor-reset').click()
    }

    await page.locator('.masthead a[href="#results-section"]').click()
    for (const card of snapshot.cards) {
      await page.locator('[data-strategy="'+card.id+'"]').click()
      const values = await page.locator('#case-detail .money').allTextContents()
      assert.equal(values.length, card.results.length)
      card.results.forEach((result, index) => {
        if (result.net_hkd == null || card.status === 'unknown') assert.match(values[index], /待验收|无法评估/)
        else assert.equal(Number(values[index].replaceAll(',', '')), Math.round(result.net_hkd * 100) / 100)
      })
      if (mobile) await page.getByRole('button', { name: '返回策略列表' }).click()
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true)
    }
    assert.deepEqual(errors, [])
    console.log(width+'px passed: account amounts, filters, share URLs, account and screener round trips, keyboard focus, and factor groups')
  } finally { await context.close() }
}

async function main() {
  const library = new URL('research-progress/', process.argv[2] || 'http://127.0.0.1:5173/').href
  const browser = await chromium.launch({ channel: 'msedge', headless: true })
  try {
    const api = await browser.newContext()
    const response = await api.request.get(new URL('progress.json', library).href)
    assert.equal(response.status(), 200)
    const snapshot = await response.json()
    await api.close()
    for (const width of [320,390,820,1440]) await checkViewport(browser, width, library, snapshot)
  } finally { await browser.close() }
}
main().catch(error => { console.error(error); process.exitCode = 1 })
