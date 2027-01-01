const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const ts = require('typescript')

require.extensions['.ts'] = (mod, filename) => mod._compile(ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS },
}).outputText, filename)

const { buildWatchlistRows, watchlistToCsv, summarizeStockHistory } = require('./stockInsights.ts')
const { csvCell } = require('./screener.ts')
const { parseWatchlist } = require('../hooks/useWatchlist.ts')

const watch = (code, name = code) => ({ code, name, added_at: '2026-12-01T00:00:00Z' })

test('parseWatchlist preserves valid US and HK rows in saved order', () => {
  const rows = [watch('HK.00700', '腾讯'), watch('US.BRK.B'), watch('US.BF-B')]
  assert.deepEqual(parseWatchlist(JSON.stringify(rows)), rows)
})

test('parseWatchlist keeps the first occurrence of an exact code', () => {
  const rows = [watch('US.APP', 'first'), watch('US.APP', 'second')]
  assert.deepEqual(parseWatchlist(JSON.stringify(rows)), rows.slice(0, 1))
})

test('parseWatchlist requires uppercase market prefixes and preserves ticker case', () => {
  const rows = [watch('US.app'), watch('US.APP'), watch('us.APP'), watch('hk.00001')]
  assert.deepEqual(parseWatchlist(JSON.stringify(rows)), rows.slice(0, 2))
})

test('parseWatchlist tolerates malformed JSON', () => {
  for (const raw of ['', '[', '{oops}', '[null,]']) assert.deepEqual(parseWatchlist(raw), [])
})

test('parseWatchlist discards non-array JSON', () => {
  for (const raw of ['null', '{}', '42', '"US.APP"']) assert.deepEqual(parseWatchlist(raw), [])
})

test('parseWatchlist rejects invalid codes', () => {
  const rows = ['SH.600000', 'US.', 'HK', ' APP', 'US.A/B', 'HK.<b>', 'US.A B', 'US.A_1'].map(code => watch(code))
  assert.deepEqual(parseWatchlist(JSON.stringify(rows)), [])
})

test('parseWatchlist ignores malformed rows without consuming the next valid code', () => {
  const row = watch('HK.00700')
  const rows = [null, 1, {}, { ...row, code: 7 }, { ...row, name: null }, { ...row, added_at: 1 }, row]
  assert.deepEqual(parseWatchlist(JSON.stringify(rows)), [row])
})

const hit = (code, fields) => ({ code, name: code, reason: 'fixture', ...fields })
const strategy = (id, hits, fields) => ({ meta: { id, name: id, status: 'watch', ...fields }, hits })
const scan = (...strategies) => ({ generated_at: '2026-12-12T06:37:21Z', strategies })
const track = (securities = {}, entries = []) => ({
  securities, archives: entries.map(([archive]) => archive), evaluations: entries.map(([, row]) => row),
})
const codes = rows => rows.map(row => row.code)
const stockCode = 'US.APP'
const hold = (return_pct, status = 'matured', code = stockCode) => ({ code, status, return_pct })
const entry = (id, frozen_at, holding, patch = {}, archivePatch = {}) => [
  { id, frozen_at, provenance: 'prospective', ...archivePatch },
  {
    snapshot_id: id, market: 'US', strategy_id: 'momentum', strategy_version: 'v1',
    horizon: 5, prospective: true, scheduled_entry_date: 20261123, entry_date: 20261123, exit_date: 20261130,
    baskets: { selected: { holdings: holding ? [holding] : [] } }, ...patch,
  },
]
const stats = (...entries) => summarizeStockHistory(stockCode, track({}, entries)).periods[0]
const near = (actual, expected) =>
  assert.ok(typeof actual === 'number' && Math.abs(actual - expected) < 1e-10, `${actual} ≈ ${expected}`)

test('watchlist combines the latest quote with tracking risk and value fields', () => {
  const tracking = track({ [stockCode]: hit(stockCode, {
    name: 'older', last_price: 10, last_seen: '2026-12-10T11:00:00Z', change_rate: 1,
    volatility_20d_pct: 20, drawdown_120d_pct: -9, median_turnover_20d: 123, risk_window_sessions: 90,
    pe_ttm_ratio: 11, pb_ratio: 1.2, dividend_ratio_ttm: 3,
  }) })
  const screener = scan(strategy('a', [hit(stockCode, { name: 'latest', last_price: 12, change_rate: -2 })]),
    strategy('b', [hit(stockCode, { pb_ratio: 1.1 })]))
  const [row] = buildWatchlistRows([watch(stockCode)], tracking, screener)
  assert.deepEqual([row.name, row.last_price, row.currency, row.change_rate], ['latest', 12, 'USD', -2])
  assert.deepEqual([row.volatility_20d_pct, row.drawdown_120d_pct, row.median_turnover_20d, row.risk_window_sessions], [20, -9, 123, 90])
  assert.deepEqual([row.pe_ttm_ratio, row.pb_ratio, row.dividend_ratio_ttm], [11, 1.1, 3])
  assert.deepEqual(row.strategies, [{ id: 'a', name: 'a' }, { id: 'b', name: 'b' }])
})

test('quote timestamps prevent a newer scan from replacing a newer tracked quote', () => {
  const tracking = track({ [stockCode]: hit(stockCode, { last_price: 14, quote_time: '2026-12-11T22:00:00Z' }) })
  const screener = scan(strategy('a', [hit(stockCode, { last_price: 12, quote_time: '2026-12-10T20:00:00Z', change_rate: -2 })]))
  const [row] = buildWatchlistRows([watch(stockCode)], tracking, screener)
  assert.deepEqual([row.last_price, row.change_rate], [14, null])
})

test('missing price can fall back to an older available quote with its own change', () => {
  const tracking = track({ [stockCode]: hit(stockCode, { last_price: 12, change_rate: -2 }) })
  const screener = scan(strategy('a', [hit(stockCode, { last_price: null, change_rate: 4 })]))
  const [row] = buildWatchlistRows([watch(stockCode)], tracking, screener)
  assert.deepEqual([row.last_price, row.change_rate], [12, -2])
})

test('latest completed risk session takes priority over scan order', () => {
  const tracking = track({ [stockCode]: hit(stockCode, { risk_as_of: '20261211', volatility_20d_pct: 12, drawdown_120d_pct: -8, risk_window_sessions: 120 }) })
  const screener = scan(strategy('a', [hit(stockCode, { risk_as_of: '2026-12-09', volatility_20d_pct: 30, drawdown_120d_pct: -7, risk_window_sessions: 90 })]))
  const [row] = buildWatchlistRows([watch(stockCode)], tracking, screener)
  assert.deepEqual([row.volatility_20d_pct, row.drawdown_120d_pct, row.risk_window_sessions], [12, -8, 120])
})

test('current badges deduplicate the same strategy and omit paused or unavailable runs', () => {
  const row = hit(stockCode, {})
  const result = scan(strategy('active', [row, row]), strategy('paused', [row], { status: 'paused' }),
    strategy('unavailable', [row], { execution_status: 'unavailable' }))
  assert.deepEqual(buildWatchlistRows([watch(stockCode)], null, result)[0].strategies.map(s => s.id), ['active'])
})

test('watchlist preserves custom names, saved codes and market currency without feeds', () => {
  const [us, hk] = buildWatchlistRows([watch('US.app', 'Saved'), watch('HK.00001')])
  assert.deepEqual([us.code, us.name, us.market, us.currency, us.last_price, us.strategies], ['US.app', 'Saved', 'US', 'USD', null, []])
  assert.deepEqual([hk.market, hk.currency], ['HK', 'HKD'])
  const [merged] = buildWatchlistRows([watch('US.app')], track({ [stockCode]: hit(stockCode, { last_price: 40 }) }))
  assert.deepEqual([merged.code, merged.last_price], ['US.app', 40])
})

test('market filters only include the selected market and preserve added order', () => {
  const items = [watch('US.B'), watch('HK.00002'), watch('US.A'), watch('HK.00001')]
  assert.deepEqual(codes(buildWatchlistRows(items)), codes(items))
  assert.deepEqual(codes(buildWatchlistRows(items, null, null, { market: 'US' })), ['US.B', 'US.A'])
  assert.deepEqual(codes(buildWatchlistRows(items, null, null, { market: 'HK' })), ['HK.00002', 'HK.00001'])
})

const sortItems = ['US.MISS', 'US.HIGH', 'US.ZERO', 'US.LOW', 'US.TIE', 'US.NAN'].map(code => watch(code))
const sortTrack = track(Object.fromEntries([
  ['US.HIGH', 42, -32, 7], ['US.ZERO', 0, 0, 0], ['US.LOW', 10, -8, 4],
  ['US.TIE', 10, -8, 4], ['US.NAN', NaN, Infinity, -Infinity],
].map(([code, volatility_20d_pct, drawdown_120d_pct, dividend_ratio_ttm]) =>
  [code, hit(code, { volatility_20d_pct, drawdown_120d_pct, dividend_ratio_ttm })])))

for (const [sort, expected] of [
  ['volatility_asc', ['US.ZERO', 'US.LOW', 'US.TIE', 'US.HIGH', 'US.MISS', 'US.NAN']],
  ['drawdown_desc', ['US.ZERO', 'US.LOW', 'US.TIE', 'US.HIGH', 'US.MISS', 'US.NAN']],
  ['dividend_desc', ['US.HIGH', 'US.LOW', 'US.TIE', 'US.ZERO', 'US.MISS', 'US.NAN']],
]) {
  test(`${sort} is deterministic, stable on ties and puts missing values last`, () => {
    const rows = buildWatchlistRows(sortItems, sortTrack, null, { sort })
    assert.deepEqual(codes(rows), expected)
    assert.deepEqual(codes(sortItems), ['US.MISS', 'US.HIGH', 'US.ZERO', 'US.LOW', 'US.TIE', 'US.NAN'])
  })
}

test('CSV emits a BOM, CRLF, escaped quotes, empty cells and numeric negatives', () => {
  const rows = buildWatchlistRows([watch('US.LOCAL', '名称, "引号"')], track({
    'US.LOCAL': { code: 'US.LOCAL', last_price: 10, change_rate: -3.75 },
  }))
  const csv = watchlistToCsv(rows)
  assert.equal(csv.codePointAt(0), 0xFEFF)
  assert.ok(csv.endsWith('\r\n'))
  assert.match(csv, /"US.LOCAL","名称, ""引号""","US","USD","10","-3.75","",""/)
})

test('CSV applies existing formula protection to all string cells', () => {
  const malicious = ['=SUM(1,2)', '+formula', '-formula', '@formula', ' \t\u0001=HYPERLINK("x")']
  for (const value of malicious) {
    const result = scan(strategy('a', [hit(stockCode, { name: value })], { name: value }))
    const rows = buildWatchlistRows([{ ...watch(stockCode), added_at: value }], null, result)
    const line = watchlistToCsv(rows).split('\r\n')[1]
    assert.equal(line.split(csvCell(value)).length, 4)
    assert.ok(csvCell(value).startsWith('"\''))
  }
})

test('US explicit total cap is preferred over circulating cap and has its own source', () => {
  const a = scan(strategy('a', [hit(stockCode, { circular_market_val: 15, pb_ratio: 4, fundamentals_source: 'Scan' })]))
  const t = track({ [stockCode]: hit(stockCode, { us_total_market_val: 20, pe_ttm_ratio: 7, fundamentals_source: 'Track', fundamentals_report_date: '2026-09-30' }) })
  const { fundamentals } = summarizeStockHistory('us.app', t, a)
  assert.deepEqual(fundamentals.marketCap, { value: 20, source: 'Track', reportDate: '2026-09-30', basis: 'us_total' })
  assert.equal(fundamentals.pe_ttm_ratio.source, 'Track')
  assert.equal(fundamentals.pb_ratio.source, 'Scan')
  assert.equal(fundamentals.pb_ratio.reportDate, null)
})

test('market cap reads legacy basis-tagged values without mislabeling float or missing', () => {
  const t = track({
    'US.TOTAL': hit('US.TOTAL', { market_cap_basis: 'us_total', circular_market_val: 20 }),
    'HK.00001': hit('HK.00001', { hk_market_val: 12, circular_market_val: 10 }),
    'HK.00002': hit('HK.00002', { market_cap_basis: 'hk_listed', circular_market_val: 30, fundamentals_source: 'HK Fundamentals' }),
  })
  assert.equal(summarizeStockHistory('US.TOTAL', t).fundamentals.marketCap.basis, 'us_total')
  assert.equal(summarizeStockHistory('HK.00001', t).fundamentals.marketCap.value, 12)
  assert.equal(summarizeStockHistory('HK.00001', t).fundamentals.marketCap.basis, 'hk_listed')
  assert.deepEqual(summarizeStockHistory('HK.00002', t).fundamentals.marketCap, {
    value: 30, basis: 'circulating', source: null, reportDate: null,
  })
  assert.equal(summarizeStockHistory('HK.00003', t).fundamentals.marketCap.value, null)
})

test('newer fundamental as-of date wins independently of quote observation and preserves zero', () => {
  const t = track({ [stockCode]: hit(stockCode, { dividend_ratio_ttm: 0, fundamentals_quote_date: '20261211', fundamentals_source: 'Current' }) })
  const a = scan(strategy('a', [hit(stockCode, { dividend_ratio_ttm: 5, fundamentals_quote_date: '2026-12-08', fundamentals_source: 'Old' })]))
  assert.deepEqual(summarizeStockHistory(stockCode, t, a).fundamentals.dividend_ratio_ttm, {
    value: 0, source: 'Current', reportDate: null,
  })
})

test('zero return matures but is excluded from the positive win count', () => {
  const a = entry('a', '2026-11-21T10:00:00Z', hold(0))
  const b = entry('b', '2026-11-21T11:00:00Z', hold(6), { strategy_id: 'lowvol' })
  const c = entry('c', '2026-11-21T11:00:00Z', hold(-3), { strategy_id: 'value' })
  const result = stats(a, b, c)
  assert.deepEqual([result.appearances, result.matured, result.meanNetReturnPct, result.worstNetReturnPct, result.bestNetReturnPct], [3, 3, 1, -3, 6])
  near(result.winRatePct, 100 / 3)
})

test('history scores only prospective archives and selected holdings', () => {
  const a = entry('a', '2026-11-21T10:00:00Z', hold(99), {}, { provenance: 'historical_import' })
  const b = entry('b', '2026-11-21T11:00:00Z', hold(99), { prospective: false })
  const c = entry('c', '2026-11-21T12:00:00Z', null, { baskets: { selected: { holdings: [] }, original: { holdings: [hold(99)] } } })
  const d = entry('d', '2026-11-21T13:00:00Z', hold(2), { strategy_id: 'other' })
  const data = track({}, [a, b, c, d])
  data.evaluations.push({ ...d[1], snapshot_id: 'unlinked', strategy_id: 'no-archive' })
  const { periods: [result] } = summarizeStockHistory(stockCode, data)
  assert.deepEqual([result.appearances, result.matured, result.meanNetReturnPct], [1, 1, 2])
})

test('dedup uses chronological earliest freeze across strategy versions even if still pending', () => {
  const first = entry('first', '2026-11-21T09:00:00-05:00', hold(null, 'pending'), { exit_date: null, entry_date: null })
  const later = entry('later', '2026-11-21T15:00:00Z', hold(70), { strategy_version: 'v2' })
  const result = stats(later, first)
  assert.deepEqual([result.appearances, result.matured, result.meanNetReturnPct], [1, 0, null])
  assert.deepEqual(stats(first, later), result)
})

test('dedup uses snapshot ID for a freeze-time tie and keeps different horizons', () => {
  const a = entry('a', '2026-11-21T09:00:00Z', hold(3))
  const b = entry('b', '2026-11-21T09:00:00Z', hold(-50))
  const c = entry('c', '2026-11-21T10:00:00Z', hold(12), { horizon: 20 })
  const d = entry('d', '2026-11-21T10:00:00Z', hold(100), { horizon: 60 })
  const { periods } = summarizeStockHistory(stockCode, track({}, [b, d, c, a]))
  assert.deepEqual(periods.map(row => [row.horizon, row.matured, row.meanNetReturnPct]), [[5, 1, 3], [20, 1, 12]])
})

test('a later freeze cannot add a stock absent from the earliest selected cohort', () => {
  const a = entry('a', '2026-11-21T09:00:00Z', hold(3, 'matured', 'US.OTHER'))
  const b = entry('b', '2026-11-21T10:00:00Z', hold(9))
  assert.equal(stats(b, a).appearances, 0)
})

test('missing prices, pending, no trade and invalid returns stay out of settlement statistics', () => {
  const entries = [
    ['a', 40, 'missing_entry'], ['b', 50, 'missing_exit'], ['c', 60, 'pending'], ['d', 0, 'no_trade'],
    ['e', Infinity, 'matured'], ['f', -4, 'matured'], ['g', 10, 'matured', null],
  ].map(([id, value, status, exit_date = 20261130]) => entry(id, '2026-11-21T09:00:00Z', hold(value, status), { strategy_id: id, exit_date }))
  const result = stats(...entries)
  assert.deepEqual([result.appearances, result.missingPrices, result.matured, result.winRatePct, result.meanNetReturnPct], [7, 3, 1, 0, -4])
})

test('empty settlement statistics use null for unavailable percent metrics', () => {
  const { periods } = summarizeStockHistory(stockCode)
  assert.deepEqual(periods.map(row => ({ ...row, horizon: null })), [5, 20].map(() => ({
    horizon: null, appearances: 0, matured: 0, missingPrices: 0,
    winRatePct: null, meanNetReturnPct: null, worstNetReturnPct: null, bestNetReturnPct: null,
  })))
})

// The fixed production capture is available on the M14 acceptance checkout.
// CI and clean clones still run every synthetic case without that local archive.
const fixture = path.resolve(__dirname, '../../../tmp/live_audit_20261214')
const fixturePaths = ['tracking.json', 'screener_results.json'].map(name => path.join(fixture, name))
const hasFixture = fixturePaths.every(file => fs.existsSync(file))
let production
function loadProduction() {
  return production ??= fixturePaths.map(file => JSON.parse(fs.readFileSync(file, 'utf8')))
}
const fixtureOptions = { skip: !hasFixture && 'Local M14 production capture not available' }

for (const [code, expected] of [
  ['US.APP', [[9, 9, 44.44444444444444, 16.678131333333333, -12.168652, 74.864888], [9, 9, 100, 56.717154444444446, 41.733948, 85.401878]]],
  ['US.BTE', [[2, 2, 0, -16.2783425, -18.194503, -14.362182], [2, 2, 0, -29.135572, -31.129165, -27.141979]]],
  ['HK.00939', [[13, 13, 46.15384615384615, 0.010713769230769275, -5.255978, 4.754389], [13, 10, 40, -1.4594459, -7.300195, 6.183786]]],
]) {
  test(`production capture settles ${code} at both horizons`, fixtureOptions, () => {
    const summary = summarizeStockHistory(code, ...loadProduction())
    summary.periods.forEach((row, i) => {
      const [appearances, matured, win, mean, worst, best] = expected[i]
      assert.deepEqual([row.appearances, row.matured, row.missingPrices], [appearances, matured, 0])
      near(row.winRatePct, win)
      near(row.meanNetReturnPct, mean)
      assert.deepEqual([row.worstNetReturnPct, row.bestNetReturnPct], [worst, best])
    })
    if (code === 'HK.00939') {
      assert.equal(summary.fundamentals.marketCap.basis, 'hk_listed')
      assert.equal(summary.fundamentals.pe_ttm_ratio.reportDate, '2026-09-30')
      assert.equal(summary.fundamentals.dividend_ratio_ttm.value, 4.208171)
    }
  })
}

test('production capture records due missing prices separately from settlements', fixtureOptions, () => {
  const summary = summarizeStockHistory('US.NWE', ...loadProduction())
  assert.deepEqual(summary.periods.map(p => p.missingPrices), [1, 2])
})

test('production-backed watchlist export keeps sort, trading currency and formula defense', fixtureOptions, () => {
  const [tracking, screener] = loadProduction()
  const rows = buildWatchlistRows([
    watch('US.BTE'), watch('US.APP'), watch('HK.00939'), watch('US.LOCAL-M14', ' \t@SUM(1,2)'),
  ], tracking, screener, { sort: 'drawdown_desc' })
  assert.deepEqual(codes(rows), ['HK.00939', 'US.APP', 'US.BTE', 'US.LOCAL-M14'])
  assert.deepEqual(rows.map(row => row.currency), ['HKD', 'USD', 'USD', 'USD'])
  const csv = watchlistToCsv(rows)
  assert.ok(csv.includes('"\' \t@SUM(1,2)"'))
  assert.ok(csv.includes('"-59.53"'))
  assert.ok(csv.split('\r\n')[1].startsWith('"HK.00939"'))
})


const opened = (...entries) => summarizeStockHistory(stockCode, track({}, entries)).windows[0]

test('count same-day cross-strategy picks only once without losing the old hit statistics', () => {
  const a = entry('first', '2026-11-21T10:00:00Z', hold(8))
  const b = entry('second', '2026-11-21T10:10:00Z', hold(8), { strategy_id: 'lowvol' })
  const c = entry('third', '2026-11-23T22:10:00Z', hold(-4), {
    scheduled_entry_date: 20261124, entry_date: 20261124, scheduled_exit_date: 20261201, exit_date: 20261201 })
  const original = JSON.stringify([a,b,c])
  const {byOpening, byStrategy, conflicts} = opened(a,b,c)
  assert.equal(conflicts, 0)
  assert.deepEqual([byOpening.appearances,byOpening.matured,byOpening.meanNetReturnPct,byOpening.winRatePct],[2,2,2,50])
  assert.deepEqual([byStrategy.appearances,byStrategy.matured,byStrategy.meanNetReturnPct],[3,3,4])
  assert.equal(JSON.stringify([a,b,c]),original)
  assert.deepEqual(opened(c,b,a).byOpening,byOpening)
})

test('a duplicate with a different price, date, status or return cannot give the stock a win', () => {
  const a = entry('a','2026-11-21T10:00:00Z', hold(8))
  for(const [h,fields] of [
    [hold(15),{}], [{...hold(8), entry_price:211},{}], [hold(8),{exit_date:20261201}],
    [hold(null,'missing_exit'),{}], [hold(null,'pending'),{exit_date:null}],
    [hold(8),{scheduled_exit_date:20261129}], [hold(8),{entry_date:20261122}],
  ]){
    const b = entry('b','2026-11-21T12:00:00Z', h, {strategy_id:'other',...fields})
    const result = opened(a,b)
    assert.equal(result.conflicts,1)
    assert.equal(result.byOpening.appearances,0)
    assert.equal(result.byOpening.meanNetReturnPct,null)
    assert.deepEqual(result,opened(b,a))
  }
})

test('pending, missing, no trade and genuine zero are distinct after grouping same opening', () => {
  for(const [status, ret, expected] of [['pending',null,[0,0,null]],['missing_entry',null,[0,1,null]],
    ['no_trade',0,[0,0,null]],['matured',0,[1,0,0]]]){
    const a = entry('a','2026-11-21T10:00:00Z', hold(ret,status))
    const b = entry('b','2026-11-21T12:00:00Z', hold(ret,status), {strategy_id:'other'})
    const {byOpening:p, conflicts} = opened(b,a)
    assert.equal(conflicts,0)
    assert.equal(p.appearances,1)
    assert.deepEqual([p.matured,p.missingPrices,p.winRatePct],expected)
  }
})

test('earliest frozen list still determines exposure before grouping by stock', () => {
  const a = entry('a', '2026-11-21T09:00:00Z', hold(9, 'matured', 'US.OTHER'))
  const b = entry('b', '2026-11-21T10:00:00Z', hold(9))
  const c = entry('c', '2026-11-21T11:00:00Z', hold(-2),{strategy_id:'value'})
  assert.equal(opened(c,b,a).byOpening.meanNetReturnPct,-2)
  assert.equal(opened(c,b,a).conflicts,0)
  assert.equal(opened(b,a).byOpening.appearances,0)
})

const scheduled = (id, start, end, gain, status='matured', horizon=5, patch={}) =>
  entry(id,'2026-10-01T10:00:00Z', hold(gain,status), {
    horizon, scheduled_entry_date:start,scheduled_exit_date:end,entry_date:start,exit_date:status==='pending'?null:end,...patch,
  })
test('separated stock observations start with the earliest date and allow re-entry at the prior exit',() => {
  const a=scheduled('a',20261005,20261012,2)
  const b=scheduled('b',20261006,20261013,40)
  const c=scheduled('c',20261012,20261019,-6)
  const d=scheduled('d',20261013,20261020,60)
  const e=scheduled('e',20261019,20261026,null,'pending')
  const get=(...args)=>opened(...args).separated
  const result=get(c,e,d,a,b)
  assert.deepEqual([result.appearances,result.matured,result.meanNetReturnPct,result.winRatePct,result.pending],[3,2,-2,50,1])
  assert.deepEqual(get(a,b,c,d,e),result)
})
test('missing planned entry reserves its full period without inviting a better later selection',() => {
  const missing=scheduled('a',20261005,20261012,null,'missing_entry')
  const overlap=scheduled('b',20261006,20261013,80)
  const after=scheduled('c',20261012,20261019,4)
  const {byOpening,separated}=opened(missing,overlap,after)
  assert.equal(byOpening.matured,2)
  assert.equal(separated.dueMissing,1)
  assert.equal(separated.matured,1)
  assert.equal(separated.appearances,2)
  assert.equal(separated.meanNetReturnPct,null)
  assert.equal(separated.winRatePct,null)
  const waiting=scheduled('d',20261019,20261026,null,'missing_entry',5,{exit_date:null})
  const other=opened(after,waiting).separated
  assert.deepEqual([other.meanNetReturnPct,other.dueMissing,other.pending,other.missingPrices],[4,0,1,1])
})
test('a conflict cannot release the first period or invent a stock performance sample',() => {
  const a=scheduled('a',20261005,20261012,5)
  const b=scheduled('b',20261005,20261012,7,'matured',5,{strategy_id:'other'})
  const c=scheduled('c',20261006,20261013,70)
  assert.equal(opened(a,c,b).separated,null)
  assert.equal(opened(c,b,a).conflicts,1)
  assert.equal(opened(scheduled('e',20261005,20261005,5)).separated,null)
})
test('sixty day window is explicit with no settlement until a sale is observed',() => {
  const old=scheduled('a',20261005,20270104,null,'pending',60)
  const overlapping=scheduled('b',20261006,20270105,null,'pending',60)
  const report=summarizeStockHistory(stockCode,track({},[old,overlapping]))
  assert.deepEqual(report.windows.map(a=>a.byOpening.horizon),[5,20,60])
  assert.equal(report.windows[2].byOpening.matured,0)
  assert.equal(report.windows[2].byOpening.meanNetReturnPct,null)
  assert.equal(report.windows[2].separated.pending,1)
  assert.equal(report.windows[0].byOpening.appearances,0)
  assert.equal(report.windows[2].separated.winRatePct,null)
  const sold=scheduled('a',20261005,20270104,-1,'matured',60)
  const result=summarizeStockHistory(stockCode,track({},[sold,overlapping])).windows[2]
  assert.equal(result.separated.meanNetReturnPct,-1)
  assert.equal(result.separated.winRatePct,0)
  const cash=scheduled('a',20261005,20270104,0,'no_trade',60)
  const pending=summarizeStockHistory(stockCode,track({},[cash,overlapping])).windows[2]
  assert.deepEqual([pending.separated.noTrade,pending.separated.dueMissing,pending.separated.winRatePct],[1,0,null])
})
