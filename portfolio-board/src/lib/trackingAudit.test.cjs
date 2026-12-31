const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const Module = require('node:module')
const ts = require('typescript')

function load(name, dependencies = {}) {
  const filename = path.resolve(__dirname, name + '.ts')
  const mod = new Module(filename, module)
  mod.require = id => dependencies[id] ?? require(id)
  mod._compile(ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
    compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS },
  }).outputText, filename)
  return mod.exports
}

const validation = load('validation')
const { auditTracking, hasNweSuspension, isNweSuspended, NWE_SUSPENSION } =
  load('trackingAudit', { './validation': validation })
const { isTrackingData } = load('tracking', { './priceAudit':load('priceAudit') })
const { chartPeriods, tradeMarkers } = load('candles')
const { computeRerankAttribution } = load('attribution', { './validation': validation })

const config = { market: 'US', strategy_id: 'momentum_breakout', strategy_version: 'v1', horizon: 5 }
const holding = (code='US.NWE', net=3) => ({
  code, status: 'matured', return_pct: net, entry_price: 82.875, exit_price: 85.65,
})
const basket = (...holdings) => ({
  count: holdings.length, known_count: holdings.length, holdings, complete: true,
  return_pct: holdings.reduce((sum,h) => sum+h.return_pct,0)/holdings.length,
})
function row(id, selected, original=basket(holding('US.B',2)), overrides={}) {
  return { ...config, strategy_name: '动量突破', snapshot_id: id, prospective: true,
    scheduled_entry_date: 20261109, scheduled_exit_date: 20261116,
    entry_date: 20261109, exit_date: 20261116, original_rank_known: true, benchmark_pct: 1,
    baskets: {selected, original}, ...overrides }
}
const summary = { ...config, cohorts: 1, matured_pairs: 1, mean_selected_pct: 3,
  mean_original_pct: 2, mean_benchmark_pct: 1, mean_delta_pp: 1 }
function fixture(evaluations) {
  return { schema_version: 1, generated_at: '2026-12-31T00:00:00Z',
    protocol: { top_n: 10, horizons: [5,20,60], cost_bps_per_side: 15 },
    securities: {}, appearances: {}, history_refresh: {needed:0, fetched:0, failed:[], budget_excluded:0},
    archives: evaluations.map((r,i) => ({
      id: r.snapshot_id, generated_at: '2026-10-01T00:00:00Z',
      frozen_at: new Date(Date.parse('2026-10-01T00:00:00Z') + i*1000).toISOString(),
      provenance: r.prospective ? 'prospective' : 'historical_import',
      strategy_version: r.strategy_version, complete_candidates: true, candidate_count: 5,
    })), evaluations, summary: [{...summary}] }
}

const freeze = value => {
  if (value && typeof value === 'object' && !Object.isFrozen(value)) {
    Object.freeze(value)
    for (const child of Object.values(value)) freeze(child)
  }
  return value
}

test('source and effective date match the former NorthWestern security', () => {
  assert.match(NWE_SUSPENSION.source, /^https:\/\/www\.sec\.gov\/Archives\/edgar\/data\/1993004\/000199300426000072\/nwe-20261113\.htm$/)
  assert.equal(isNweSuspended('US.NWE',20261113), false)
  assert.equal(isNweSuspended('US.NWE',null), false)
  assert.equal(isNweSuspended('US.NWE',20261116), true)
  assert.equal(isNweSuspended('US.NWE',20270105), true)
  for (const c of ['US.HZN','US.BKH','US.NWEX','HK.00100']) assert.equal(isNweSuspended(c,20261116), false)
})

test('ticker reuse on a later listing cannot suppress unrelated new holdings', () => {
  const fresh=row('later',basket(holding()),undefined,{
    scheduled_entry_date:20270104,entry_date:20270104,exit_date:20270111,
  })
  assert.equal(hasNweSuspension(fresh),false)
})

test('preserves the original ledger and legitimate buy, removes sell marker and entire basket grade', () => {
  const raw = freeze(fixture([row('a',basket(holding(),holding('US.A',50)))]))
  const view = auditTracking(raw)
  const first = view.evaluations[0]
  const selected = first.baskets.selected
  assert.equal(hasNweSuspension(first), true)
  assert.equal(isTrackingData(view), true)
  assert.equal(raw.evaluations[0].baskets.selected.holdings[0].exit_price,85.65)
  assert.deepEqual(selected.holdings[0], {code:'US.NWE', status:'missing_exit', return_pct:null, entry_price:82.875})
  assert.equal(first.baskets.original,raw.evaluations[0].baskets.original)
  assert.equal(first.benchmark_pct,1)
  assert.equal(selected.holdings[1],raw.evaluations[0].baskets.selected.holdings[1])
  assert.deepEqual([selected.count,selected.known_count,selected.complete,selected.return_pct],[2,1,false,null])
  const period = chartPeriods(view.evaluations,'US.NWE')[0]
  const bars = [[20261109,82.875,83,81,82,123],[20261116,85.65,86,84,85,123]]
  assert.deepEqual(tradeMarkers(period,'US.NWE',bars).markers.map(m => m.kind),['buy'])
  assert.deepEqual(view.summary[0],{...summary,matured_pairs:0,mean_selected_pct:null,mean_original_pct:null,
    mean_benchmark_pct:null,mean_delta_pp:null})
  assert.equal(view.archives,raw.archives)
  assert.equal(auditTracking(view),view)
})

test('invalid entry has no price, grade or markers even if the vendor supplies both fills', () => {
  const d = fixture([row('a',basket(holding('US.A')),basket(holding()),{
    entry_date:20261116,scheduled_entry_date:20261116,exit_date:20261123,scheduled_exit_date:20261123,
  })])
  const v = auditTracking(d)
  assert.deepEqual(v.evaluations[0].baskets.original.holdings[0],
    {code:'US.NWE',status:'missing_entry',return_pct:null})
  assert.equal(v.evaluations[0].baskets.selected,d.evaluations[0].baskets.selected)
  assert.equal(v.summary[0].matured_pairs,0)
  assert.equal(validation.validationGroups(v).groups[0].periods[0].state,'missing')
})

test('valid earlier trades, unrelated instruments, pending dates and zero-cash no-trades survive', () => {
  const earlier = row('before',basket(holding()),undefined,{
    entry_date:20261106,scheduled_entry_date:20261106,exit_date:20261113,scheduled_exit_date:20261113,
  })
  const planned = row('open',basket({code:'US.NWE',status:'pending',entry_price:85,return_pct:null}),undefined,{exit_date:null})
  const d=fixture([earlier,planned,row('cash',basket({code:'US.NWE',status:'no_trade',return_pct:0})),
    row('other',basket(holding('US.HZN'))),row('other-market',basket(holding()),undefined,{market:'HK'})])
  assert.equal(auditTracking(d),d)
  assert.ok(d.evaluations.every(r => !hasNweSuspension(r)))
})

test('suspension applies to later fills on both rankings, including a zero-return priced trade', () => {
  const d = fixture([row('a',basket(holding('US.NWE', 0)),basket(holding('US.NWE',-6)),{
    exit_date:20261123,scheduled_exit_date:20261123,
  })])
  const v=auditTracking(d)
  for (const b of Object.values(v.evaluations[0].baskets)) {
    assert.equal(b.complete,false)
    assert.equal(b.known_count,0)
    assert.equal(b.holdings[0].status,'missing_exit')
    assert.equal(b.holdings[0].exit_price,undefined)
    assert.equal(b.return_pct,null)
  }
  assert.equal(v.summary[0].matured_pairs,0)
})

test('already missing stays unavailable, newly discovered second gap does not inflate known count', () => {
  const b=basket(holding(),{code:'US.A',status:'missing_exit',return_pct:null},holding('US.B',1))
  Object.assign(b,{known_count:2,complete:false,return_pct:null})
  const d=fixture([row('a',b)])
  const view=auditTracking(d)
  assert.equal(view.evaluations[0].baskets.selected.known_count,1)
  assert.equal(auditTracking(view),view)
  const missing = basket({code:'US.NWE',status:'missing_entry',return_pct:null})
  Object.assign(missing,{known_count:0,complete:false,return_pct:null})
  const preexisting=fixture([row('b',missing)])
  assert.equal(hasNweSuspension(preexisting.evaluations[0]),true)
  assert.equal(auditTracking(preexisting),preexisting)
})

test('same-opening duplicate cannot replace first missing observation, and all paired means are recomputed', () => {
  const clean=(id,start,end,net,base,index,more={})=>row(id,basket(holding('US.A',net)),basket(holding('US.B',base)),{
    entry_date:start,scheduled_entry_date:start,exit_date:end,scheduled_exit_date:end,benchmark_pct:index,...more,
  })
  const d=fixture([row('first',basket(holding())),clean('late',20261109,20261116,90,78,75),
    clean('overlap',20261110,20261117,7,5,2),clean('next',20261116,20261123,-1,-2,-5),
    clean('no-index',20261123,20261130,100,5,null),
    clean('import',20261118,20261125,50,5,1,{prospective:false}),
    clean('other',20261109,20261116,100,90,50,{strategy_version:'v2'})])
  d.evaluations.reverse()
  d.summary.push({...summary,strategy_version:'v2'})
  const v=auditTracking(freeze(d))
  assert.deepEqual(v.summary[0],{...summary,cohorts:4,matured_pairs:2,mean_selected_pct:3,
    mean_original_pct:1.5,mean_benchmark_pct:-1.5,mean_delta_pp:1.5})
  assert.equal(v.summary[1],d.summary[1])
  const g=validation.validationGroups(v).groups.find(g=>g.version==='v1')
  assert.equal(g.duplicates,1)
  assert.equal(g.periods[0].row.snapshot_id,'first')
  assert.equal(g.periods[0].state,'missing')
  assert.equal(g.separated.net,null)
  assert.equal(g.all.net,v.summary[0].mean_selected_pct)
})

test('historical import is displayed safely but does not change prospective summaries', () => {
  const d=fixture([row('old',basket(holding()),undefined,{prospective:false})])
  const v=auditTracking(d)
  assert.equal(v.evaluations[0].baskets.selected.return_pct,null)
  assert.equal(v.summary,d.summary)
})

test('projection and validation agree across the public tracking snapshot', () => {
  const filename=process.env.VALIDATION_SNAPSHOT || path.join(__dirname,'../../public/data/tracking.json')
  const raw=JSON.parse(fs.readFileSync(filename,'utf8'))
  const prior=JSON.stringify(raw)
  const v=auditTracking(raw)
  assert.equal(isTrackingData(v),true)
  assert.equal(auditTracking(v),v)
  assert.equal(JSON.stringify(raw),prior)
  const {groups,invalid}=validation.validationGroups(v)
  assert.equal(invalid,0)
  assert.equal(groups.length,v.summary.length)
  for (const g of groups) {
    const item=v.summary.find(s=>s.strategy_id===g.strategy && s.market===g.market &&
      s.horizon===g.horizon && s.strategy_version===g.version)
    const pairs=g.periods.filter(p=>p.state==='complete')
    assert.equal(item.cohorts,g.periods.length)
    assert.equal(item.matured_pairs,pairs.length)
    const mean=fn=>pairs.length ? pairs.reduce((sum,p)=>sum+fn(p.row),0)/pairs.length : null
    for (const [key,expected] of Object.entries({
      mean_selected_pct:mean(r=>r.baskets.selected.return_pct),mean_original_pct:mean(r=>r.baskets.original.return_pct),
      mean_benchmark_pct:mean(r=>r.benchmark_pct),
      mean_delta_pp:mean(r=>r.baskets.selected.return_pct-r.baskets.original.return_pct),
    })) {
      if (expected===null) assert.equal(item[key],null)
      else assert.ok(Math.abs(item[key]-expected)<1e-8)
    }
  }
  const caseId='e75a120bfff459b3de0ebc85'
  const first=v.evaluations.find(r=>r.snapshot_id===caseId && r.market==='US' &&
    r.strategy_id==='momentum_breakout' && r.horizon===5)
  if (first) {
    const h=first.baskets.selected.holdings.find(h=>h.code==='US.NWE')
    assert.equal(h.status,'missing_exit')
    assert.equal(h.return_pct,null)
    assert.equal(h.exit_price,undefined)
    const group=groups.find(g=>g.strategy===first.strategy_id && g.market==='US' &&
      g.horizon===5 && g.version===first.strategy_version)
    const period=group.periods.find(p=>p.entry===20261109)
    assert.equal(period.state,'missing')
    assert.equal(period.separated,false)
    const attributed=computeRerankAttribution(v,{strategyId:first.strategy_id,market:'US',horizon:5,version:first.strategy_version})
    assert.equal(attributed.maturePeriods,group.periods.filter(p=>p.row.baskets.selected.complete && p.row.baskets.original.complete).length)
  }
})
