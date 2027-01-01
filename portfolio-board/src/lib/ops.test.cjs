const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const ts = require('typescript')

require.extensions['.ts'] = (mod, filename) => mod._compile(ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS },
}).outputText, filename)
const { buildOpsSummary, labCountdown } = require('./ops.ts')
delete require.extensions['.ts']

const now = Date.parse('2026-12-14T04:00:00Z')
const generated_at = '2026-12-12T01:00:00Z'
const summarize = data => buildOpsSummary(data, now)
const rules = { checkpoints: [20, 40, 60], worst_period_floor_pct: -10 }
const trial = (id, status, due, worst, fields = {}) => ({ id, name: id, market: 'HK', status,
  metrics: { due, paired: due - 2, worst_period_pct: worst }, ...fields })

function basket(value, missing = []) {
  return { count: 1, known_count: value === null ? 0 : 1, complete: value !== null, return_pct: value,
    holdings: missing.map(code => ({ code, status: 'missing_exit', return_pct: null })) }
}

function evaluation(id, entry, exit, selected = 3, fields = {}) {
  return { snapshot_id: id, strategy_id: 'momentum_breakout', strategy_name: '动量突破', market: 'US', strategy_version: 'v2',
    horizon: 5, prospective: true, scheduled_entry_date: entry, scheduled_exit_date: exit, entry_date: entry, exit_date: exit,
    baskets: { selected: basket(selected), original: basket(1) }, benchmark_pct: 2, ...fields }
}

function history(evaluations) {
  return { generated_at, evaluations, archives: evaluations.map((row, index) => ({
    id: row.snapshot_id, strategy_version: row.strategy_version, frozen_at: `2026-10-${String(index + 1).padStart(2, '0')}T18:00:00Z`,
    provenance: row.prospective ? 'prospective' : 'historical_import',
  })) }
}

test('reports independently unavailable sources and degrades empty payloads', () => {
  const summary = summarize({ screener: null, tracking: [], lab: { generated_at, trials: [] },
    research: { programs: [] }, longResearch: { generated_at, cohorts: [] } })
  assert.deepEqual(summary.sources.map(s => s.state), ['unavailable', 'unavailable', 'current', 'unknown', 'current', 'unavailable', 'unavailable'])
  assert.deepEqual(summary.labCountdowns, [])
  assert.deepEqual(summary.researchStatus.parents, [])
  assert.deepEqual(summary.longHorizon.blockers, [])
  assert.deepEqual(summary.trackingOverview.overview, [])
  assert.doesNotThrow(() => summarize({ tracking: { evaluations: [null, {}, { prospective: true, strategy_id: {} }] } }))
})

test('uses Hong Kong calendar days, crossing the threshold at four days', () => {
  const summary = summarize({ screener: { generated_at: '2026-12-10T16:00:00Z' }, lab: { generated_at: '2026-12-10T15:59:59Z' },
    tracking: { generated_at: '2026-12-14T05:00:00Z' }, research: { generated_at: '2026-12-12 01:00:00' } })
  assert.equal(summary.referenceDay, '2026-12-14')
  assert.deepEqual(summary.sources.slice(0, 4).map(s => [s.ageDays, s.state]), [[3, 'current'], [0, 'future'], [4, 'stale'], [null, 'unknown']])
  assert.ok(summary.triggers.some(t => t.id === 'source-lab' && t.severity === 'warning'))
})

test('reports a failed scan and distinct HK and US fundamental conditions', () => {
  const summary = summarize({ screener: { generated_at, data_quality: { failed_batches: 2, coverage_pct: 97 },
    fundamentals: { status: 'ok', quote_mode: 'intraday_reference', intraday_reference_count: 12 },
    us_fundamentals: { status: 'unavailable', candidate_verified_pct: 43.5 } } })
  assert.equal(summary.scan.coveragePct, 97)
  assert.equal(summary.scan.fundamentals[1].verifiedPct, 43.5)
  assert.equal(summary.triggers[0].id, 'scan-batches')
  assert.equal(summary.triggers.find(t => t.id === 'f10-HK').severity, 'monitor')
  assert.equal(summary.triggers.find(t => t.id === 'f10-US').severity, 'warning')
})

test('accepts legacy F10 fields and the strategy-level fallback', () => {
  const summary = summarize({ screener: { generated_at, strategies: [{ meta: { id: 'value_dividend_hk',
    fundamentals: { status: 'ok', requested_count: 20, verified_count: 15, dividend_available_count: 7 } } }] } })
  const [hk, us] = summary.scan.fundamentals
  assert.equal(hk.verifiedPct, 75)
  assert.equal(hk.dividends, 7)
  assert.equal(hk.intradayCount, null)
  assert.equal(us.state, 'unknown')
})

test('advances lab by due windows and resumes after recorded reviews', () => {
  const first = labCountdown(trial('a', 'testing', 15, -10), rules)
  assert.deepEqual([first.paired, first.due, first.nextCheckpoint, first.remaining, first.progressPct, first.floorBreached], [13, 15, 20, 5, 75, false])
  const second = labCountdown(trial('b', 'testing', 23, -10.001, { assessments: [{ checkpoint: 20 }] }), rules)
  assert.deepEqual([second.nextCheckpoint, second.remaining, second.floorBreached], [40, 17, true])
  assert.ok(Math.abs(second.progressPct - 57.5) < 1e-10)
  assert.equal(labCountdown(trial('c', 'testing', 44, -8, { last_checkpoint: 40 }), rules).nextCheckpoint, 60)
  assert.equal(labCountdown(trial('d', 'testing', 61, -8, { last_checkpoint: 60 }), rules).nextCheckpoint, null)
})

test('caps overdue progress, flags risk and queued reviews, and skips inactive countdowns', () => {
  const summary = summarize({ lab: { generated_at, policy: rules,
    trials: [trial('a', 'testing', 26, -11), trial('b', 'review', 20, -5, { last_checkpoint: 20 }), trial('c', 'paused', 8, -12)] } })
  assert.deepEqual(summary.labCountdowns.map(r => [r.id, r.remaining, r.progressPct]), [['a', 0, 100]])
  assert.deepEqual(summary.triggers.filter(t => t.target === '/lab').map(t => [t.id, t.severity]),
    [['floor-a', 'blocker'], ['checkpoint-a', 'warning'], ['checkpoint-b', 'warning']])
  assert.equal(labCountdown({ metrics: { paired: '5', due: -1 } }, {}).remaining, null)
})

test('extracts exact codes across long-horizon baskets once per due cohort', () => {
  const complete = { complete: true, return_pct: 0 }
  const summary = summarize({ longResearch: { generated_at, cohorts: [
    { id: 'us', market: 'US', due: true, exit_date: 20261119, benchmark_pct: 0,
      baskets: { combined: basket(null, ['US.TTMI']), momentum: complete, liquidity: basket(null, ['US.TTMI']) } },
    { id: 'hk', market: 'HK', due: true, benchmark_pct: null,
      baskets: { combined: complete, momentum: complete, liquidity: basket(null, ['HK.00826']) } },
    { id: 'pending', market: 'HK', due: false, baskets: { combined: basket(null, ['HK.00001']) } },
  ] } })
  assert.equal(summary.longHorizon.due, 2)
  assert.deepEqual(summary.longHorizon.blockers.map(b => [b.id, b.codes, b.benchmarkMissing]),
    [['us', ['US.TTMI'], false], ['hk', ['HK.00826'], true]])
  assert.ok(summary.triggers.some(t => t.id === 'long-gap-HK' && t.detail.includes('HK.00826')))
})

test('keeps missing benchmark separate from exact equity codes', () => {
  const complete = { complete: true, return_pct: 1 }
  const summary = summarize({ longResearch: { generated_at, cohorts: [{ id: 'index', market: 'HK', due: true,
    baskets: { combined: complete, momentum: complete, liquidity: complete } }] } })
  const [blocker] = summary.longHorizon.blockers
  assert.equal(blocker.benchmarkMissing, true)
  assert.deepEqual(blocker.codes, [])
  assert.deepEqual(blocker.incomplete, [])
})

test('evaluates parent triggers precisely at 50 percent and preserves signed deltas', () => {
  const summary = summarize({ research: { generated_at, programs: [
    { id: 'a', market: 'US', metrics: { signal_rate: .49, mean_delta_pp: 2, lower_delta_pp: -1 } },
    { id: 'b', market: 'HK', metrics: { signal_rate: .5 } },
    { id: 'c', market: 'HK', parent_id: 'b', metrics: { signal_rate: 0 } }, { id: 'd', market: 'HK' },
  ] } })
  assert.deepEqual(summary.researchStatus.parents.map(p => [p.id, p.signalBlocked, p.meanDelta, p.lowerDelta]),
    [['a', true, 2, -1], ['b', false, null, null], ['d', false, null, null]])
})

test('normalizes DeepSeek enums, legacy abort reasons, and numerical diagnostics only', () => {
  const privateText = 'sk-do-not-copy-credentials'
  const summary = summarize({ research: { model_connected: true, model_research: { max_calls: 6, calls: [
    { at: '2026-12-10T06:00:00Z', status: 'incomplete', provider_status: 'failed', abort_reason: 'timeout',
      attempts: 2, max_output_tokens: 4096, usage: { output_tokens: 0, arbitrary: privateText } },
    { at: '2026-12-11T06:00:00Z', status: 'incomplete', incomplete_details: { reason: 'max_output_tokens' },
      provider_status: privateText, raw_error: privateText },
    { status: 'completed' },
  ] } } })
  const { deepSeek } = summary.researchStatus
  assert.equal(deepSeek.connection, 'verified')
  assert.equal(deepSeek.incompleteCalls, 2)
  assert.deepEqual(deepSeek.calls.slice(0, 2).map(c => [c.providerStatus, c.abortReason, c.usage.outputTokens]),
    [['unknown', 'max_output_tokens', null], ['failed', 'timeout', 0]])
  assert.doesNotMatch(JSON.stringify(deepSeek), /sk-do-not-copy/)
})

test('retains the earliest due window, withholds strict stats when it is missing, and computes signed full delta', () => {
  const rows = [
    evaluation('gap', 20261102, 20261109, null),
    evaluation('duplicate', 20261102, 20261109, 99),
    evaluation('overlap', 20261103, 20261110, 0),
    evaluation('next', 20261109, 20261116, -2),
  ]
  const original = history(rows)
  const before = structuredClone(original)
  const [group] = summarize({ tracking: original }).trackingOverview.overview
  assert.deepEqual(original, before)
  assert.deepEqual([group.all.complete, group.all.missing, group.all.net, group.all.excess, group.all.delta], [2, 1, -1, -3, -2])
  assert.deepEqual([group.separated.complete, group.separated.missing, group.separated.net, group.separated.excess, group.separated.delta],
    [1, 1, null, null, null])
})

test('attributes only the latest prospective version and 5 or 20 day horizons', () => {
  const rows = [
    evaluation('old', 20261102, 20261109, 12, { strategy_version: 'v1', strategy_id: 'legacy' }),
    evaluation('new', 20261102, 20261109, 3),
    evaluation('new20', 20261102, 20261130, 4, { horizon: 20 }),
    evaluation('new60', 20261102, 20261211, 5, { horizon: 60 }),
    evaluation('archive', 20261103, 20261110, 99, { strategy_version: 'v3', prospective: false }),
  ]
  const tracking = summarize({ tracking: history(rows) }).trackingOverview
  assert.equal(tracking.version, 'v2')
  assert.equal(tracking.archiveCount, 5)
  assert.equal(tracking.prospectiveCount, 4)
  assert.deepEqual(tracking.overview.map(g => [g.horizon, g.separated.delta, g.separated.excess]), [[5, 2, 1], [20, 3, 2]])
})

test('ranks five missing-price codes by deduplicated due windows with a stable tie break', () => {
  const r1 = evaluation('a', 20261102, 20261109, null, { benchmark_pct: null,
    baskets: { selected: basket(null, ['US.X', 'US.F', 'US.E']), original: basket(null, ['US.X', 'US.A', 'US.B', 'US.C']) } })
  const r2 = evaluation('b', 20261109, 20261116, null, { baskets: { selected: basket(null, ['US.X', 'US.C']), original: basket(1) } })
  const pending = evaluation('pending', 20261110, 20261117, null, { exit_date: null,
    baskets: { selected: basket(null, ['US.Z']), original: basket(1) } })
  const tracking = summarize({ tracking: history([r1, r2, pending]) }).trackingOverview
  assert.equal(tracking.missingWindows, 2)
  assert.equal(tracking.missingBenchmark, 1)
  assert.deepEqual(tracking.hotspots.map(h => [h.code, h.periods]), [['US.C', 2], ['US.X', 2], ['US.A', 1], ['US.B', 1], ['US.E', 1]])
})


test('new experiments and partial regional outages cannot masquerade as a complete scan',()=>{
  const summary=summarize({screener:{generated_at,market_health:{
    HK:{included:false,status:'missing',last_success:generated_at},US:{included:true,status:'current',last_success:generated_at}}},
    evolution:{generated_at},oversold:{generated_at}})
  const hk=summary.experiments.marketStatus.find(x=>x.m==='HK')
  assert.equal(hk.missing,true)
  assert.equal(hk.lastSuccess,generated_at)
  assert.equal(hk.ready,null)
  assert.equal(summary.experiments.forward,null)
  for (const id of ['adaptive-invalid','oversold-invalid','scan-HK']) assert.ok(summary.triggers.some(x=>x.id===id))
  assert.equal(summary.triggers.some(x=>x.id==='scan-US'),false)
})
test('the operations panel separately surfaces stale, absent, and misaligned research',()=>{
  const site=summarize({oversold:{generated_at:'2026-11-30T00:00:00Z'}})
  assert.equal(site.sources.find(x=>x.source==='oversold').state,'stale')
  assert.equal(site.sources.find(x=>x.source==='evolution').state,'unavailable')
  if(process.env.EVOLUTION_SNAPSHOT){
    const evolution=JSON.parse(fs.readFileSync(process.env.EVOLUTION_SNAPSHOT,'utf8'))
    const report=summarize({evolution,tracking:{generated_at:'2026-01-01T01:00:00Z'}})
    assert.ok(report.triggers.some(x=>x.id==='evolution-lag'))
    assert.ok(report.experiments.marketStatus.every(x=>x.ready!==null))
  }
})


test('a verified issuer event explains its window only, never hiding missing prices or an index',()=>{
  const id='a'.repeat(24)
  const r=evaluation(id,20261208,20261215,null,{baskets:{selected:basket(null,['US.OGN']),original:basket(1)}})
  const link={snapshot_id:id,strategy_id:r.strategy_id,horizon:5,code:'US.OGN',first:20261211,
    filing:'https://www.sec.gov/Archives/edgar/data/1821825/000119312526493929/d269449d8k.htm'}
  function check(changes={}) {
    return summarize({tracking:{...history([r]),history_refresh:{event_gaps:[{...link,...changes}]}}}).trackingOverview
  }
  assert.equal(check().eventOnly,1)
  assert.equal(check().unpriced,0)
  assert.equal(check().missingWindows,1)
  assert.equal(check().companyEvents[0].code,'US.OGN')
  for(const fields of [{first:20261216},{horizon:20},{strategy_id:'wrong'},{filing:'https://example.com/'}]){
    assert.equal(check(fields).eventOnly,0)
    assert.equal(check(fields).unpriced,1)
  }
  r.benchmark_pct=null
  assert.equal(check().unpriced,1)
  r.benchmark_pct=0
  r.baskets.original=basket(null,['US.LOAR'])
  assert.equal(check().unpriced,1)
  assert.deepEqual(check().hotspots,[{code:'US.LOAR',periods:1}])
})

function poolData(){
  const expected=20261211
  const pool={expected,stocks:1,current:1,last:expected,index:expected}
  const hygiene={version:1,status:'available',series:4,bars:402,split_symbols:0,split_codes:[],
    single_day_spikes:0,intraday_moves:1,violations:0,
    markets:{HK:{...pool},US:{...pool}},sha256:{'hk.json':'a'.repeat(64),'us.json':'b'.repeat(64),'index.json':'c'.repeat(64)}}
  return {tracking:{generated_at,settled_through:{HK:expected,US:expected},history_refresh:{hygiene}}}
}
test('the audit dates belong to the tracked pools, never the time of the latest job',()=>{
  const input=poolData()
  const ok=summarize(input)
  assert.equal(ok.pool.bars,402)
  assert.ok(!ok.triggers.some(x=>x.id.startsWith('pool-')))
  const check=input.tracking.history_refresh.hygiene
  check.markets.HK.index=20261210
  const late=summarize(input)
  assert.equal(late.pool.late,true)
  assert.ok(late.triggers.some(x=>x.id==='pool-lag'))
  check.markets.HK.index=20261211
  check.markets.US={...check.markets.US,stocks:2}
  check.series=5
  assert.ok(summarize(input).pool.late)
  check.split_symbols=1
  check.split_codes=['US.TST']
  assert.ok(summarize(input).triggers.some(x=>x.id==='pool-issues'))
})
test('bad or missing public pool summaries never become clean results',()=>{
  for (const patch of [v=>v.markets.US.index=20270230,v=>v.markets.HK.expected=20261210,v=>v.bars=-2,
    v=>v.sha256['hk.json']='secret',v=>delete v.markets.HK,v=>v.split_codes=['<div>'],v=>v.series=3,
    v=>v.markets.US.current=2,v=>v.markets.US.last=20270101]){
    const input=poolData()
    patch(input.tracking.history_refresh.hygiene)
    assert.equal(summarize(input).pool,null)
  }
  assert.equal(summarize({tracking:{generated_at}}).pool,null)
})
test('count only verified official fallback fills, including complete Tencent pairs',()=>{
  const r=evaluation('x',20261005,20261012)
  const fill={code:'US.TST',entry_price:100,exit_price:102,status:'matured',return_pct:(1.02*.9985/1.0015-1)*100,
    price_evidence:{source:'tencent_us_daily',symbol:'US.TST',provider_symbol:'TST.N',currency:'USD',
      original_entry_price:100,raw_entry_price:100,raw_exit_price:102,adjusted_entry:100,adjusted_exit:102,
      entry_date:20261005,exit_date:20261012,dividends:[],basis:'raw_open_pair',series_hash:'b'.repeat(64)}}
  r.baskets.selected.holdings=[fill]
  const count=()=>summarize({tracking:{...history([r]),protocol:{cost_bps_per_side:15}}}).trackingOverview.receiptCount
  assert.equal(count(),1)
  fill.price_evidence.provider_symbol='TST'
  assert.equal(count(),0)
  fill.price_evidence.source='yahoo_chart'
  assert.equal(count(),1)
})
test('late corporate news points only at the actual sealed leg and never changes a result',()=>{
  const id='e'.repeat(24),r=evaluation(id,20261022,20261119,2,{horizon:20})
  r.baskets.original.holdings=[{code:'US.BKH',status:'matured',return_pct:1.62}]
  const note={snapshot_id:id,strategy_id:r.strategy_id,horizon:20,code:'US.BKH',first:20261116,side:'original',
    entry:r.entry_date,exit:r.exit_date,filing:'https://www.sec.gov/Archives/edgar/data/1/2/doc.htm'}
  const notes=(extra={})=>summarize({tracking:{...history([r]),history_refresh:{event_reviews:[{...note,...extra}]}}}).trackingOverview.reviews
  const before=JSON.stringify(r)
  assert.equal(notes()[0].dividend,true)
  assert.equal(notes()[0].period,id+':momentum_breakout:20:original')
  for(const o of [{entry:20261023},{exit:20261118},{side:'selected'},{filing:'https://example.com'},{code:'US.NEW'}]){
    assert.equal(notes(o).length,0)
  }
  assert.equal(before,JSON.stringify(r))
})
