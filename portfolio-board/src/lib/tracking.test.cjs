const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const Module = require('node:module')
const ts = require('typescript')

// Resolve Vite aliases only for this module, without patching the global loader.
function load(file, imports = {}) {
  const filename = path.resolve(__dirname, file)
  const mod = new Module(filename, module)
  mod.require = id => imports[id] ?? require(id)
  const compiled = ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
    compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS },
  })
  mod._compile(compiled.outputText, filename)
  return mod.exports
}
const tracking = load('tracking.ts', {'./priceAudit':load('priceAudit.ts')})
const { isTrackingData, formatFetchError } = tracking
const { fmt, toHKD } = load('../hooks/usePortfolio.ts', {
  '@/lib/tracking': tracking, '@/lib/dataSource': load('dataSource.ts'),
})

const valid = {
  schema_version: 1, generated_at: '2026-12-14T00:00:00Z',
  protocol: { top_n: 10, horizons: [5, 20, 60], cost_bps_per_side: 15 },
  archives: [], evaluations: [], summary: [], securities: {}, appearances: {},
  history_refresh: { needed: 0, fetched: 0, failed: [], budget_excluded: 0 },
}
test('empty tracking archives and zero cost are valid', () => {
  assert.ok(isTrackingData({ ...valid, protocol: { ...valid.protocol, cost_bps_per_side: 0 } }))
})
test('tracking rejects null, non-record roots and inherited payloads', () => {
  for (const value of [null, false, 'data', Object.assign([], valid), Object.create(valid)]) {
    assert.equal(isTrackingData(value), false)
  }
})
test('tracking requires the numeric version 1', () => {
  for (const schema_version of [0, 2, '1', true]) assert.equal(isTrackingData({ ...valid, schema_version }), false)
})
test('each required tracking field must be present', () => {
  for (const key of Object.keys(valid)) {
    const copy = { ...valid }
    delete copy[key]
    assert.equal(isTrackingData(copy), false, key)
  }
})
for (const key of ['securities', 'appearances']) {
  test(`tracking ${key} must be a plain dictionary, never an array`, () => {
    for (const bad of [[], null, 'x', new Date(), new Map(), { X: null }]) {
      assert.equal(isTrackingData({ ...valid, [key]: bad }), false)
    }
    assert.ok(isTrackingData({ ...valid, [key]: Object.create(null) }))
  })
}
test('malformed appearance lists and objects cannot reach the stock page', () => {
  for (const rows of [{}, [null], [{}]]) assert.equal(isTrackingData({ ...valid, appearances: { X: rows } }), false)
})
test('archives, evaluations and summary require arrays of records', () => {
  for (const key of ['archives', 'evaluations', 'summary']) {
    for (const bad of [{}, null, [null], [{}]]) assert.equal(isTrackingData({ ...valid, [key]: bad }), false)
  }
})
test('tracking protocol requires all three parameters', () => {
  for (const key of Object.keys(valid.protocol)) {
    const protocol = { ...valid.protocol }
    delete protocol[key]
    assert.equal(isTrackingData({ ...valid, protocol }), false)
  }
})
test('tracking requires positive integer basket sizes and horizons', () => {
  for (const n of [0, -1, 2.5, '5', NaN, Infinity]) {
    for (const patch of [{ top_n: n }, { horizons: [5, n] }, { horizons: n }]) {
      assert.equal(isTrackingData({ ...valid, protocol: { ...valid.protocol, ...patch } }), false)
    }
  }
  assert.equal(isTrackingData({ ...valid, protocol: { ...valid.protocol, horizons: [] } }), false)
})
test('per-side costs must be nonnegative and finite', () => {
  for (const cost_bps_per_side of [-1, NaN, Infinity, '15']) {
    assert.equal(isTrackingData({ ...valid, protocol: { ...valid.protocol, cost_bps_per_side } }), false)
  }
})
test('tracking refresh failures must be a list of codes', () => {
  for (const failed of [undefined, 'X', [null]]) {
    assert.equal(isTrackingData({ ...valid, history_refresh: { ...valid.history_refresh, failed } }), false)
  }
})
test('published tracking validates but corrupt holdings and history fail closed', () => {
  const data = JSON.parse(fs.readFileSync(path.resolve(__dirname, '../../public/data/tracking.json'), 'utf8'))
  assert.ok(isTrackingData(data))
  const security = Object.values(data.securities)[0]
  assert.equal(isTrackingData({ ...data, securities: { X: { ...security, history: [[20260101, NaN]] } } }), false)
  data.evaluations[0].baskets.selected.holdings = {}
  assert.equal(isTrackingData(data), false)
})
const fixture = path.resolve(__dirname, '../../../tmp/live_audit_20261214/tracking.json')
test('audit tracking snapshot validates with actual security histories and evaluations', { skip: !fs.existsSync(fixture) }, () => {
  const data = JSON.parse(fs.readFileSync(fixture, 'utf8'))
  assert.ok(isTrackingData(data))
  assert.ok(data.evaluations.length && Object.values(data.securities).some(s => s.history?.length))
})

const options = { timedOut: false, fallback: '持仓数据读取失败' }
test('deadline overrides nonstandard browser rejection messages', () => {
  assert.equal(formatFetchError(new TypeError('Failed to fetch'), { ...options, timedOut: true }), '读取超时，请重试')
})
test('DOM and cross-realm AbortErrors share a localized message', () => {
  for (const error of [new DOMException('The operation was aborted.', 'AbortError'), { name: 'AbortError' }]) {
    assert.equal(formatFetchError(error, options), '读取超时，请重试')
  }
})
test('explicit HTTP errors retain their useful details', () => {
  assert.equal(formatFetchError(new Error('读取失败（HTTP 503）'), options), '读取失败（HTTP 503）')
})
test('unknown rejections and empty messages use the caller fallback', () => {
  for (const error of [null, undefined, 'secret', {}, new Error(' ')]) assert.equal(formatFetchError(error, options), options.fallback)
})
test('portfolio formatting never renders NaN or infinity', () => {
  for (const n of [NaN, Infinity, -Infinity]) assert.equal(fmt(n), '-')
})
test('portfolio formatting preserves zero, sign, grouping and requested precision', () => {
  assert.equal(fmt(0), '0.00')
  assert.equal(fmt(-1234.5, 3), '-1,234.500')
})
test('invalid or overflowing conversions cannot poison HKD totals', () => {
  for (const currency of ['USD', 'HKD']) for (const n of [NaN, Infinity, -Infinity]) assert.equal(toHKD(n, currency), 0)
  assert.equal(toHKD(Number.MAX_VALUE, 'USD'), 0)
})
test('normal USD amounts convert once and HKD amounts keep their sign', () => {
  assert.equal(toHKD(10, 'USD'), 78)
  assert.equal(toHKD(-12, 'HKD'), -12)
})
