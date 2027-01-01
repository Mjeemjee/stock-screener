const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const Module = require('node:module')
const ts = require('typescript')
function load(filename) {
  const source = path.join(__dirname, filename)
  const js = ts.transpileModule(fs.readFileSync(source, 'utf8'), {
    compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS },
  })
  const loaded = new Module(source, module)
  loaded._compile(js.outputText, source)
  return loaded.exports
}
const { encodeView, decodeView, parseSaved, DEFAULT_VIEW, rangePosition, moveOf } = load('screenView.ts')
const { filterAndSortHits, hitsToCsv } = load('screener.ts')

test('view supports precise Chinese search, sort, group and selected quote round trips', () => {
  const view = { ...DEFAULT_VIEW, strategy: 'momentum_breakout', q: '中国 + 医药 / A&B', market: 'HK',
    view: 'valuation', sort: 'pb_ratio', dir: 'asc', focus: 'HK.00001', move: 'flat', watch: true, scored: true }
  assert.deepEqual(decodeView(encodeView(view)), view)
  assert.equal(encodeView(DEFAULT_VIEW).toString(), '')
})
test('invalid or unrelated link values do not become data-source or layout settings', () => {
  const params = new URLSearchParams('market=us&view=none&scored=true&dir=bad&sort=__proto__&move=toString&data=https://example.com/&watch=true')
  assert.deepEqual(decodeView(params), DEFAULT_VIEW)
  const normal = { ...DEFAULT_VIEW, dir: 'asc' }
  assert.equal(encodeView(normal).toString(), '')
})
test('saved conditions ignore unparseable storage and do not restore an old stock or unrelated URL', () => {
  assert.deepEqual(parseSaved('not json'), [])
  assert.deepEqual(parseSaved('{}'), [])
  const items = [{name:'港股',search:'focus=HK.00001&market=HK&data=private'}, {name:'港股',search:'market=US'}, null, {name:'  ',search:''}]
  assert.deepEqual(parseSaved(JSON.stringify(items)), [{name:'港股',search:'market=HK'}])
})
test('52 week location rejects incomplete, reversed, or out of range observations', () => {
  const range = {lowest52weeks_price:10,highest52weeks_price:20,last_price:15}
  assert.equal(rangePosition(range), 50)
  assert.equal(rangePosition({...range,last_price:10}), 0)
  assert.equal(rangePosition({...range,last_price:20}), 100)
  for (const value of [null,NaN,1,21]) assert.equal(rangePosition({...range,last_price:value}), null)
  for (const value of [5,10,Infinity]) assert.equal(rangePosition({...range,highest52weeks_price:value}), null)
})
test('no quote is never classified as a flat session', () => {
  assert.deepEqual([1,0,-1,null,undefined,NaN].map(change_rate => moveOf({change_rate})), ['up','flat','down',null,null,null])
})
test('new risk, income and valuation columns sort in both directions with unavailable values last', () => {
  for (const key of ['volatility_20d_pct', 'drawdown_120d_pct', 'dividend_ratio_ttm','off_52w_high_pct','pb_ratio','pe_ttm_ratio','turnover']) {
    const hits = [null, -1, 2, NaN].map((n,i) => ({code:'HK.0000'+i, name:'test', [key]:n}))
    for(const [dir, expected] of [['asc',[1,2,0,3]],['desc',[2,1,0,3]]]) {
      assert.deepEqual(filterAndSortHits(hits, '', 'HK', key, dir).map(h=>hits.indexOf(h)), expected)
    }
  }
})
test('CSV carries price range, volatility and drawdown fields without replacing missing data', () => {
  const csv = hitsToCsv([{code:'US.F', name:'Name', last_price:2, drawdown_120d_pct:-17.68, risk_as_of:20261214}], 'test', '2026-12-15')
  const lines = csv.trim().split('\r\n')
  assert.ok(lines[0].includes('"low_52w","high_52w","off_52w_high_pct","volatility_20d_pct","drawdown_120d_pct","risk_as_of"'))
  assert.ok(lines[1].endsWith('"","","","","-17.68","20261214"'))
})

const { readRange, metricValue, matchesRanges, formatRange } = load('screenView.ts')
const { workspaceRoute, dividendMarket, evidenceChoice } = load('deskNav.ts')
test('metric bands use the visible decimal precision, inclusive bounds and absolute drawdown', () => {
  const min = readRange({ metric: 'yield', lower: '4.50', upper: '' })
  const max = readRange({ metric: 'drawdown', lower: '', upper: '20' })
  assert.equal(formatRange(min), '股息率 TTM ≥ 4.5%')
  assert.equal(formatRange(max), '120 日回撤幅度 ≤ 20%')
  const hit = { dividend_ratio_ttm: 4.499, drawdown_120d_pct: -20.001 }
  assert.equal(metricValue(hit, 'drawdown'), 20)
  assert.equal(matchesRanges(hit, [min, max]), true)
  assert.equal(matchesRanges({ ...hit, dividend_ratio_ttm: 4.49 }, [min, max]), false)
  assert.equal(matchesRanges({ ...hit, drawdown_120d_pct: -20.01 }, [min, max]), false)
  assert.equal(matchesRanges({ ...hit, drawdown_120d_pct: 0 }, [min, max]), true)
  for (const value of [null, undefined, NaN, Infinity, '5']) {
    assert.equal(matchesRanges({ ...hit, drawdown_120d_pct: value }, [max]), false)
  }
})
test('empty ranges, inverted intervals, invalid decimals and negative magnitudes are not applied', () => {
  for (const [lower,upper] of [['',''],['2','1'],['','-2'],['1.0001','3'],['NaN',''],['', '1e9']]) {
    assert.equal(typeof readRange({metric:'drawdown', lower, upper}), 'string')
  }
  assert.deepEqual(readRange({metric:'pe', lower:'-2', upper:'.5'}), {metric:'pe',lower:-2,upper:0.5})
  assert.equal(metricValue({ off_52w_high_pct:-12.36 }, 'offHigh'),12.36)
})
test('multiple ranges survive saves, URLs and reloads without hidden duplicates', () => {
  const view = { ...DEFAULT_VIEW, ranges: [{metric:'yield',lower:3.5,upper:null}, {metric:'pe',lower:0,upper:18}] }
  const params = encodeView(view)
  assert.deepEqual(decodeView(params), view)
  params.append('range','pe:2:4')
  params.append('range','__proto__:0:0')
  params.append('range','drawdown:-3:bad')
  assert.deepEqual(decodeView(params), view)
  const [saved] = parseSaved(JSON.stringify([{name:'test',search:params.toString()}]))
  assert.deepEqual(decodeView(new URLSearchParams(saved.search)), view)
})
test('a market choice switches related dividend rules, a direct strategy choice determines the market', () => {
  assert.equal(dividendMarket('value_dividend_hk'),'HK')
  assert.equal(dividendMarket('momentum_breakout'),null)
  assert.deepEqual(evidenceChoice('value_dividend_hk',{market:'US'}),{market:'US',strategy:'value_dividend_us'})
  assert.deepEqual(evidenceChoice('value_dividend_us',{strategy:'value_dividend_hk'}),{market:'HK',strategy:'value_dividend_hk'})
  assert.deepEqual(evidenceChoice('momentum_breakout',{market:'HK'}),{market:'HK'})
  assert.deepEqual(evidenceChoice('value_dividend_us',{version:'V1'}),{version:'V1'})
})
test('cross-page navigation carries only evidence fields and keeps lab markets distinct', () => {
  const source = new URLSearchParams('strategy=low_vol_quality_trend&market=HK&version=x&horizon=60&data=private&q=private')
  assert.equal(workspaceRoute('/validation','/tracking','',source), '/validation?market=HK&horizon=60&strategy=low_vol_quality_trend&version=x')
  assert.equal(workspaceRoute('/tracking','/validation','',source), '/tracking?market=HK&horizon=60&strategy=low_vol_quality_trend&version=x')
  assert.equal(workspaceRoute('/lab/evolution','/tracking','',source),'/lab/evolution?market=HK')
  assert.equal(workspaceRoute('/tracking','/lab/evolution','?market=US&section=2'),'/tracking?market=US')
  assert.equal(workspaceRoute('/methods','/validation','',source),'/methods')
  assert.equal(workspaceRoute('/validation','/','',new URLSearchParams('strategy=A')), '/validation?strategy=A&horizon=20')
  assert.equal(workspaceRoute('/tracking','/tracking','?horizon=60',source),'/tracking?horizon=60')
})
