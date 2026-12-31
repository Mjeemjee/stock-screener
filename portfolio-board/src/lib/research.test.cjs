const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const Module = require('node:module')
const ts = require('typescript')
require.extensions['.ts'] = (mod, file) => mod._compile(ts.transpileModule(fs.readFileSync(file, 'utf8'), {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS },
}).outputText, file)
const filename = path.join(__dirname, 'research.ts')
const compiled = ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS },
}).outputText
const loaded = new Module(filename, module)
loaded.filename = filename
loaded._compile(compiled, filename)
delete require.extensions['.ts']
const { isResearchData, parseProposal, formula, validExpression, validResearchCard, formatCallDiagnostics } = loaded.exports
const actual = JSON.parse(fs.readFileSync(path.join(__dirname, '../../public/data/research.json'), 'utf8'))
const proposal = { name: 'Gap hypothesis', market: actual.universes[0].market, parent_id: null,
  op_type: 'new_factor_family', hypothesis: 'Test forward gap information', change: 'gap input',
  expected: 'Future net improvement', expression: { op: 'feature', name: 'gap' }, filters: [] }

test('research report retains seed families and accepts future custom families', () => {
  assert.ok(isResearchData(actual))
  const families = new Set(actual.programs.map(p => p.family))
  for (const family of ['volume_breakout', 'compression_breakout', 'short_reversal']) assert.ok(families.has(family))
  const extended = structuredClone(actual)
  delete extended.research_review
  extended.programs.push({ ...extended.programs[0], id: 'future-custom-study', family: 'custom' })
  assert.ok(isResearchData(extended))
})
test('malformed nested reports fail before a page can render them', () => {
  for (const value of [null, {}, { ...actual, programs: [{}] }, { ...actual, observations: [{}] },
    { ...actual, quality: [{}] }, { ...actual, universes: [{}] }, { ...actual, searches: [{}] },
    { ...actual, features: { bad: {} } }, { ...actual, programs: [{ ...actual.programs[0], historical: { folds: [{}] } }] }]) {
    assert.equal(isResearchData(value), false)
  }
})
test('proposal parser rejects unknown code, extra fields and cross-market ancestry', () => {
  assert.deepEqual(parseProposal(JSON.stringify(proposal), actual), proposal)
  for (const bad of [{ ...proposal, command: 'shell' }, { ...proposal, market: 'CN' },
    { ...proposal, op_type: 'auto_trade' },
    { ...proposal, expression: { op: 'eval', code: 'alert(1)' } },
    { ...proposal, name: ' ' }, { ...proposal, parent_id: 'missing' },
    { ...proposal, filters: [{ feature: 'gap', gte: 3, lte: 2 }] },
    { ...proposal, filters: [{ feature: 'gap', gte: true }] }]) {
    assert.throws(() => parseProposal(JSON.stringify(bad), actual))
  }
})
test('bounded formulas render as named factors with the correct operator', () => {
  const expr = { op: 'product', args: [{ op: 'feature', name: 'gap' }, { op: 'neg', arg: { op: 'feature', name: 'reversal3' } }] }
  assert.ok(validExpression(expr, Object.keys(actual.features)))
  assert.match(formula(expr, actual.features), /交互/)
  assert.match(formula(expr, actual.features), /负向/)
  let deep = expr
  for (let i = 0; i < 6; i++) deep = { op: 'neg', arg: deep }
  assert.equal(validExpression(deep, Object.keys(actual.features)), false)
})

test('model status and proposals are optional for old reports and validated when present', () => {
  const legacy = { ...actual }; delete legacy.model_research
  assert.ok(isResearchData(legacy))
  const model = { provider: 'DeepSeek', model: 'deepseek-flash', connection: 'missing_key', checked_at: actual.generated_at,
    max_calls: 6, min_cohorts: 20, mode: 'owner_review', calls: [] }
  assert.ok(isResearchData({ ...actual, model_research: model }))
  for (const m of [{}, { ...model, calls: [{}] }, { ...model, max_calls: 'six' }, { ...model, mode: 'auto_trade' }]) {
    assert.equal(isResearchData({ ...actual, model_research: m }), false)
  }
  const call = { id: 'fixture', at: actual.generated_at, parent_id: actual.programs[0].id, status: 'completed',
    rejected_count: 0, usage: { output_tokens: 10 }, proposals: [{ proposal: { ...proposal, parent_id: actual.programs[0].id }, started_program_id: null }] }
  assert.ok(isResearchData({ ...actual, model_research: { ...model, calls: [call] } }))
  assert.equal(isResearchData({ ...actual, model_research: { ...model, calls: [{ ...call, proposals: [{}] }] } }), false)
})

const legacyCall = { id: 'fixture', at: actual.generated_at, parent_id: 'parent', status: 'incomplete',
  rejected_count: 0, usage: {}, proposals: [] }
function reportWith(fields) {
  return { ...actual, model_research: {
    provider: 'DeepSeek', model: 'deepseek-flash', connection: 'verified', checked_at: actual.generated_at,
    max_calls: 6, min_cohorts: 20, mode: 'owner_review', calls: [{ ...legacyCall, ...fields }],
  } }
}
const interrupted = { provider_status: 'incomplete', incomplete_details: { reason: 'max_output_tokens' },
  attempts: 2, max_output_tokens: 4096, usage: { input_tokens: 100, output_tokens: 4096, total_tokens: 4196 } }

test('legacy calls without diagnostics retain the old layout even with token usage', () => {
  for (const call of [legacyCall, { ...legacyCall, status: 'completed', usage: { output_tokens: 8 } }]) {
    assert.ok(isResearchData(reportWith(call)))
    assert.equal(formatCallDiagnostics(call), '')
  }
})
test('flat T-017 incomplete results distinguish total attempts from retries', () => {
  assert.ok(isResearchData(reportWith(interrupted)))
  assert.equal(formatCallDiagnostics(interrupted), '服务状态：未完成 · 中断原因：已达输出上限 · 输出 4096/4096 token · 尝试 2 次（含重试 1 次）')
})
test('wrapped diagnostics retain the same safe output and token counts', () => {
  const call = { ...legacyCall, diagnostics: interrupted }
  assert.ok(isResearchData(reportWith(call)))
  assert.equal(formatCallDiagnostics(call), formatCallDiagnostics(interrupted))
})
test('HTTP failure renders status and attempts without inventing a provider reason', () => {
  const call = { status: 'http_error', http_status: 429, attempts: 1 }
  assert.ok(isResearchData(reportWith(call)))
  assert.equal(formatCallDiagnostics(call), 'HTTP 429 · 尝试 1 次')
})
test('no network request was made for an oversized input', () => {
  const call = { status: 'input_too_large', attempts: 0 }
  assert.ok(isResearchData(reportWith(call)))
  assert.equal(formatCallDiagnostics(call), '尝试 0 次')
})
test('missing usage is never presented as zero tokens', () => {
  assert.equal(formatCallDiagnostics({ incomplete_details: {}, max_output_tokens: 500 }), '输出上限 500 token')
  assert.equal(formatCallDiagnostics({ incomplete_details: {} }), '')
})
test('provider states are translated using only T-017 codes', () => {
  for (const [provider_status, label] of Object.entries({
    incomplete: '未完成', failed: '失败', cancelled: '已取消', queued: '排队中', in_progress: '处理中', unknown: '未知',
  })) assert.equal(formatCallDiagnostics({ provider_status }), '服务状态：' + label)
})
test('all T-017 reason codes and the compatibility alias have identical explanations', () => {
  for (const [reason, label] of Object.entries({ max_output_tokens: '已达输出上限', content_filter: '内容过滤',
    server_error: '服务端错误', rate_limit_exceeded: '请求限流', invalid_prompt: '提示词无效', timeout: '服务超时', unknown: '未知' })) {
    assert.equal(formatCallDiagnostics({ incomplete_details: { reason } }), '中断原因：' + label)
    assert.equal(formatCallDiagnostics({ diagnostics: { incomplete_reason: reason } }), '中断原因：' + label)
  }
})
test('flat fields override duplicate nested values while missing fields fall back', () => {
  const call = { attempts: 1, incomplete_reason: 'timeout', diagnostics: { attempts: 2, http_status: 504, incomplete_reason: 'unknown' } }
  assert.ok(isResearchData(reportWith(call)))
  assert.equal(formatCallDiagnostics(call), 'HTTP 504 · 中断原因：服务超时 · 尝试 1 次')
})
test('unknown codes, secrets, raw response and arbitrary text cannot enter the summary', () => {
  for (const secret of ['sk-private', 'secret', 'constructor', '__proto__', 'x'.repeat(5000)]) {
    const call = { provider_status: secret, incomplete_details: { reason: secret, detail: secret },
      diagnostics: { raw_response: secret, http_status: secret, attempts: secret }, usage: { output_tokens: secret } }
    assert.equal(formatCallDiagnostics(call), '服务状态：未知 · 中断原因：未知')
  }
})
test('malformed flat or nested diagnostic records fail validation', () => {
  for (const fields of [{ provider_status: [] }, { incomplete_reason: false }, { incomplete_details: [] },
    { incomplete_details: { reason: 42 } }, { provider_status: 'x'.repeat(300) }, { usage: { output_tokens: '42' } }]) {
    assert.equal(isResearchData(reportWith(fields)), false)
    assert.equal(isResearchData(reportWith({ diagnostics: fields })), false)
  }
  for (const diagnostics of [null, 'private', []]) assert.equal(isResearchData(reportWith({ diagnostics })), false)
})
test('diagnostic counters, token limits and HTTP statuses reject invalid numbers', () => {
  for (const fields of [{ attempts: -1 }, { attempts: 1.5 }, { attempts: Infinity }, { attempts: '2' },
    { http_status: 99 }, { http_status: 600 }, { http_status: 200.5 }, { max_output_tokens: 0 }, { max_output_tokens: NaN }]) {
    assert.equal(isResearchData(reportWith(fields)), false)
    assert.equal(formatCallDiagnostics(fields), '')
  }
})
const auditResearch = path.resolve(__dirname, '../../../tmp/live_audit_20261214/research.json')
test('real audit research snapshot accepts published calls without private result fields', { skip: !fs.existsSync(auditResearch) }, () => {
  const report = JSON.parse(fs.readFileSync(auditResearch, 'utf8'))
  assert.ok(isResearchData(report))
  assert.ok(report.model_research.calls.some(c => c.status === 'incomplete'))
  for (const call of report.model_research.calls) assert.equal(formatCallDiagnostics(call), '')
})

test('hypothesis cards accept bounded text and reject executable fields, blanks and unsupported versions', () => {
  const card = { version: 1, evidence: 'Completed outcomes', failure_condition: 'Fail at the original checkpoint', data_risks: 'No news data' }
  assert.ok(validResearchCard(card))
  assert.deepEqual(parseProposal(JSON.stringify({ ...proposal, research_card: card }), actual).research_card, card)
  for (const c of [null, {}, { ...card, version: true }, { ...card, command: 'shell' },
    { ...card, failure_condition: ' ' }, { ...card, evidence: 'x'.repeat(401) }]) {
    assert.equal(validResearchCard(c), false)
    assert.throws(() => parseProposal(JSON.stringify({ ...proposal, research_card: c }), actual))
  }
})

test('read-only reviews are optional, version-bound and reject malformed nested fields', () => {
  const legacy = structuredClone(actual); delete legacy.research_review
  assert.ok(isResearchData(legacy))
  const enriched = structuredClone(actual)
  if (!enriched.research_review) {
    const p = actual.programs[0]
    enriched.research_review = { version: 'research-review-v1', mode: 'read_only', source_generated_at: actual.generated_at,
      source_policy_hash: actual.policy_hash, source_engine_version: actual.engine_version,
      programs: actual.programs.map(p => ({ program_id: p.id, definition_hash: p.definition_hash, evidence_hash: 'test', assessment_hash: null,
        headline: 'No evidence', card: { origin: 'legacy', hypothesis: p.hypothesis, change: p.change, expected: p.expected,
          features: [], evidence: 'Undeclared', failure_condition: 'Original gates', data_risks: 'OHLCV' },
        summary: { total: 0, pending: 0, due: 0, paired: 0, missing: 0, independent: 0, wins: 0, losses: 0, flat: 0,
          beat_parent: 0, beat_benchmark: 0, cash: 0, duplicate: false,
          mean_return_pct: null, mean_delta_pp: null, mean_excess_pp: null, stress_excess_pp: null, worst_period_pct: null },
        checks: [{ id: 'sample', label: 'Sample', status: 'pending', detail: 'No evidence' }] })) }
    assert.ok(p)
  }
  assert.ok(isResearchData(enriched))
  for (const transform of [r => { r.mode = 'auto_trade' }, r => { r.source_policy_hash = 'other' },
    r => { r.source_engine_version = 'other' }, r => { r.source_generated_at = 'old' }, r => { r.programs = [{}] },
    r => { r.programs[0].summary.paired = -1 }, r => { r.programs[0].summary.mean_return_pct = Infinity },
    r => { r.programs[0].card.features = ['fake_news'] }, r => { r.programs[0].checks[0].status = 'DEPLOY' },
    r => { r.programs.push(structuredClone(r.programs[0])) }]) {
    const changed = structuredClone(enriched); transform(changed.research_review)
    assert.equal(isResearchData(changed), false)
  }
})

// Load the same pure helpers as the experiment list and observation details.
require.extensions['.ts'] = (mod, file) => mod._compile(ts.transpileModule(fs.readFileSync(file, 'utf8'), {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS },
}).outputText, file)
const { labCountdown } = require('./ops.ts')
const { missingHoldingsByBasket } = require('./longResearch.ts')
delete require.extensions['.ts']

test('factor progress counts due periods including unpaired observations', () => {
  const progress = labCountdown({ metrics: { due: 15, paired: 12 }, assessments: [] }, actual.policy)
  assert.equal(progress.nextCheckpoint, 20)
  assert.equal(progress.remaining, 5)
  assert.equal(progress.progressPct, 75)
})
test('a reached factor checkpoint advances only after an assessment', () => {
  const program = { metrics: { due: 26, paired: 24 }, assessments: [] }
  assert.equal(labCountdown(program, actual.policy).remaining, 0)
  program.assessments.push({ checkpoint: 20 })
  const progress = labCountdown(program, actual.policy)
  assert.equal(progress.nextCheckpoint, 40)
  assert.equal(progress.remaining, 14)
  assert.equal(progress.progressPct, 65)
})
test('factor missing codes combine strategy and control evidence without counting pending rows', () => {
  const h = { code: 'US.TEST', status: 'missing_entry', return_pct: null }
  const baskets = { branch: { holdings: [h, h] }, parent: { holdings: [{ ...h, status: 'missing_exit' }] },
    pool: { complete: false, return_pct: null } }
  assert.deepEqual(missingHoldingsByBasket(false, baskets), [])
  assert.deepEqual(missingHoldingsByBasket(true, baskets), [{ code: h.code, baskets: ['branch', 'parent'] }])
})
test('control totals alone and cash observations cannot invent a missing stock', () => {
  assert.deepEqual(missingHoldingsByBasket(true, {
    branch: { complete: true, holdings: [] }, parent: { complete: false }, pool: { holdings: [null, {}] },
  }), [])
})
