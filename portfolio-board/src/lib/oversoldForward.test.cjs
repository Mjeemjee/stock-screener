const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const Module = require('node:module')
const ts = require('typescript')

const filename = path.resolve(__dirname, 'oversoldForward.ts')
const mod = new Module(filename, module)
mod._compile(ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS },
}).outputText, filename)
const { day, signed, relative, isStudy, position, variants } = mod.exports

function empty() {
  const accounts = {}, risk = {}
  const account = { balance: null, fees: null, return_pct: null, missing: [] }
  for (const [k, v] of Object.entries(variants)) {
    for (const name of [k,v.base]) {
      accounts[name] = { horizon: v.horizon, wait: v.wait, periods: [], log: [], normal: account, stress: account,
        matched: account, completed: 0, unknown: 0, beat_original: 0, beat_spy: 0, beat_both: 0 }
      risk[name] = { drawdown_pct: null, missing_days: 0, observed: 0 }
    }
  }
  risk.SPY = { ...risk.S20 }
  return { schema: 1, version: 'oversold-forward-v1', generated_at: '2026-12-20T10:15:00.000000+00:00',
    through: 20261218, start: null, spy_pct: null, signals: [], attempts: [], accounts, risk, observations: [],
    rules: { cost_bps: 15, stress_bps: 30, capital: 10000, paired_min: 30 } }
}

test('An unavailable comparison stays blank, even when the other side is positive', () => {
  assert.equal(day(20261221), '2026-12-21')
  assert.equal(signed(null), '—')
  assert.equal(signed(-0.0004), '0.00%')
  assert.equal(signed(relative(1, 3), ' 点'), '-2.00 点')
  assert.equal(relative(null, 5), null)
  assert.equal(relative(1.5, null), null)
})
test('No historic assumptions or partial account schema accepted', () => {
  assert.ok(isStudy(empty()))
  for (const value of [null, undefined, {}, [], { ...empty(), start: 20261218 }, { ...empty(), accounts: {} },
    { ...empty(), signals: [{}] }, { ...empty(), spy_pct: NaN }, { ...empty(), rules: {} }]) {
    assert.equal(isStudy(value), false)
  }
  const d = empty()
  d.accounts.SM60.unknown = 3
  assert.equal(isStudy(d), false)
})
test('Missing inputs, no eligible stocks, a pending buy and the five-session break are different', () => {
  const r = empty()
  assert.equal(position(r, 'S20').state, '等待名单')
  r.signals.push({})
  r.accounts.S20.log = ['unknown']
  r.accounts.SM60.log = ['no_signal']
  assert.equal(position(r, 'S20').state, '无法判定')
  assert.equal(position(r, 'SM60').state, '仅配置 SPY')
  const p = { state:'planned', entry:20261221, exit:20270319, eligible:20270329, portfolio:{legs:[{code:'US.TEST'},{code:'US.SPY'}]} }
  r.accounts.SM60W.periods.push(p)
  assert.equal(position(r, 'SM60W').state, '等待开盘')
  assert.equal(position(r, 'SM60W').exposure, 10)
  p.state = 'closed'
  r.through = p.exit
  assert.equal(position(r, 'SM60W').state, '等待下一轮')
  r.through = p.eligible
  assert.equal(position(r, 'SM60W').state, '仅配置 SPY')
})
