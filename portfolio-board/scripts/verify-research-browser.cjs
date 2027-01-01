const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright')

async function main() {
  const base = process.argv[2] || 'http://127.0.0.1:5175/'
  const reports = path.resolve(__dirname, '../../reports')
  const browser = await chromium.launch({ channel: 'msedge', headless: true })
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } })
  const page = await context.newPage()
  const errors = [], writes = []
  page.on('pageerror', e => errors.push(e.message))
  page.on('request', r => { if (!['GET', 'HEAD'].includes(r.method())) writes.push(r.url()) })
  let count = 0
  const check = async (name, fn) => { await fn(); count++; console.log(`PASS ${name}`) }
  const noOverflow = async () => assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
  try {
    const response = await context.request.get(new URL('data/research.json', base).href)
    assert.equal(response.status(), 200, 'Published research report must be available')
    const actual = await response.json()
    await check('real independent families load with honest pending outcomes', async () => {
      await page.goto(base + '#/lab/research')
      await page.getByRole('heading', { name: '因子研究实验室' }).waitFor()
      await page.getByRole('button', { name: `查看研究 ${actual.programs[0].id}`, exact: true }).waitFor()
      assert.equal(await page.getByRole('button', { name: /^查看研究 / }).count(), actual.programs.length)
      await noOverflow()
      await page.screenshot({ path: path.join(reports, 'research-real-desktop.png'), fullPage: true })
    })
    await check('read-only review displays pending evidence, exports source bindings and fits mobile', async () => {
      await page.getByRole('button', { name: '研究复核', exact: true }).click()
      await page.getByRole('heading', { name: '证据与压力检查', exact: true }).waitFor()
      await page.getByRole('heading', { name: '结果出来了多少', exact: true }).waitFor()
      assert.match(await page.getByLabel('研究复核', { exact: true }).innerText(), /缺价不补零/)
      const ready = page.waitForEvent('download')
      await page.getByRole('button', { name: '下载研究复核记录', exact: true }).click()
      const record = JSON.parse(fs.readFileSync(await (await ready).path(), 'utf8'))
      assert.equal(record.definition_hash, actual.programs[0].definition_hash)
      assert.equal(record.engine_version, actual.engine_version)
      assert.equal(record.policy_hash, actual.policy_hash)
      assert.equal(record.summary.paired, actual.research_review.programs[0].summary.paired)
      assert.match(record.evidence_hash, /^[a-f0-9]{64}$/)
      for (const width of [1440, 768, 390, 320]) {
        await page.setViewportSize({ width, height: 1000 })
        await noOverflow()
        await page.screenshot({ path: path.join(reports, `research-review-live-${width}.png`), fullPage: true })
      }
      await page.setViewportSize({ width: 1440, height: 1000 })
      await page.getByRole('button', { name: '前瞻跟踪', exact: true }).click()
    })
    await check('market/status/search filters and empty result recover', async () => {
      await page.getByLabel('研究市场', { exact: true }).selectOption('HK')
      assert.equal(await page.getByRole('button', { name: /^查看研究 / }).count(), actual.programs.filter(p => p.market === 'HK').length)
      await page.getByLabel('搜索研究').fill('does-not-exist')
      await page.getByText('当前条件下没有研究实验。').waitFor()
      await page.getByLabel('搜索研究').fill('')
      await page.getByLabel('研究市场', { exact: true }).selectOption('ALL')
      await page.getByLabel('研究状态', { exact: true }).selectOption('paused')
      await page.getByText('当前条件下没有研究实验。').waitFor()
      await page.getByLabel('研究状态', { exact: true }).selectOption('ALL')
    })
    await check('historical folds stay separate and charts render real data', async () => {
      await page.getByRole('button', { name: '历史诊断', exact: true }).click()
      await page.getByRole('heading', { name: '按时间分段的测试折' }).waitFor()
      await page.locator('.recharts-rectangle').first().waitFor()
      assert.ok(await page.locator('.recharts-rectangle').count() > 0)
      await page.getByText(/不计入前瞻成绩/).first().waitFor()
      await page.screenshot({ path: path.join(reports, 'research-history-desktop.png'), fullPage: true })
    })
    await check('fixed universe and feature registry are inspectable', async () => {
      await page.getByRole('button', { name: '数据与股票池', exact: true }).click()
      await page.getByRole('heading', { name: /美股固定研究池/ }).waitFor()
      const members = actual.universes.reduce((n, u) => n + u.members.length, 0)
      assert.equal(await page.locator('main a[href*="/stock/"]').count(), members)
      await page.getByRole('button', { name: '因子库', exact: true }).click()
      await page.getByRole('heading', { name: '可研究因子与对照因子' }).waitFor()
      assert.match(await page.locator('main').innerText(), /原有乖离趋势/)
    })
    await check('proposal construction downloads exact typed JSON and persists locally', async () => {
      await page.getByRole('button', { name: '研究提案', exact: true }).click()
      await page.getByLabel('研究名称', { exact: true }).fill('量价交互研究')
      await page.getByLabel('研究假设', { exact: true }).fill('检验量能与日内修复的交互是否改善未来五日表现。')
      await page.getByLabel('依据是什么', { exact: true }).fill('观察已完成样本，尚未证明未来有效。')
      await page.getByLabel('什么情况说明想法失败', { exact: true }).fill('固定关卡扣费改善不达标则失败，不删除亏损期。')
      await page.getByLabel('数据与执行有什么限制', { exact: true }).fill('只有量价数据，不包含新闻和财报。')
      await page.getByLabel('组合方式').selectOption('product')
      await page.getByRole('button', { name: '保存草稿', exact: true }).click()
      const ready = page.waitForEvent('download')
      await page.getByRole('button', { name: '导出提案', exact: true }).click()
      const file = await (await ready).path()
      const proposal = JSON.parse(fs.readFileSync(file, 'utf8'))
      assert.equal(proposal.expression.op, 'product')
      assert.equal(proposal.name, '量价交互研究')
      assert.equal(proposal.parent_id, null)
      assert.equal(proposal.research_card.version, 1)
      await page.reload()
      await page.getByRole('button', { name: '研究提案', exact: true }).click()
      assert.match(await page.getByLabel('提案 JSON', { exact: true }).inputValue(), /量价交互研究/)
    })
    await check('unsafe proposal JSON is blocked and valid import recovers', async () => {
      await page.getByLabel('提案 JSON', { exact: true }).fill('{"expression":{"op":"eval","code":"alert(1)"}}')
      assert.ok(await page.getByRole('button', { name: '导出提案', exact: true }).isDisabled())
      const p = actual.programs[0]
      const proposal = Object.fromEntries(['name','market','op_type','hypothesis','change','expected','expression','filters'].map(k => [k, p[k]]))
      await page.getByLabel('导入提案文件').setInputFiles({ name: 'proposal.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(proposal)) })
      await page.getByText('已导入本机草稿，尚未启动实验').waitFor()
      assert.ok(await page.getByRole('button', { name: '导出提案', exact: true }).isDisabled())
      await page.getByLabel('依据是什么', { exact: true }).fill('Imported legacy hypothesis; no fabricated data.')
      await page.getByLabel('什么情况说明想法失败', { exact: true }).fill('Use fixed original checkpoints.')
      await page.getByLabel('数据与执行有什么限制', { exact: true }).fill('OHLCV only.')
      assert.ok(await page.getByRole('button', { name: '导出提案', exact: true }).isEnabled())
    })
    const fixture = structuredClone(actual)
    delete fixture.research_review
    const modelProposal = Object.fromEntries(['name', 'market', 'op_type', 'hypothesis', 'change', 'expected', 'expression', 'filters'].map(k => [k, actual.programs[0][k]]))
    modelProposal.parent_id = actual.programs[0].id
    modelProposal.name = '模型测试提案'
    fixture.model_research = { provider: 'DeepSeek', model: 'deepseek-flash', connection: 'verified',
      checked_at: actual.generated_at, max_calls: 6, min_cohorts: 20, mode: 'owner_review', calls: [{
        id: 'model-fixture', at: actual.generated_at, parent_id: actual.programs[0].id, status: 'completed',
        rejected_count: 1, usage: { input_tokens: 10, output_tokens: 20 },
        proposals: [{ proposal: modelProposal, started_program_id: null }],
      }] }
    const program = fixture.programs[0]
    program.status = 'review'
    program.metrics = { due: 40, paired: 40, coverage: 1, signal_rate: 1, independent: 8, mean_delta_pp: 1.2,
      lower_delta_pp: .2, mean_return_pct: 3, mean_excess_pp: 2, stress_excess_pp: 1.7, worst_period_pct: -4,
      rank_ic: .12, pearson_ic: .1, novelty: .4 }
    program.assessments = [{ checkpoint: 40, hash: 'fixture-evidence', metrics: program.metrics, gates: { novelty: true, improvement: true } }]
    fixture.observations = Array.from({ length: 8 }, (_, i) => ({ trial_id: program.id, entry_date: 20260901 + i,
      exit_date: 20260908 + i, due: true, rank_ic: .1, pearson_ic: .1, benchmark_pct: .5,
      branch: { count: 10, complete: true, return_pct: i % 3 ? 3 : -1, holdings: [] },
      parent: { complete: true, return_pct: 1 }, pool: { complete: true, return_pct: 1 } }))
    let mode = 'fixture'
    await page.route('**/data/research.json', route => mode === 'error' ? route.fulfill({ status: 503, body: 'unavailable' })
      : route.fulfill({ json: mode === 'malformed' ? { schema_version: 1 } : fixture }))
    await check('review gate, future chart and pinned owner request work without writes', async () => {
      await page.reload()
      await page.getByRole('button', { name: '下载审核申请', exact: true }).waitFor()
      await page.locator('.recharts-rectangle').first().waitFor()
      assert.ok(await page.locator('.recharts-rectangle').count() > 0)
      const ready = page.waitForEvent('download')
      await page.getByRole('button', { name: '下载审核申请', exact: true }).click()
      const request = JSON.parse(fs.readFileSync(await (await ready).path(), 'utf8'))
      assert.equal(request.program_id, program.id)
      assert.equal(request.evidence_hash, 'fixture-evidence')
      await page.screenshot({ path: path.join(reports, 'research-review-desktop.png'), fullPage: true })
    })
    await check('model proposals stay pending, export exact inputs and display recoverable connection failure', async () => {
      await page.getByRole('button', { name: '研究提案', exact: true }).click()
      await page.getByRole('heading', { name: 'DeepSeek Flash 研究提案', exact: true }).waitFor()
      await page.getByText('格式校验通过 · 收益未经验证 · 待人工审核').waitFor()
      const ready = page.waitForEvent('download')
      await page.getByRole('button', { name: '下载模型提案', exact: true }).click()
      assert.deepEqual(JSON.parse(fs.readFileSync(await (await ready).path(), 'utf8')), modelProposal)
      await page.setViewportSize({ width: 320, height: 900 })
      await noOverflow()
      await page.screenshot({ path: path.join(reports, 'deepseek-proposals-mobile-320.png'), fullPage: true })
      fixture.model_research.connection = 'authentication_failed'
      await page.reload()
      await page.getByText(/^DeepSeek Flash 上次核验 · 认证失败 · \d{4}\/\d{2}\/\d{2} \d{2}:\d{2}$/).waitFor()
      await page.getByRole('button', { name: '下载审核申请', exact: true }).waitFor()
      fixture.model_research.connection = 'verified'
    })
    await check('legacy reports stay usable without fabricated review evidence', async () => {
      await page.getByRole('button', { name: '研究复核', exact: true }).click()
      await page.getByText('这份档案尚无研究复核记录，原跟踪成绩仍然保留。', { exact: true }).waitFor()
      assert.equal(await page.getByRole('button', { name: '下载研究复核记录', exact: true }).count(), 0)
      await page.getByRole('button', { name: '前瞻跟踪', exact: true }).click()
    })
    for (const width of [768, 390, 320]) await check(`responsive research views at ${width}px`, async () => {
      await page.setViewportSize({ width, height: 900 })
      await noOverflow()
      assert.ok((await page.getByLabel('搜索研究').boundingBox()).width >= 150)
      await page.screenshot({ path: path.join(reports, `research-mobile-${width}.png`), fullPage: true })
      for (const tab of ['研究提案', '数据与股票池', '因子库', '研究实验']) {
        await page.getByRole('button', { name: tab, exact: true }).click()
        await noOverflow()
      }
    })
    await check('HTTP and malformed report errors remain recoverable', async () => {
      mode = 'error'; await page.reload(); await page.getByRole('alert').waitFor()
      mode = 'fixture'; await page.getByRole('button', { name: '重试', exact: true }).click()
      await page.getByRole('button', { name: '下载审核申请', exact: true }).waitFor()
      mode = 'malformed'; await page.reload(); await page.getByText('因子研究数据不完整').waitFor()
      mode = 'fixture'; await page.getByRole('button', { name: '重试', exact: true }).click()
      await page.getByRole('button', { name: '下载审核申请', exact: true }).waitFor()
    })
    assert.deepEqual(errors, [])
    assert.deepEqual(writes, [])
    console.log(`${count} research browser checks passed; no uncaught errors or write requests.`)
  } finally { await browser.close() }
}
main().catch(error => { console.error(error); process.exitCode = 1 })
