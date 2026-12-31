import { validPrice } from './priceAudit'
import type { CallDiagnostics, Expression, Proposal, ResearchData, ResearchCard } from '../types/research'

const object = (v: unknown): v is Record<string, unknown> => !!v && typeof v === 'object' && !Array.isArray(v)
const text = (v: unknown): v is string => typeof v === 'string' && v.length > 0
const number = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v)
const nullable = (v: unknown) => v === null || number(v)
const array = (v: unknown, predicate: (item: unknown) => boolean) => Array.isArray(v) && v.every(predicate)
const keys = (v: Record<string, unknown>, allowed: string[]) => Object.keys(v).every(k => allowed.includes(k))

export function validExpression(v: unknown, features: string[], depth = 0): v is Expression {
  if (!object(v) || depth > 4) return false
  if (v.op === 'feature') return keys(v, ['op', 'name']) && text(v.name) && features.includes(v.name)
  if (v.op === 'neg') return keys(v, ['op', 'arg']) && validExpression(v.arg, features, depth + 1)
  return ['mean', 'product'].includes(String(v.op)) && keys(v, ['op', 'args']) && Array.isArray(v.args)
    && v.args.length >= 2 && v.args.length <= 3 && v.args.every(a => validExpression(a, features, depth + 1))
}

export function validResearchCard(v: unknown): v is ResearchCard {
  return object(v) && keys(v, ['version', 'evidence', 'failure_condition', 'data_risks']) && v.version === 1
    && ['evidence', 'failure_condition', 'data_risks'].every(k => text(v[k]) && !!v[k].trim() && v[k].length <= 400)
}

function spec(v: unknown, features: string[]) {
  return object(v) && ['name', 'op_type', 'hypothesis', 'change', 'expected'].every(k => text(v[k]))
    && (v.research_card === undefined || validResearchCard(v.research_card))
    && validExpression(v.expression, features) && Array.isArray(v.filters) && v.filters.length <= 5 && v.filters.every(f =>
      object(f) && text(f.feature) && features.includes(f.feature) && keys(f, ['feature', 'gte', 'lte'])
      && ('gte' in f || 'lte' in f) && ['gte', 'lte'].every(k => !(k in f) || number(f[k]) && Math.abs(f[k]) <= 1e6)
      && !(number(f.gte) && number(f.lte) && f.gte > f.lte))
}

export function parseProposal(raw: string, data: Pick<ResearchData, 'features' | 'programs' | 'universes'>): Proposal {
  if (raw.length > 16000) throw new Error('提案超过长度限制')
  let value: unknown
  try { value = JSON.parse(raw) } catch { throw new Error('提案 JSON 格式无效') }
  if (!object(value) || !keys(value, ['name', 'op_type', 'hypothesis', 'change', 'expected', 'expression', 'filters', 'market', 'parent_id', 'research_card'])
      || !spec(value, Object.keys(data.features))) throw new Error('提案字段、因子或公式不符合研究规则')
  for (const key of ['name', 'op_type', 'hypothesis', 'change', 'expected']) {
    if (!text(value[key]) || !value[key].trim() || value[key].length > (key === 'name' ? 60 : 400)) throw new Error('名称或研究依据为空、超长')
  }
  if (!['add_feature', 'feature_interaction', 'negate_signal', 'new_factor_family'].includes(String(value.op_type))) throw new Error('不支持的研究改动类型')
  if (!data.universes.some(u => u.market === value.market)) throw new Error('该市场尚未建立研究池')
  if (value.parent_id != null && !data.programs.some(p => p.id === value.parent_id && p.market === value.market)) throw new Error('父策略不存在或市场不一致')
  return value as unknown as Proposal
}

export function formula(expr: Expression, features: ResearchData['features']): string {
  if (expr.op === 'feature') return features[expr.name]?.name ?? expr.name
  if (expr.op === 'neg') return `负向(${formula(expr.arg, features)})`
  return `${expr.op === 'mean' ? '均值' : '交互'}(${expr.args.map(a => formula(a, features)).join('，')})`
}

const providerLabels = new Map([
  ['incomplete', '未完成'], ['failed', '失败'], ['cancelled', '已取消'],
  ['queued', '排队中'], ['in_progress', '处理中'], ['unknown', '未知'],
])
const reasonLabels = new Map([
  ['max_output_tokens', '已达输出上限'], ['content_filter', '内容过滤'], ['server_error', '服务端错误'],
  ['rate_limit_exceeded', '请求限流'], ['invalid_prompt', '提示词无效'], ['timeout', '服务超时'], ['unknown', '未知'],
])
const count = (v: unknown): v is number => number(v) && Number.isSafeInteger(v) && v >= 0
const httpStatus = (v: unknown) => count(v) && v >= 100 && v <= 599
const code = (v: unknown) => text(v) && /^[a-z_]{1,48}$/.test(v)

function validDiagnostics(v: unknown) {
  return object(v) && (v.provider_status === undefined || code(v.provider_status))
    && (v.incomplete_reason === undefined || code(v.incomplete_reason))
    && (v.incomplete_details === undefined || (object(v.incomplete_details)
      && (v.incomplete_details.reason === undefined || code(v.incomplete_details.reason))))
    && (v.attempts === undefined || count(v.attempts))
    && (v.http_status === undefined || httpStatus(v.http_status))
    && (v.max_output_tokens === undefined || (count(v.max_output_tokens) && v.max_output_tokens > 0))
    && (v.usage === undefined || (object(v.usage) && Object.values(v.usage).every(count)))
}

// T-017 本地结果为平铺字段。兼容封装后的 diagnostics，始终只显示固定译文和经校验的数字。
export function formatCallDiagnostics(call: CallDiagnostics & { diagnostics?: CallDiagnostics }): string {
  const nested = call.diagnostics
  const http = call.http_status ?? nested?.http_status
  const provider = call.provider_status ?? nested?.provider_status
  const reason = call.incomplete_details?.reason ?? call.incomplete_reason
    ?? nested?.incomplete_details?.reason ?? nested?.incomplete_reason
  const attempts = call.attempts ?? nested?.attempts
  const limit = call.max_output_tokens ?? nested?.max_output_tokens
  const output = call.usage?.output_tokens ?? nested?.usage?.output_tokens
  const parts: string[] = []
  if (httpStatus(http)) parts.push(`HTTP ${http}`)
  if (provider) parts.push(`服务状态：${providerLabels.get(provider) ?? '未知'}`)
  if (reason) parts.push(`中断原因：${reasonLabels.get(reason) ?? '未知'}`)
  if (count(limit) && limit > 0) parts.push(count(output) ? `输出 ${output}/${limit} token` : `输出上限 ${limit} token`)
  if (count(attempts)) parts.push(`尝试 ${attempts} 次` + (attempts > 1 ? `（含重试 ${attempts - 1} 次）` : ''))
  return parts.join(' · ')
}

export function isResearchData(v: unknown): v is ResearchData {
  if (!object(v) || v.schema_version !== 1 || !['generated_at', 'policy_hash', 'engine_version', 'review_workflow', 'generator'].every(k => text(v[k]))
      || typeof v.model_connected !== 'boolean' || !object(v.policy) || !object(v.features) || !Object.keys(v.features).length) return false
  if (!Object.values(v.features).every(f => object(f) && ['name', 'formula', 'family'].every(k => text(f[k])))) return false
  const names = Object.keys(v.features), policy = v.policy
  if (!['horizon', 'max_programs', 'max_searches', 'max_active', 'comparison_budget', 'discovery_after', 'max_correlation', 'cost_bps', 'stress_cost_bps'].every(k => number(policy[k]))
      || !Array.isArray(policy.checkpoints) || !policy.checkpoints.length || !policy.checkpoints.every(number)) return false
  if (!array(v.universes, u => object(u) && ['market', 'hash', 'created_at', 'basis'].every(k => text(u[k]))
      && array(u.members, m => object(m) && text(m.code) && text(m.name)))) return false
  if (!array(v.quality, q => object(q) && text(q.market) && text(q.status) && object(q.missing)
      && Object.values(q.missing).every(text) && ['session', 'valid', 'total', 'coverage'].every(k => number(q[k])))) return false
  const metrics = (m: unknown) => object(m) && ['due', 'paired', 'coverage', 'signal_rate', 'independent'].every(k => number(m[k]))
    && ['mean_delta_pp', 'lower_delta_pp', 'mean_return_pct', 'mean_excess_pp', 'stress_excess_pp', 'worst_period_pct', 'rank_ic', 'pearson_ic', 'novelty'].every(k => nullable(m[k]))
  if (!array(v.programs, p => object(p) && spec(p, names) && ['id', 'family', 'market', 'created_at', 'definition_hash', 'engine_version'].every(k => text(p[k]))
      && number(p.generation) && ['testing', 'review', 'approved', 'paused', 'rejected'].includes(String(p.status))
      && object(p.discovery) && text(p.discovery.kind) && (p.discovery.research_card === undefined || validResearchCard(p.discovery.research_card)) && (p.metrics === undefined || metrics(p.metrics))
      && array(p.assessments, a => object(a) && number(a.checkpoint) && text(a.hash) && object(a.gates) && Object.values(a.gates).every(g => typeof g === 'boolean'))
      && array(p.latest_selection, h => object(h) && text(h.code) && number(h.score) && object(h.features) && Object.values(h.features).every(number))
      && (p.latest_frozen_at === null || text(p.latest_frozen_at))
      && object(p.historical) && text(p.historical.status) && text(p.historical.note)
      && array(p.historical.folds, f => object(f) && ['train_start', 'train_end', 'test_start', 'test_end', 'test_periods', 'complete', 'purged', 'embargo'].every(k => number(f[k]))
        && ['rank_ic', 'train_rank_ic', 'pearson_ic', 'mean_delta_pp', 'coverage', 'icir', 'ic_lower', 'ic_upper', 'q5_q1_pp', 'degradation'].every(k => nullable(f[k]))))) return false
  const cost = policy.cost_bps
  if (!array(v.observations, r => object(r) && text(r.trial_id) && number(r.entry_date) && number(r.exit_date) && typeof r.due === 'boolean'
      && nullable(r.rank_ic) && nullable(r.pearson_ic) && nullable(r.benchmark_pct)
      && ['branch', 'parent', 'pool'].every(k => object(r[k]) && typeof r[k].complete === 'boolean' && nullable(r[k].return_pct)
        && (r[k].holdings===undefined || array(r[k].holdings,h=>object(h) && text(h.code) && text(h.status)
          && nullable(h.return_pct) && validPrice(h,h.code,r.entry_date,r.exit_date,cost))))
      && object(r.branch) && number(r.branch.count) && array(r.branch.holdings, h => object(h) && text(h.code) && text(h.status) && nullable(h.return_pct)))) return false
  if (!array(v.events, e => object(e) && text(e.action) && text(e.at))) return false
  if (v.research_review !== undefined) {
    const review = v.research_review
    if (!object(review) || review.version !== 'research-review-v1' || review.mode !== 'read_only'
        || review.source_generated_at !== v.generated_at || review.source_engine_version !== v.engine_version
        || review.source_policy_hash !== v.policy_hash
        || !array(review.programs, r => object(r) && ['program_id', 'definition_hash', 'evidence_hash', 'headline'].every(k => text(r[k]))
          && (r.assessment_hash === null || text(r.assessment_hash))
          && Array.isArray(v.programs) && v.programs.some(p => object(p) && p.id === r.program_id && p.definition_hash === r.definition_hash)
          && object(r.card) && ['frozen', 'legacy'].includes(String(r.card.origin))
          && ['hypothesis', 'change', 'expected', 'evidence', 'failure_condition', 'data_risks'].every(k => object(r.card) && text(r.card[k]))
          && array(r.card.features, f => text(f) && names.includes(f))
          && object(r.summary) && typeof r.summary.duplicate === 'boolean'
          && ['total', 'pending', 'due', 'paired', 'missing', 'independent', 'wins', 'losses', 'flat', 'beat_parent', 'beat_benchmark', 'cash'].every(k => object(r.summary) && count(r.summary[k]))
          && ['mean_return_pct', 'mean_delta_pp', 'mean_excess_pp', 'stress_excess_pp', 'worst_period_pct'].every(k => object(r.summary) && nullable(r.summary[k]))
          && array(r.checks, c => object(c) && ['id', 'label', 'detail'].every(k => text(c[k])) && ['pass', 'fail', 'pending'].includes(String(c.status))))) return false
    const ids = (review.programs as Record<string, unknown>[]).map(r => r.program_id)
    if (new Set(ids).size !== ids.length || !Array.isArray(v.programs) || ids.length !== v.programs.length) return false
  }
  if (v.model_research !== undefined) {
    const m = v.model_research
    if (!object(m) || !['provider', 'model', 'connection', 'checked_at'].every(k => text(m[k]))
        || m.mode !== 'owner_review' || !number(m.max_calls) || !number(m.min_cohorts)
        || !array(m.calls, c => object(c) && ['id', 'at', 'parent_id', 'status'].every(k => text(c[k]))
          && count(c.rejected_count) && object(c.usage) && validDiagnostics(c)
          && (c.diagnostics === undefined || validDiagnostics(c.diagnostics))
          && array(c.proposals, p => object(p) && spec(p.proposal, names) && object(p.proposal)
            && text(p.proposal.market) && text(p.proposal.parent_id)
            && (p.started_program_id === null || text(p.started_program_id))))) return false
  }
  return array(v.searches, s => object(s) && ['hash', 'at', 'parent_id', 'market'].every(k => text(s[k])) && number(s.cohort_count) && number(s.last_label_date)
    && array(s.candidates, c => object(c) && spec(c.spec, names) && nullable(c.rank_ic) && nullable(c.novelty) && number(c.mean_delta_pp) && number(c.signal_rate)
      && typeof c.qualified === 'boolean' && typeof c.duplicate === 'boolean'))
}

export function downloadJson(value: unknown, name: string) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], { type: 'application/json' }))
  const anchor = document.createElement('a')
  anchor.href = url; anchor.download = name; anchor.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
