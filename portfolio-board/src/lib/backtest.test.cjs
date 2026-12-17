const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const ts = require('typescript')

const strategyFiles = [
  'maCross', 'breakout', 'rsiReversal', 'bollingerRevert', 'macdCross',
  'srBounce', 'srBreakout', 'biasMomentum', 'priceEfficiency', 'slopeR2',
]
const previousTsLoader = require.extensions['.ts']
let engine, sr, factors, combo, rotation, strategies, hygiene
try {
  require.extensions['.ts'] = (mod, filename) => mod._compile(ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
    compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS },
  }).outputText, filename)
  engine = require('../backtest/engine.ts')
  hygiene = require('../backtest/hygiene.ts')
  sr = require('../backtest/srLevels.ts')
  factors = require('../backtest/threeFactors.ts')
  combo = require('../backtest/combo.ts')
  rotation = require('../backtest/rotation.ts')
  strategies = Object.fromEntries(strategyFiles.map(file => [
    file, require(`../backtest/strategies/${file}.ts`).strategy,
  ]))
} finally {
  if (previousTsLoader) require.extensions['.ts'] = previousTsLoader
  else delete require.extensions['.ts']
}

const date = i => Number(new Date(Date.UTC(2024, 0, 1 + i)).toISOString().slice(0, 10).replaceAll('-', ''))
const bar = (i, c, o = c, v = 1000) => ({ d: date(i), o, h: Math.max(o, c), l: Math.min(o, c), c, v })
const stock = (code, bars) => ({ code, name: code, bars })

const { detectSplitJumps, auditPoolHygiene } = hygiene
for (const [name, prev, open, close] of [
  ['HK.01211 0.334x', 396.6, 132.4, 135.6],
  ['HK.00788 9.917x', 1.21, 12, 11.88],
  ['inclusive upper threshold', 100, 180, 190],
  ['inclusive lower threshold', 100, 50, 55],
]) {
  test(`M17 flags ${name} on the new session date`, () => {
    assert.deepEqual(detectSplitJumps([bar(0, prev), bar(1, close, open)]), [date(1)])
  })
}

for (const [name, prev, open, close, high, low, volume, priorVolume] of [
  ['HK.02498 intraday crash', 50.95, 43.35, 16.02, 43.35, 15.28, 21534162, 40300],
  ['US.MRNA news gap', 62.96, 116.02, 174.38, 176.66, 114.46, 199252300, 4305000],
  ['US.JBDI news gap', 2.15, 4.08, 4.74, 6, 3.4, 35163000, 2646400],
  ['opposite endpoints', 100, 200, 40, 200, 40, 100, 100],
  ['close back inside threshold', 100, 180, 179.99, 180, 179, 100, 100],
]) {
  test(`M17 ignores ${name}`, () => {
    const current = { ...bar(1, close, open, volume), h: high, l: low }
    assert.deepEqual(detectSplitJumps([bar(0, prev, prev, priorVolume), current]), [])
  })
}

test('M17 excludes only a 1.5x or wider range with strictly more than tenfold volume', () => {
  const jumps = (h, v) => detectSplitJumps([bar(0, 10), { ...bar(1, 20, 20, v), h }])
  assert.deepEqual(jumps(30, 10000), [date(1)])
  assert.deepEqual(jumps(29.99, 10001), [date(1)])
  assert.deepEqual(jumps(30, 10001), [])
})

test('M17 skips non-positive and non-finite endpoints and never bridges a missing close', () => {
  for (const bad of [NaN, Infinity, 0, -1]) {
    assert.deepEqual(detectSplitJumps([bar(0, 10), bar(1, bad, 20), bar(2, 50)]), [])
    assert.deepEqual(detectSplitJumps([bar(0, 10), bar(1, 20, bad)]), [])
  }
})

test('M17 counts multiple jumps once per affected code and sorts samples without changing the pool', () => {
  const stocks = Object.freeze([stock('US.Z', [bar(0, 1), bar(1, 2), bar(2, 1)]),
    stock('HK.A', [bar(0, 5), bar(1, 1)]), stock('US.A', [bar(0, 1)])])
  assert.deepEqual(auditPoolHygiene(stocks), {
    totalStocks: 3, affectedCodes: ['HK.A', 'US.Z'], jumpCount: 3,
    samples: [{ code: 'HK.A', date: date(1) }, { code: 'US.Z', date: date(1) }, { code: 'US.Z', date: date(2) }],
  })
})

test('M17 handles an unloaded pool and short histories', () => {
  assert.deepEqual(auditPoolHygiene([]), { totalStocks: 0, affectedCodes: [], jumpCount: 0, samples: [] })
  assert.deepEqual(detectSplitJumps([]), [])
  assert.deepEqual(detectSplitJumps([bar(0, 1)]), [])
})

const fromBars = ([d, o, h, l, c, v]) => ({ d, o, h, l, c, v })
test('M17 fixed HK snapshot examples have exactly four jumps and no other affected stocks', () => {
  // Freeze the actual two-session inputs. The published daily liquidity pool changes.
  const stocks = [
    stock('HK.00788', [[20250219,1.21,1.23,1.19,1.21,264742649],[20250220,12,12,11.56,11.88,13094575]].map(fromBars)),
    stock('HK.01196', [[20260911,10.35,11.19,9.555,10.85,10699620],[20260914,2.7,3.19,2.56,2.88,34538000]].map(fromBars)),
    stock('HK.01211', [[20250609,406.8,406.8,388,396.6,20175445],[20250610,132.4,136.2,130.1,135.6,39625855]].map(fromBars)),
    stock('HK.03939', [[20251124,31.42,31.84,29.78,31.84,3731892],[20251125,8.25,8.34,7.9,8.05,5102939]].map(fromBars)),
    stock('HK.OTHER', [bar(0,10),bar(1,11)]),
  ]
  const report = auditPoolHygiene(stocks)
  assert.equal(report.totalStocks, stocks.length)
  assert.deepEqual(report.affectedCodes, ['HK.00788', 'HK.01196', 'HK.01211', 'HK.03939'])
  assert.equal(report.jumpCount, 4)
  assert.deepEqual(report.samples.map(s => s.date), [20250220, 20260914, 20250610, 20251125])
})

for (const market of ['hk','us']) {
  const file = path.resolve(__dirname, '../../public/data/history', market + '.json')
  test('M17 daily ' + market + ' audit covers all supplied codes and jump dates', { skip: !fs.existsSync(file) }, () => {
    const { stocks } = JSON.parse(fs.readFileSync(file, 'utf8'))
    assert.ok(stocks.length > 0)
    assert.equal(new Set(stocks.map(s => s.code)).size, stocks.length)
    const pool = stocks.map(s => stock(s.code, s.bars.map(fromBars)))
    const expected = pool.flatMap(s => detectSplitJumps(s.bars).map(date => ({ code:s.code, date })))
      .sort((a,b) => a.code.localeCompare(b.code) || a.date-b.date)
    assert.deepEqual(auditPoolHygiene(pool), {
      totalStocks:stocks.length, affectedCodes:[...new Set(expected.map(e=>e.code))],
      jumpCount:expected.length, samples:expected,
    })
  })
}

const defaults = strategy => Object.fromEntries(strategy.params.map(({ key, default: value }) => [key, value]))
const opts = {
  initialCash: 12000, maxPositions: 1, costPct: 0,
  stopLossPct: 0, takeProfitPct: 0, maxHoldDays: 0,
}
const cfg = {
  biasN: 1, momN: 2, slopeN: 2, effN: 2, historyN: 2,
  weights: { bias: 0, slope: 0, efficiency: 1 }, rebalanceThreshold: 1.5,
}

function near(actual, expected, tolerance = 1e-10) {
  assert.ok(Math.abs(actual - expected) <= tolerance, `expected ${actual} ≈ ${expected}`)
}

function assertFinite(value) {
  if (typeof value === 'number') assert.ok(Number.isFinite(value), `non-finite value: ${value}`)
  else if (value && typeof value === 'object') Object.values(value).forEach(assertFinite)
}

function fixedSignals(entries, exits = []) {
  const entryDates = entries.map(date)
  const exitDates = exits.map(date)
  return {
    id: 'fixture', name: 'fixture', params: [],
    prepare: bars => ({
      entries: bars.map(b => entryDates.includes(b.d)),
      exits: bars.map(b => exitDates.includes(b.d)),
    }),
  }
}

function checkSignalPrefixes(prepare, bars, cuts) {
  const whole = prepare(bars)
  assert.equal(whole.entries.length, bars.length)
  assert.equal(whole.exits.length, bars.length)
  for (const end of cuts) {
    const cut = prepare(bars.slice(0, end))
    assert.deepEqual(cut.entries, whole.entries.slice(0, end), `entry prefix at ${end}`)
    assert.deepEqual(cut.exits, whole.exits.slice(0, end), `exit prefix at ${end}`)
  }
  return whole
}

// Alternating trends, oversold reversals, volume spikes, and an independent repeated S/R platform.
const market = Array.from({ length: 210 }, (_, i) => {
  const phase = i % 70
  const trend = phase < 27 ? phase * 0.8 : phase < 50 ? 21.6 - (phase - 27) * 1.4 : (phase - 50) * 0.55 - 10
  const c = 100 + trend + Math.sin(i * 1.15) * 2 + (phase === 47 ? -10 : 0)
  return bar(i, c, c + Math.sin(i) * 0.7, i % 7 === 0 ? 8000 : 1000)
})
const platform = Array.from({ length: 90 }, (_, i) => {
  const wave = [100, 101, 102, 103, 104, 103, 102, 101][i % 8]
  const c = i === 80 ? 106 : i === 82 ? 98 : wave
  return { ...bar(i, c, c, i === 80 ? 9000 : 1000), h: c + 0.2, l: c - 0.2 }
})
const cutPoints = [0, 1, 5, 14, 19, 20, 21, 22, 25, 26, 33, 34, 35, 48, 49, 50, 59, 60, 61, 73, 79, 80, 81, 82, 83, 89]

test('offline test registry covers every Vite-discovered strategy module', () => {
  const files = fs.readdirSync(path.join(__dirname, '../backtest/strategies'))
    .filter(file => file.endsWith('.ts') && file !== 'index.ts')
  assert.deepEqual(files.sort(), strategyFiles.map(file => file + '.ts').sort())
  assert.equal(new Set(Object.values(strategies).map(strategy => strategy.id)).size, 10)
})

for (const [name, strategy] of Object.entries(strategies)) {
  test(`${name} decision arrays agree exactly at every tested prefix and produce entries and exits`, () => {
    const prepare = bars => strategy.prepare(bars, defaults(strategy))
    const liquid = checkSignalPrefixes(prepare, market, [...cutPoints, 105, 139, 189, 209])
    const range = checkSignalPrefixes(prepare, platform, cutPoints)
    assert.ok(liquid.entries.includes(true) || range.entries.includes(true), 'entry path must be exercised')
    assert.ok(liquid.exits.includes(true) || range.exits.includes(true), 'exit path must be exercised')
  })
}

test('0/1/5 and decimal flat candles keep every strategy aligned and entry-free', () => {
  for (const strategy of Object.values(strategies)) {
    for (const length of [0, 1, 5, 80]) {
      const bars = Array.from({ length }, (_, i) => bar(i, 10.1))
      const signals = strategy.prepare(bars, defaults(strategy))
      assert.deepEqual(signals.entries, bars.map(() => false), strategy.id)
      assert.equal(signals.exits.length, length)
      assert.ok(signals.exits.every(value => typeof value === 'boolean'))
    }
  }
})

test('classic breakout excludes the signal close from its price high and accepts exact volume equality', () => {
  const bars = Array.from({ length: 22 }, (_, i) => bar(i, i < 20 ? 100 : 101 + (i - 20)))
  bars[21].v = 0
  const { entries } = strategies.breakout.prepare(bars, { ...defaults(strategies.breakout), volMult: 1 })
  assert.deepEqual(entries.flatMap((value, i) => value ? [i] : []), [20])
})

test('ATR agrees at every tested prefix and seeds only after 14 true ranges', () => {
  const full = sr.atrSeries(platform)
  assert.ok(full.slice(0, 14).every(r => r === null))
  near(full[14], 1.2)
  for (const cut of cutPoints) assert.deepEqual(sr.atrSeries(platform.slice(0, cut)), full.slice(0, cut))
})

test('computeLevels agrees on every prefix and never dereferences a suffix row', () => {
  const end = 70
  const expected = sr.computeLevels(platform.slice(0, end + 1), end, sr.SR_DEFAULTS)
  assert.ok(expected.length > 0)
  const guarded = new Proxy(platform, {
    get(target, key, receiver) {
      if (typeof key === 'string' && /^\d+$/.test(key) && Number(key) > end) throw new Error('suffix read')
      return Reflect.get(target, key, receiver)
    },
  })
  assert.deepEqual(sr.computeLevels(guarded, end, sr.SR_DEFAULTS), expected)
  for (let i = 0; i < platform.length; i++) {
    const levels = sr.computeLevels(platform, i, sr.SR_DEFAULTS)
    assert.deepEqual(levels, sr.computeLevels(platform.slice(0, i + 1), i, sr.SR_DEFAULTS))
    for (const l of levels) {
      assertFinite(l)
      assert.ok(l.lower <= l.price && l.price <= l.upper && l.touches >= 2)
      assert.equal(l.kind, l.price < platform[i].c ? 'support' : 'resistance')
    }
  }
  assert.deepEqual(sr.computeLevels(platform, platform.length, sr.SR_DEFAULTS), [])
})

test('repeated high joins a ZigZag cluster only after its confirming reversal', () => {
  const bars = [
    ...Array.from({ length: 20 }, () => 102), 100, 101, 103, 105, 104, 102, 100, 101, 103, 105, 104, 102,
  ].map((c, i) => bar(i, c, c, 0))
  const options = { ...sr.SR_DEFAULTS, zigzagAtrMult: 2, minDistAtr: 0, maxDistAtr: 20 }
  const at = i => sr.computeLevels(bars, i, options).find(l => l.price === 105)
  assert.equal(at(30), undefined)
  assert.equal(at(31)?.touches, 2)
})

test('rolling levels use the same prior-close definitions as snapshots, including reverse queries', () => {
  const rolling = new sr.RollingSr(platform, sr.SR_DEFAULTS, 5)
  for (const i of [0, 89, 21, 22, 42, 75, 49, 20, 89]) {
    const end = i - (i - 21) % 5 - 1
    assert.deepEqual(rolling.at(i), i < 21 ? [] : sr.computeLevels(platform, end, sr.SR_DEFAULTS))
    assert.deepEqual(rolling.at(i), new sr.RollingSr(platform.slice(0, i), sr.SR_DEFAULTS, 5).at(i))
  }
})

test('SR bounce signals a break through a support picked above the current close', () => {
  const s = strategies.srBounce
  const signals = s.prepare(platform, defaults(s))
  assert.equal(signals.exits[82], true)
  assert.equal(signals.exits[80], false)
})

test('SR breakout exits on a return below the captured resistance, even after a refresh', () => {
  const s = strategies.srBreakout
  const bars = platform.slice(0, 81).concat([
    bar(81, 106), bar(82, 106), bar(83, 106), bar(84, 106), bar(85, 106), bar(86, 98),
  ])
  const signals = s.prepare(bars, defaults(s))
  assert.equal(signals.entries[80], true)
  assert.equal(signals.exits[85], false)
  assert.equal(signals.exits[86], true)
})

test('the three factors have identical score prefixes before, during and after warmup', () => {
  const params = { biasN: 10, momN: 12, slopeN: 14, effN: 15 }
  const full = factors.threeFactorSeries(market, params)
  assert.notEqual(full[20].bias, null)
  assert.equal(full[19].bias, null)
  for (const cut of [...cutPoints, 120, 178, 209]) {
    assert.deepEqual(factors.threeFactorSeries(market.slice(0, cut), params), full.slice(0, cut))
  }
})

test('three-factor scalar outputs match hand calculations', () => {
  const values = [10, 20, 30]
  near(factors.biasScore(values, 2, 2)[2], -1000)
  near(factors.slopeR2Score(values, 3)[2], 10000)
  near(factors.efficiencyScore(values.map((v, i) => bar(i, v)), 3)[2], Math.log(3) * 100)
})

test('factor windows recover after bad observations and reject undefined regressions', () => {
  const p = [10, 11, NaN, 20, 21, 22]
  const points = factors.threeFactorSeries(p.map((v, i) => bar(i, v)), cfg)
  assert.deepEqual(points[2], { bias: null, slope: null, efficiency: null })
  assert.deepEqual(points[3], { bias: null, slope: null, efficiency: null })
  assert.ok(Object.values(points[5]).every(Number.isFinite))
  assertFinite(points)
  assert.deepEqual(factors.biasScore([1, 2], 1, 1), [null, null])
  assert.deepEqual(factors.slopeR2Score([1, 2], 1), [null, null])
  assert.deepEqual(factors.efficiencyScore([bar(0, 0), bar(1, 10)], 2), [null, null])
})

test('flat indicators return neutral RSI, zero variance, zero MACD and zero factor scores', () => {
  const values = Array(80).fill(10.1)
  assert.deepEqual(engine.rsi(values, 14).slice(14), Array(66).fill(50))
  assert.deepEqual(engine.rollingStd(values, 20).slice(19), Array(61).fill(0))
  assert.deepEqual(engine.macd(values, 12, 26, 9).dea.slice(33), Array(47).fill(0))
  assert.deepEqual(factors.threeFactorSeries(values.map((v, i) => bar(i, v)), cfg).at(-1),
    { bias: 0, slope: 0, efficiency: 0 })
})

const block = (s, settings = {}) => ({ strategyId: s.id, enabled: true, weight: 1, params: defaults(s), ...settings })
const stack = (entryMode, exitMode, blocks, voteThresholdPct = 50) => ({
  blocks, combo: { entryMode, exitMode, voteThresholdPct },
})
const resolve = id => Object.values(strategies).find(s => s.id === id)
const toyA = { ...fixedSignals([1, 3], [2, 3]), id: 'A' }
const toyB = { ...fixedSignals([1, 2], [3]), id: 'B' }
const pair = [block(toyA, { weight: 2 }), block(toyB)]
const toy = (entryMode, exitMode, blocks = pair, threshold = 50) => combo
  .combineSignals(stack(entryMode, exitMode, blocks, threshold), id => ({ A: toyA, B: toyB })[id])
const signalBars = Array.from({ length: 5 }, (_, i) => bar(i, 100))
const fired = signals => signals.flatMap((on, i) => on ? [i] : [])

test('combo AND intersects entries and exits', () => {
  const signals = toy('all', 'all').prepare(signalBars)
  assert.deepEqual(fired(signals.entries), [1])
  assert.deepEqual(fired(signals.exits), [3])
})

test('combo OR unions entries and exits', () => {
  const signals = toy('any', 'any').prepare(signalBars)
  assert.deepEqual(fired(signals.entries), [1, 2, 3])
  assert.deepEqual(fired(signals.exits), [2, 3])
})

test('combo vote includes equality at 2/3 and excludes a lower weight', () => {
  assert.deepEqual(fired(toy('vote', 'any', pair, 200 / 3).prepare(signalBars).entries), [1, 3])
  assert.deepEqual(fired(toy('vote', 'any', pair, 200 / 3 + 0.01).prepare(signalBars).entries), [1])
})

test('disabled/zero blocks leave a single strategy identical in every mode at both vote limits', () => {
  for (const mode of ['all', 'any', 'vote']) {
    for (const threshold of [0, 1, 100]) {
      const signals = toy(mode, 'all', [block(toyA), block(toyB, { enabled: false }), block(toyB, { weight: 0 })], threshold)
      assert.deepEqual(signals.prepare(signalBars), toyA.prepare(signalBars))
    }
  }
  assert.throws(() => toy('any', 'any', [block(toyA, { weight: 0 })]), /组合为空/)
})

test('weighted finite votes stay finite when raw weights would overflow their sum', () => {
  const blocks = [block(toyA, { weight: 1e308 }), block(toyB, { weight: 1e308 })]
  assert.deepEqual(fired(toy('vote', 'any', blocks).prepare(signalBars).entries), [1, 2, 3])
})

test('combo JSON round trips and parsing clamps values to their public range', () => {
  const input = stack('vote', 'any', [block(strategies.maCross)], 1)
  assert.deepEqual(combo.parseStack(combo.serializeStack(input), resolve), { ok: true, stack: input })
  const parsed = combo.parseStack('{"combo":{"voteThresholdPct":0},"blocks":[{"strategy":"ma-cross","params":{"fast":999}}]}', resolve)
  assert.equal(parsed.stack.combo.voteThresholdPct, 1)
  assert.equal(parsed.stack.blocks[0].params.fast, 60)
})

test('real multi-strategy composition is prefix causal in all entry and exit modes', () => {
  for (const mode of ['all', 'any', 'vote']) {
    for (const exit of ['all', 'any']) {
      const provider = combo.combineSignals(stack(mode, exit,
        [block(strategies.srBreakout), block(strategies.priceEfficiency), block(strategies.maCross)]), resolve)
      checkSignalPrefixes(provider.prepare, market, [...cutPoints, 111, 179, 209])
    }
  }
})

const gapBars = [bar(0, 100), bar(1, 126, 120), bar(2, 130), bar(3, 140, 132), bar(4, 150)]
const run = (bars, provider, changes = {}, bench) =>
  engine.runBacktestCore([stock('A', bars)], provider, { ...opts, ...changes }, bench)

test('engine buys and sells at exactly the next opens, with gap prices and full cash accounting', () => {
  const result = run(gapBars, fixedSignals([0], [2]))
  assert.deepEqual(result.trades, [{
    code: 'A', name: 'A', entryDate: date(1), entryPrice: 120, exitDate: date(3), exitPrice: 132,
    pnlPct: 10, pnl: 1200, holdingDays: 2, reason: '策略出场信号',
  }])
  const expected = [1, 126 / 120, 130 / 120, 1.1, 1.1]
  result.equity.forEach((point, i) => near(point.v, expected[i]))
  assert.equal(result.metrics.finalEquity, 13200)
})

test('engine applies 0/15/30bp per side and returns strictly decreasing net equity', () => {
  const values = [0, 0.15, 0.30].map(costPct => {
    const { equity } = run(gapBars, fixedSignals([0], [2]), { costPct })
    const c = costPct / 100
    near(equity[1].v, 126 / (120 * (1 + c)))
    near(equity.at(-1).v, (132 / 120) * (1 - c) / (1 + c))
    return equity.at(-1).v
  })
  assert.ok(values[0] > values[1] && values[1] > values[2])
})

for (const [key, close, reason] of [['stopLossPct', 90, '止损 -10%'], ['takeProfitPct', 110, '止盈 +10%']]) {
  test(`engine ${key} equality is detected at close and fills at the following gap open`, () => {
    const bars = [bar(0, 100), bar(1, close, 100), bar(2, 100, 77), bar(3, 100)]
    const result = run(bars, fixedSignals([0]), { [key]: 10 })
    assert.equal(result.trades[0].reason, reason)
    assert.equal(result.trades[0].exitDate, date(2))
    assert.equal(result.trades[0].exitPrice, 77)
  })
}

test('engine holding limit counts the entry candle and queues the next open', () => {
  for (const maxHoldDays of [1, 2]) {
    const result = run(gapBars, fixedSignals([0]), { maxHoldDays })
    assert.equal(result.trades[0].exitDate, date(1 + maxHoldDays))
    assert.equal(result.trades[0].holdingDays, maxHoldDays)
    assert.equal(result.trades[0].reason, `持有满 ${maxHoldDays} 根K线`)
  }
})

test('engine strategy exit takes priority when a stop and holding limit trigger at the same close', () => {
  const result = run([bar(0, 100), bar(1, 90, 100), bar(2, 80)], fixedSignals([0], [1]),
    { stopLossPct: 10, maxHoldDays: 1 })
  assert.equal(result.trades[0].reason, '策略出场信号')
})

test('engine sells first and can replace a position using same-open proceeds', () => {
  const a = gapBars
  const b = gapBars.map((_, i) => bar(i, 200))
  const result = engine.runBacktestCore([stock('A', a), stock('B', b)], {
    id: 'two-assets',
    prepare: bars => (bars[0].c < 200 ? fixedSignals([0], [2]) : fixedSignals([2])).prepare(bars),
  }, opts)
  assert.equal(result.trades.find(t => t.code === 'A').exitDate, date(3))
  assert.equal(result.trades.find(t => t.code === 'B').entryDate, date(3))
  near(result.equity.at(-1).v, 1.1)
})

test('staggered short IPO histories cannot change past execution or reserve another symbol’s slot', () => {
  const a = [bar(0, 100), ...Array.from({ length: 77 }, (_, i) => bar(i + 3, 100))]
  const b = Array.from({ length: 80 }, (_, i) => bar(i, 200 + i))
  const pool = [stock('A', a), stock('B', b)]
  const provider = {
    id: 'two-assets',
    prepare: bars => (bars[0].c < 200 ? fixedSignals([0]) : fixedSignals([0], [2])).prepare(bars),
  }
  const full = engine.runBacktestCore(pool, provider, opts)
  for (const T of [2, 5, 59, 60, 61, 79]) {
    const prefix = pool.map(s => ({ ...s, bars: s.bars.filter(b => b.d < date(T)) }))
    const cut = engine.runBacktestCore(prefix, provider, opts)
    assert.deepEqual(cut.equity.slice(0, -1), full.equity.slice(0, T - 1))
    const realized = t => t.reason !== '期末清算' && t.exitDate < date(T)
    assert.deepEqual(cut.trades.filter(realized), full.trades.filter(realized))
  }
  assert.equal(full.trades.find(t => t.code === 'B').entryDate, date(1))
})

test('engine waits through zero-volume, non-finite and missing opens on both legs', () => {
  const bars = [
    bar(0, 100), bar(1, 100, 100, 0), bar(2, 100, Infinity), bar(4, 100),
    bar(5, 100), bar(6, 100, NaN), bar(7, 999, 999, 0), bar(9, 120, 110), bar(10, 120),
  ]
  const result = run(bars, fixedSignals([0], [5]))
  assert.equal(result.trades[0].entryDate, date(4))
  assert.equal(result.trades[0].exitDate, date(9))
  assert.equal(result.trades[0].exitPrice, 110)
  assert.equal(result.equity.find(p => p.d === date(7)).v, 1)
  assertFinite(result)
})

test('an invalid close does not affect an otherwise tradable open; valuation uses the last known price', () => {
  const bars = [bar(0, 100), { ...bar(1, 100, 120), c: NaN }, bar(2, 130), bar(3, 140, 132)]
  const result = run(bars, fixedSignals([0], [2]))
  assert.equal(result.trades[0].entryPrice, 120)
  assert.equal(result.equity[1].v, 1)
  assertFinite(result)
})

test('a last-close signal never creates a same-close buy; tradable end settlement is priced separately', () => {
  assert.deepEqual(run(gapBars, fixedSignals([4])).trades, [])
  const held = run(gapBars, fixedSignals([0], [4]), { costPct: 0.15 })
  assert.equal(held.trades[0].exitDate, date(4))
  assert.equal(held.trades[0].exitPrice, 150)
  assert.equal(held.trades[0].reason, '期末清算')
  near(held.equity.at(-1).v, 150 / 120 * (1 - 0.0015) / (1 + 0.0015))
})

test('a stale end quote is marked without booking a phantom liquidation or exit cost', () => {
  const bars = [...gapBars.slice(0, 4), bar(4, 900, 900, 0)]
  const result = run(bars, fixedSignals([0]), { costPct: 0.15 })
  assert.deepEqual(result.trades, [])
  near(result.equity.at(-1).v, 140 / 120 / (1 + 0.0015))
})

test('engine benchmark uses the first valid in-range close, leaving missing quotes null', () => {
  const benchmark = [bar(0, 1), bar(1, Infinity), bar(2, 5), bar(3, NaN), bar(4, 6)]
  const result = run(gapBars, fixedSignals([0]), { startDate: date(1) }, benchmark)
  assert.deepEqual(result.equity.map(p => p.bench), [null, 1, null, 1.2])
  assert.deepEqual(result.trades, [])
})

test('engine drawdown, 252/N CAGR, average return, win rate and profit factor match hand arithmetic', () => {
  const bars = [bar(0, 100), bar(1, 100), bar(2, 110), bar(3, 120), bar(4, 100), bar(5, 90), bar(6, 90), bar(7, 100)]
  const result = run(bars, fixedSignals([0, 3], [2, 5]))
  const { metrics, drawdown, equity } = result
  assert.equal(metrics.winRatePct, 50)
  assert.equal(metrics.tradeCount, 2)
  assert.equal(metrics.avgPnlPct, 5)
  assert.equal(metrics.profitFactor, 1.6667)
  assert.equal(metrics.maxDrawdownPct, 10)
  assert.equal(Math.min(...drawdown.map(p => p.dd)), -10)
  assert.equal(metrics.cagrPct, engine.r4((1.08 ** (252 / equity.length) - 1) * 100))
  near(equity.at(-1).v, 1.08)
})

test('trade outcome metrics use sub-unit P&L before display rounding', () => {
  const result = run([bar(0, 100), bar(1, 100), bar(2, 100.001)], fixedSignals([0], [1]))
  assert.equal(result.trades[0].pnl, 0)
  assert.equal(result.metrics.winRatePct, 100)
})

test('engine accepts empty, short, flat and corrupted series and safe option boundaries', () => {
  for (const bars of [[], [bar(0, 100)], signalBars, [bar(0, NaN), bar(1, -5), bar(2, Infinity)]]) {
    const result = run(bars, fixedSignals([0], [2]), { initialCash: 0, costPct: NaN, maxPositions: 0 })
    assert.equal(result.equity.length, bars.length)
    assert.ok(result.equity.every(p => p.v === 1))
    assert.deepEqual(result.trades, [])
    assertFinite({ ...result, options: undefined })
  }
  const zero = run(signalBars, fixedSignals([0], [2]), { costPct: 100 })
  assert.equal(zero.equity.at(-1).v, 0)
  assert.equal(zero.metrics.cagrPct, -100)
  assert.equal(zero.metrics.maxDrawdownPct, 100)
  assertFinite(zero)
})

function rankedPool(rows, extra = 1) {
  return rows[0].map((_, j) => {
    let close = 100
    const bars = [bar(0, close)]
    rows.forEach((row, i) => {
      close *= Math.exp(row[j] / 100)
      bars.push(bar(i + 1, close))
    })
    for (let i = 0; i < extra; i++) bars.push(bar(bars.length, close))
    return stock(['A', 'B', 'C'][j], bars)
  })
}

const rankingRows = [[4, 2, -6], [3, 3.5, -6.5], [3.5, 3, -6.5], [3, 3.5, -6.5], [3.5, 3, -6.5]]
const rotate = (pool, rotationChanges = {}, optionChanges = {}) =>
  rotation.runRotationBacktest(pool, { ...cfg, ...rotationChanges }, { ...opts, ...optionChanges })

test('rotation uses population z-scores and deterministic pool-order ties', () => {
  const raw = { A: { bias: 4, slope: 0, efficiency: 0 }, B: { bias: 2, slope: 0, efficiency: 0 } }
  const result = rotation.scoreCrossSection(['A', 'B'], raw, { bias: 1, slope: 0, efficiency: 0 })
  assert.deepEqual({ ...result.scores }, { A: 1, B: -1 })
  assert.equal(result.challenger, 'A')
  assert.equal(rotation.scoreCrossSection(['B', 'A'], raw, { bias: 0, slope: 1, efficiency: 0 }).challenger, 'B')
})

test('rotation ranks point-in-time eligibility on an asynchronous pool at every truncation', () => {
  const a = market
  const b = market.filter((_, i) => i >= 11 && i % 10 !== 1).map(p => ({ ...p, c: p.c * 1.1, h: p.h * 1.2 }))
  const c = [bar(1, 80), bar(4, 80), bar(7, 81), bar(33, 84), bar(40, 100)]
  const pool = [stock('A', a), stock('B', b), stock('C', c)]
  const param = { historyN: 12 }
  const full = rotate(pool, param)
  assert.ok(full.rotation.some(r => r.eligible.length === 2))
  for (const T of [...cutPoints, 120, 189, 209].filter(t => t > 0)) {
    const cut = rotate(pool.map(s => ({ ...s, bars: s.bars.filter(b => b.d < date(T)) })), param)
    assert.deepEqual(cut.rotation, full.rotation.filter(r => r.d < date(T)), `rank prefix at ${T}`)
    assert.deepEqual(cut.equity.slice(0, -1), full.equity.slice(0, T - 1), `mark prefix at ${T}`)
    const realized = t => t.reason !== '期末清算' && t.exitDate < date(T)
    assert.deepEqual(cut.trades.filter(realized), full.trades.filter(realized))
    assert.equal(cut.switchCount, cut.trades.filter(t => t.reason === '轮动换仓').length)
  }
})

test('rotation cannot fill a ranking signal at its own close, and buys at the next gap open', () => {
  const pool = [stock('A', [bar(0, 100), bar(1, 101), bar(2, 126, 120), bar(3, 132)])]
  const result = rotate(pool)
  assert.equal(result.rotation.find(r => r.action === 'buy').d, date(1))
  assert.equal(result.trades[0].entryDate, date(2))
  assert.equal(result.trades[0].entryPrice, 120)
  near(result.equity[2].v, 126 / 120)
  near(result.equity.at(-1).v, 132 / 120)
})

test('rotation is all cash or fully invested in one asset, including both legs of each switch', () => {
  const result = rotate(rankedPool(rankingRows), { rebalanceThreshold: 1 })
  const trades = [...result.trades].sort((a, b) => a.entryDate - b.entryDate)
  assert.ok(result.switchCount >= 2)
  assert.equal(trades.length, result.switchCount + 1)
  assert.equal(trades[0].entryDate, date(2))
  for (let i = 1; i < trades.length; i++) assert.equal(trades[i].entryDate, trades[i - 1].exitDate)
  near(result.equity.at(-1).v, trades.reduce((v, t) => v * (1 + t.pnlPct / 100), 1), 2e-6)
})

test('raising the rotation threshold suppresses actual switches in a fixed-rank fixture', () => {
  const counts = [1, 1.1, 1.5, 3].map(rebalanceThreshold => rotate(rankedPool(rankingRows), { rebalanceThreshold }).switchCount)
  assert.deepEqual(counts, [4, 4, 0, 0])
})

test('path-dependent incumbents can reverse whole-run switch counts under the original multiplicative rule', () => {
  const rows = [[4, 2, -6], [3.5, 4, -7.5], [-6.1, 3, 3.1], [-1, 4, -3]]
  const counts = [1.1, 1.5].map(rebalanceThreshold => rotate(rankedPool(rows), { rebalanceThreshold }).switchCount)
  assert.deepEqual(counts, [1, 2])
})

test('rotation returns strictly decrease when both sides cost 0/15/30bp on identical fills', () => {
  const pool = rankedPool(rankingRows)
  const cases = [0, 0.15, 0.30].map(costPct => rotate(pool, { rebalanceThreshold: 1 }, { costPct }))
  const dates = r => r.trades.map(({ code, entryDate, exitDate }) => [code, entryDate, exitDate])
  assert.deepEqual(dates(cases[0]), dates(cases[1]))
  assert.deepEqual(dates(cases[0]), dates(cases[2]))
  const values = cases.map(r => r.equity.at(-1).v)
  assert.ok(values[0] > values[1] && values[1] > values[2])
  near(values[2] / values[0], ((1 - 0.003) / (1 + 0.003)) ** cases[0].trades.length)
})

test('rotation records a switch only if both opens are executable', () => {
  const pool = rankedPool(rankingRows.slice(0, 2), 1)
  pool[1].bars[3].v = 0
  const result = rotate(pool, { rebalanceThreshold: 1 })
  assert.equal(result.rotation.find(r => r.d === date(2)).action, 'switch')
  assert.equal(result.switchCount, 0)
  assert.deepEqual(result.trades.map(t => [t.code, t.reason]), [['A', '期末清算']])
})

test('rotation stop survives suspension and recovery before it can fill', () => {
  const bars = [
    bar(0, 100), bar(1, 100), bar(2, 90, 100), bar(3, 110, 110, 0),
    bar(5, 101, 75), bar(6, 100),
  ]
  const result = rotate([stock('A', bars)], {}, { stopLossPct: 10 })
  const stopped = result.trades.find(t => t.reason === '止损 -10%')
  assert.equal(stopped?.exitDate, date(5))
  assert.equal(stopped?.exitPrice, 75)
  assert.equal(result.equity.find(p => p.d === date(3)).v, 0.9)
})

test('rotation does not liquidate suspended positions at a stale close', () => {
  const a = [bar(0, 100), bar(1, 100), bar(2, 110, 100), bar(3, 500, 500, 0)]
  const result = rotate([stock('A', a)])
  assert.deepEqual(result.trades, [])
  near(result.equity.at(-1).v, 1.1)
  assertFinite(result)
})

test('rotation short and corrupt pools have finite equity and only eligible symbols can rank', () => {
  for (const length of [0, 1, 5]) {
    const bars = Array.from({ length }, (_, i) => i === 2 ? bar(i, 100, NaN, 0) : bar(i, 100))
    const result = rotate([stock('A', bars)], { historyN: 6 })
    assert.equal(result.equity.length, length)
    assert.ok(result.rotation.every(r => r.eligible.length === 0 && r.challenger === null))
    assert.deepEqual(result.trades, [])
    assertFinite(result)
  }
})
