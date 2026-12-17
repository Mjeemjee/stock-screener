const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const ts = require('typescript')

require.extensions['.ts'] = (mod, filename) => mod._compile(ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS },
}).outputText, filename)
const { computeRerankAttribution, simulateSmallCapital, compareCapitalTiers, explainOversold, cashComparison } = require('./attribution.ts')
delete require.extensions['.ts']

const filter = { strategyId: 'test', market: 'US', horizon: 5 }
const trial = { ...filter, capitalHkd: 10000, topN: 10 }
const near = (actual, expected) => {
  assert.equal(typeof actual, 'number')
  assert.ok(Math.abs(actual - expected) < 1e-9, `Expected ${expected}, got ${actual}`)
}
const holding = (code, net = 0, entry = 100, exit = 110) => ({
  code, status: 'matured', return_pct: net, entry_price: entry, exit_price: exit,
})
const basket = holdings => ({
  count: holdings.length, known_count: holdings.length, complete: true,
  holdings, return_pct: holdings.reduce((sum, h) => sum + h.return_pct, 0) / holdings.length,
})
function row(id, selected, original = selected, overrides = {}) {
  return {
    snapshot_id: id, strategy_id: 'test', strategy_name: 'Test', market: 'US', horizon: 5,
    prospective: true, strategy_version: 'v1', entry_date: 20261102, exit_date: 20261109,
    scheduled_entry_date: 20261102, scheduled_exit_date: 20261109,
    baskets: { selected: basket(selected), original: basket(original) }, benchmark_pct: 0, ...overrides,
  }
}
const dataset = rows => ({
  evaluations: rows,
  archives: rows.map((r, i) => ({ id: r.snapshot_id, strategy_version: r.strategy_version,
    provenance: 'prospective', frozen_at: `2026-10-${String(26 + i).padStart(2, '0')}T20:00:00Z` })),
})
const A = holding('US.A', 12)
const B = holding('US.B', -6)
const C = holding('US.C', -9)
const D = holding('US.D', 6)
const ten = Array.from({ length: 10 }, (_, i) => holding(`US.TEST${i}`))

test('oversold contributions keep the first list, include windfalls and never merge versions', () => {
  const rule = { strategy_id: 'oversold_watch' }
  const later = { entry_date: 20261103, exit_date: 20261110, scheduled_entry_date: 20261103, scheduled_exit_date: 20261110 }
  const data = dataset([row('first', [A,B], [A,B], rule), row('duplicate', [C], [C], rule),
    row('next', [A,D], [A,D], { ...rule, ...later }),
    row('new', [B], [B], { ...rule, ...later, strategy_version:'v2', benchmark_pct:null })])
  const report = explainOversold(data, 'US', 5)
  assert.equal(report.version, 'v1')
  assert.equal(report.stats.complete, 2)
  assert.equal(report.separate.complete, 1)
  near(report.stats.net, 6)
  assert.deepEqual(report.best, { code:'US.A', count:2, points:6 })
  near(report.cash, 0)
  assert.equal(explainOversold(data, 'US', 20), null)
  data.evaluations[0].baskets.selected.holdings[0] = { ...A, return_pct:100 }
  assert.equal(explainOversold(data, 'US', 5), null)
})

test('merger comparison requires a held share and every missing price explained, keeping the official data intact', () => {
  const missing = { ...holding('US.TECH',null,70,null), status:'missing_exit' }
  const sample = { ...basket([A,missing]), complete:false, known_count:1, return_pct:null }
  const result = cashComparison(sample, 20261102, 20261202, 15)
  near(result.net, (12 + 100*(73/70*0.9985/1.0015-1))/2)
  assert.equal(sample.return_pct, null)
  assert.equal(missing.exit_price, null)
  assert.equal(cashComparison(sample, 20261102, 20261201, 15), null)
  assert.equal(cashComparison(sample, 20261202, 20261209, 15), null)
  assert.equal(cashComparison({ ...sample, holdings:[missing,{ ...missing, code:'US.X' }] }, 20261102, 20261204, 15), null)
})

test('decomposes unequal-weight overlap and reconciles the cross-period paired mean', () => {
  const secondDates = { entry_date: 20261103, exit_date: 20261110, scheduled_entry_date: 20261103, scheduled_exit_date: 20261110 }
  const result = computeRerankAttribution(dataset([row('changed', [A, B], [A, C, D]),
    row('same', [A, C], [C, A], secondDates)]), filter)
  assert.equal(result.maturePeriods, 2)
  assert.equal(result.changedPeriods, 1)
  assert.equal(result.hasRerankDiff, true)
  near(result.addedPp, -1.5)
  near(result.droppedPp, 0.5)
  near(result.overlapPp, 1)
  near(result.totalPp, 0)
  assert.deepEqual(result.topPositive, [
    { group: 'dropped', entryDate: 20261102, code: 'US.C', netPct: -9, contributionPp: 3 },
    { group: 'overlap', entryDate: 20261102, code: 'US.A', netPct: 12, contributionPp: 2 },
  ])
  assert.deepEqual(result.topNegative.map(h => [h.code, h.contributionPp]), [['US.B', -3], ['US.D', -2]])
})

test('limits single-window gain and drag lists to three with stable ties', () => {
  const gains = ['D', 'C', 'B', 'A'].map(code => holding(`US.${code}`, 4))
  const losses = ['H', 'G', 'F', 'E'].map(code => holding(`US.${code}`, 4))
  const result = computeRerankAttribution(dataset([row('tie', gains, losses)]), filter)
  assert.deepEqual(result.topPositive.map(h => h.code), ['US.A', 'US.B', 'US.C'])
  assert.deepEqual(result.topNegative.map(h => h.code), ['US.E', 'US.F', 'US.G'])
})

test('earliest freeze precedes maturity checks and a later duplicate cannot replace it', () => {
  const early = row('early', [B], [A], { exit_date: null })
  const late = row('late', [D], [A])
  const data = dataset([early, late])
  data.evaluations.reverse()
  assert.equal(computeRerankAttribution(data, filter).maturePeriods, 0)
  assert.equal(simulateSmallCapital(data, trial).maturePeriods, 0)
  early.exit_date = early.scheduled_exit_date
  near(computeRerankAttribution(data, filter).totalPp, -18)
  assert.equal(simulateSmallCapital(data, trial).replayedPeriods, 1)
})

test('requires prospective row and archive, paired positions, and an actual exit', () => {
  const hidden = row('historical', [D], [A])
  const wrong = row('non-prospective', [D], [A], { prospective: false })
  const pending = row('pending', [D], [A], { exit_date: null })
  const pendingHolding = row('pending-holding', [D], [{ ...A, status: 'pending' }], {
    entry_date: 20261103, exit_date: 20261110, scheduled_entry_date: 20261103, scheduled_exit_date: 20261110,
  })
  const data = dataset([hidden, wrong, pending, pendingHolding])
  data.archives[0].provenance = 'historical_import'
  assert.equal(computeRerankAttribution(data, filter).totalPp, null)
})

test('ignores missing benchmark for a paired attribution and rejects duplicate holdings', () => {
  const good = row('good', [A], [B], { benchmark_pct: null })
  const bad = row('duplicates', [A, A], [D], {
    entry_date: 20261103, exit_date: 20261110, scheduled_entry_date: 20261103, scheduled_exit_date: 20261110,
  })
  const result = computeRerankAttribution(dataset([good, bad]), filter)
  assert.equal(result.maturePeriods, 1)
  near(result.totalPp, 18)
})

test('separates versions, uses the latest matching group by default, and honors explicit selection', () => {
  const data = dataset([row('old', [A], [D]), row('new', [B], [A], { strategy_version: 'v2' }),
    row('other', [D], [A], { strategy_version: 'v3', horizon: 20 })])
  assert.equal(computeRerankAttribution(data, filter).version, 'v2')
  near(computeRerankAttribution(data, { ...filter, version: 'v1' }).totalPp, 6)
  assert.equal(simulateSmallCapital(data, { ...trial, version: 'v1' }).version, 'v1')
  assert.equal(simulateSmallCapital(data, { ...trial, version: 'unknown' }).replayedPeriods, 0)
})

test('identical baskets in different orders have no rerank difference', () => {
  const result = computeRerankAttribution(dataset([row('same', [A, B], [B, A])]), filter)
  assert.equal(result.hasRerankDiff, false)
  assert.equal(result.changedPeriods, 0)
  assert.equal(result.totalPp, 0)
  assert.deepEqual(result.topPositive, [])
  assert.deepEqual(result.topNegative, [])
})

for (const [capitalHkd, topN, shares, feePerPosition] of [
  [10000, 3, 4, 4.02], [10000, 5, 2, 4.02], [10000, 10, 1, 4.00],
  [20000, 3, 8, 4.05], [20000, 5, 5, 4.04], [20000, 10, 2, 4.02],
  [30000, 3, 12, 4.10], [30000, 5, 7, 4.05], [30000, 10, 3, 4.02],
  [100000, 3, 42, 4.35], [100000, 5, 25, 4.21], [100000, 10, 12, 4.10],
  [300000, 3, 128, 5.05], [300000, 5, 76, 4.62], [300000, 10, 38, 4.30],
]) {
  test(`HKD ${capitalHkd} Top ${topN}: whole shares, deployment, minimum and total fees`, () => {
    const result = simulateSmallCapital(dataset([row('ten', ten)]), { ...filter, capitalHkd, topN })
    const scale = topN * 780 / capitalHkd
    assert.equal(result.buyablePct, 100)
    assert.equal(result.fullyBoughtPeriods, 1)
    near(result.deploymentPct, shares * 100 * scale)
    near(result.fixedFeeDragPp, 3.98 * scale)
    near(result.totalFeeDragPp, feePerPosition * scale)
    near(result.grossReturnPct, shares * 10 * scale)
    near(result.netReturnPct, (shares * 10 - feePerPosition) * scale)
  })
}

test('five fully bought tiers dilute fixed and total fees while matching single-tier replays exactly', () => {
  const data = dataset([row('ten', ten)])
  const tiers = compareCapitalTiers(data, { ...filter, topN: 10 })
  assert.deepEqual(tiers.map(t => t.capitalHkd), [10000, 20000, 30000, 100000, 300000])
  tiers.forEach(({ capitalHkd, ...metrics }, i) => {
    assert.deepEqual(metrics, simulateSmallCapital(data, { ...trial, capitalHkd }))
    if (i) {
      assert.ok(metrics.fixedFeeDragPp < tiers[i - 1].fixedFeeDragPp)
      assert.ok(metrics.totalFeeDragPp < tiers[i - 1].totalFeeDragPp)
    }
  })
})

test('five Hong Kong tiers dilute the minimum fee without inventing whole-lot fills', () => {
  const data = dataset([row('hk', [holding('HK.00005')], undefined, { market: 'HK' })])
  const tiers = compareCapitalTiers(data, { ...filter, market: 'HK', topN: 10 })
  tiers.forEach((tier, i) => {
    near(tier.fixedFeeLowerBoundPp, [3.6, 1.8, 1.2, 0.36, 0.12][i])
    assert.equal(tier.buyablePct, null)
    assert.equal(tier.netReturnPct, null)
  })
})

test('higher tiers can unlock whole shares and incur fees for previously idle cash', () => {
  const data = dataset([row('expensive', [holding('US.A', 0, 2000, 2000)])])
  const tiers = compareCapitalTiers(data, { ...filter, topN: 10 })
  assert.deepEqual(tiers.map(t => t.buyablePct), [0, 0, 0, 0, 10])
  assert.equal(tiers[3].netReturnPct, 0)
  assert.ok(tiers[4].totalFeeDragPp > 0)
  near(tiers[4].netReturnPct, -tiers[4].totalFeeDragPp)
})

test('Top 3 and Top 5 use their own Hong Kong fee floors at high capital', () => {
  for (const topN of [3, 5]) {
    const tiers = compareCapitalTiers(null, { ...filter, market: 'HK', topN })
    near(tiers[3].fixedFeeLowerBoundPp, 0.036 * topN)
    near(tiers[4].fixedFeeLowerBoundPp, 0.012 * topN)
    assert.ok(tiers.every(tier => tier.replayedPeriods === 0))
  }
})

test('five-tier comparison keeps the final Top N cut before testing affordability', () => {
  const data = dataset([row('ranking', [A, B, C, { ...D, exit_price: null }])])
  const three = compareCapitalTiers(data, { ...filter, topN: 3 })
  const five = compareCapitalTiers(data, { ...filter, topN: 5 })
  assert.ok(three.every(t => t.buyablePct === 100 && t.replayedPeriods === 1))
  assert.ok(five.every(t => t.buyablePct === null && t.replayedPeriods === 0))
})

test('comparison respects version, horizon and missing prices at every tier', () => {
  const data = dataset([row('ten', ten)])
  for (const override of [{ version: 'other' }, { horizon: 20 }]) {
    const tiers = compareCapitalTiers(data, { ...filter, ...override, topN: 3 })
    assert.ok(tiers.every(t => t.maturePeriods === 0 && t.totalFeeDragPp === null))
  }
  const missing = dataset([row('missing', [{ ...A, entry_price: null }])])
  assert.ok(compareCapitalTiers(missing, trial).every(t => t.maturePeriods === 1 && t.netReturnPct === null))
})

test('buy fee fits inside each ticket budget and skipped slots stay in cash', () => {
  const positions = [holding('US.FITS', 0, 126.21, 130), holding('US.TOO_HIGH', 0, 126.22, 130),
    { code: 'US.CASH', status: 'no_trade', return_pct: 0 }]
  const result = simulateSmallCapital(dataset([row('edge', positions)]), trial)
  assert.equal(result.replayedPeriods, 1)
  assert.equal(result.fullyBoughtPeriods, 0)
  near(result.buyablePct, 10)
  near(result.deploymentPct, 126.21 * 780 / 10000)
  near(result.fixedFeeDragPp, 3.98 * 780 / 10000)
})

test('above the minimum, commission and platform fees increase with whole shares', () => {
  const result = simulateSmallCapital(dataset([row('large', [holding('US.CHEAP', 0, 3, 4)])]),
    { ...filter, capitalHkd: 30000, topN: 3 })
  near(result.grossReturnPct, 425 * 780 / 30000)
  near(result.fixedFeeDragPp, 3.98 * 780 / 30000)
  near(result.totalFeeDragPp, 11.10 * 780 / 30000)
})

test('replays the final ranking in order and excludes missing proxy prices', () => {
  const missing = [...ten]
  missing[4] = { ...missing[4], exit_price: undefined }
  const data = dataset([row('missing', missing, ten)])
  assert.equal(simulateSmallCapital(data, { ...trial, topN: 3 }).replayedPeriods, 1)
  const full = simulateSmallCapital(data, trial)
  assert.equal(full.maturePeriods, 1)
  assert.equal(full.replayedPeriods, 0)
  assert.equal(full.netReturnPct, null)
})

test('Hong Kong exposes only a fixed fee lower bound conditional on filling all target slots', () => {
  const result = simulateSmallCapital(dataset([row('hk', [holding('HK.00005')], undefined, { market: 'HK' })]),
    { ...trial, market: 'HK', capitalHkd: 20000, topN: 5 })
  assert.equal(result.lotSizeUnavailable, true)
  assert.equal(result.maturePeriods, 1)
  near(result.fixedFeeLowerBoundPp, 0.90)
  for (const key of ['buyablePct', 'fullyBoughtPeriods', 'deploymentPct', 'fixedFeeDragPp',
    'totalFeeDragPp', 'grossReturnPct', 'netReturnPct']) assert.equal(result[key], null)
})

test('empty inputs return null metrics and empty details without NaN', () => {
  const data = dataset([])
  const result = computeRerankAttribution(data, filter)
  assert.equal(result.totalPp, null)
  assert.equal(result.hasRerankDiff, false)
  assert.deepEqual(result.topNegative, [])
  const replay = simulateSmallCapital(data, trial)
  assert.equal(replay.buyablePct, null)
  assert.equal(replay.netReturnPct, null)
  assert.equal(replay.replayedPeriods, 0)
  assert.ok(Object.values(replay).every(value => !Number.isNaN(value)))
  assert.deepEqual(simulateSmallCapital(null, trial), replay)
  assert.deepEqual(computeRerankAttribution(undefined, filter), result)
})

test('fully unaffordable mature baskets settle as cash with zero gain and zero fees', () => {
  const result = simulateSmallCapital(dataset([row('cash', [holding('US.EXPENSIVE', 10, 9999, 10000)])]), trial)
  assert.equal(result.replayedPeriods, 1)
  for (const key of ['buyablePct', 'fullyBoughtPeriods', 'deploymentPct', 'fixedFeeDragPp',
    'totalFeeDragPp', 'grossReturnPct', 'netReturnPct']) assert.equal(result[key], 0)
})

const liveFixturePath = path.resolve(__dirname, '../../../tmp/live_audit_20261214/tracking.json')
const live = fs.existsSync(liveFixturePath) ? JSON.parse(fs.readFileSync(liveFixturePath, 'utf8')) : null
const version = '2334c207eb6b86dced174db76411a3f1f3a9fde3a62fe28a7e2f9eac93c6edd8'

test('production fixture reproduces M4 five- and twenty-day rerank attribution', { skip: !live && 'Local M4 production capture not available' }, () => {
  const momentum = { ...filter, strategyId: 'momentum_breakout', version }
  const five = computeRerankAttribution(live, momentum)
  assert.equal(five.maturePeriods, 19)
  assert.equal(five.changedPeriods, 17)
  assert.equal(five.addedPp.toFixed(2), '-1.16')
  assert.equal(five.droppedPp.toFixed(2), '0.40')
  assert.equal(five.totalPp.toFixed(2), '-0.76')
  assert.deepEqual(five.topNegative.map(h => h.code), ['US.BTE', 'US.OVV', 'US.CRL'])
  const twenty = computeRerankAttribution(live, { ...momentum, horizon: 20 })
  assert.equal(twenty.maturePeriods, 4)
  assert.equal(twenty.totalPp.toFixed(2), '-2.85')
})

test('production fixture reproduces M4 whole-share affordability and fee trends', { skip: !live && 'Local M4 production capture not available' }, () => {
  const oversold = { ...trial, strategyId: 'oversold_watch', version }
  const small = simulateSmallCapital(live, oversold)
  assert.equal(small.replayedPeriods, 28)
  assert.equal(small.fullyBoughtPeriods, 0)
  near(small.buyablePct, 178 / 280 * 100)
  assert.equal(small.deploymentPct.toFixed(2), '50.76')
  assert.equal(small.totalFeeDragPp.toFixed(2), '2.00')
  assert.equal(small.netReturnPct.toFixed(2), '-0.70')
  assert.ok(small.grossReturnPct > 0)
  const large = simulateSmallCapital(live, { ...oversold, capitalHkd: 30000, topN: 3 })
  assert.equal(large.fullyBoughtPeriods, 26)
  assert.equal(large.buyablePct.toFixed(2), '97.62')
  assert.equal(large.totalFeeDragPp.toFixed(2), '0.36')
  assert.equal(large.netReturnPct.toFixed(2), '2.91')
})
