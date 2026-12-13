const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const Module = require('node:module')
const ts = require('typescript')
const filename = path.join(__dirname, 'longResearch.ts')
const loaded = new Module(filename, module)
loaded._compile(ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS },
}).outputText, filename)
const { isLongReport, missingHoldingsOf, longHorizonCountdown } = loaded.exports
const actual = JSON.parse(fs.readFileSync(path.join(__dirname, '../../public/data/long_research.json'), 'utf8'))

test('real long-horizon report preserves pending forward results and separate retrospective diagnostics', () => {
  assert.ok(isLongReport(actual))
  assert.equal(actual.policy.horizon, 21)
  assert.equal(actual.policy.lookback, 251)
  assert.equal(actual.historical.kind, 'retrospective_replay_not_independent_oos')
})
test('malformed policy, basket, cohort, metric and historical data are rejected', () => {
  for (const v of [null, {}, { ...actual, policy: {} }, { ...actual, markets: [{}] },
    { ...actual, cohorts: [{}] }, { ...actual, historical: { summary: [{}] } },
    { ...actual, markets: [{ ...actual.markets[0], latest: {} }] },
    { ...actual, markets: [{ ...actual.markets[0], metrics: { stage: 'unknown' } }] }]) assert.equal(isLongReport(v), false)
})

const missing = (code, status = 'missing_exit') => ({ code, status, return_pct: null })
const cohort = (combined = [], momentum = [], liquidity = []) => ({
  due: true, baskets: { combined: { holdings: combined }, momentum: { holdings: momentum }, liquidity: { holdings: liquidity } },
})

test('a report without retrospective diagnostics is valid', () => {
  assert.ok(isLongReport({ ...actual, historical: null, cohorts: [] }))
})
test('rejects invalid or non-positive checkpoint targets', () => {
  for (const n of [0, -1, 0.5, '6', NaN, Infinity]) {
    assert.equal(isLongReport({ ...actual, policy: { ...actual.policy, checkpoints: [n] } }), false)
  }
})
test('rejects malformed holdings even when all basket totals are present', () => {
  const row = structuredClone(actual.markets.find(m => m.latest)?.latest ?? actual.cohorts[0])
  row.baskets.momentum.holdings = [{ code: 'US.TEST', status: 'missing_exit', return_pct: '0' }]
  assert.equal(isLongReport({ ...actual, cohorts: [row] }), false)
})
test('pending cohorts cannot contribute missing prices', () => {
  assert.deepEqual(missingHoldingsOf({ ...cohort([missing('US.A')]), due: false }), [])
})
test('deduplicates within and across baskets and sorts by code without changing input', () => {
  const a = missing('US.A', 'missing_entry'), b = missing('US.B')
  const row = cohort([b, a, b], [b], [a, b])
  const before = structuredClone(row)
  assert.deepEqual(missingHoldingsOf(row), [
    { code: 'US.A', baskets: ['combined', 'liquidity'] },
    { code: 'US.B', baskets: ['combined', 'momentum', 'liquidity'] },
  ])
  assert.deepEqual(row, before)
})
test('only control missing, ignores unrelated baskets, pending and no-trade holdings', () => {
  const row = cohort([missing('US.A', 'pending'), { code: 'US.B', status: 'no_trade', return_pct: 0 }], [missing('US.C')])
  row.baskets.extra = { holdings: [missing('US.X')] }
  assert.deepEqual(missingHoldingsOf(row), [{ code: 'US.C', baskets: ['momentum'] }])
})
test('first checkpoint uses paired, never total due', () => {
  assert.deepEqual(longHorizonCountdown({ due: 9, paired: 3 }, [6, 12, 24]),
    { nextCheckpoint: 6, remaining: 3, progressPct: 50 })
})
test('moves to the next target at a checkpoint and leaves its input unchanged', () => {
  const targets = Object.freeze([24, 6, 12, 6])
  assert.deepEqual(longHorizonCountdown({ paired: 6 }, targets), { nextCheckpoint: 12, remaining: 6, progressPct: 50 })
})
test('completed and exceeded targets stay at 100 percent', () => {
  for (const paired of [24, 25]) assert.deepEqual(longHorizonCountdown({ paired }, [6, 12, 24]),
    { nextCheckpoint: null, remaining: 0, progressPct: 100 })
})
test('empty checkpoints do not imply completion', () => {
  assert.deepEqual(longHorizonCountdown({ paired: 12 }, []), { nextCheckpoint: null, remaining: 0, progressPct: 0 })
})
test('invalid paired count does not leak invalid progress', () => {
  for (const paired of [-1, NaN, Infinity]) assert.deepEqual(longHorizonCountdown({ paired }, [6]),
    { nextCheckpoint: 6, remaining: 6, progressPct: 0 })
})
const live = path.resolve(__dirname, '../../../tmp/live_audit_20261214/long_research.json')
test('audit snapshot attributes TTMI and 00826 to the affected baskets', { skip: !fs.existsSync(live) }, () => {
  const report = JSON.parse(fs.readFileSync(live, 'utf8').replace(/^\uFEFF/, ''))
  assert.ok(isLongReport(report))
  const gaps = report.cohorts.flatMap(missingHoldingsOf)
  assert.deepEqual(gaps.find(h => h.code === 'US.TTMI')?.baskets, ['combined', 'momentum', 'liquidity'])
  assert.deepEqual(gaps.find(h => h.code === 'HK.00826')?.baskets, ['combined', 'liquidity'])
})
