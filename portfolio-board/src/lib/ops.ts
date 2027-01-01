import { isEvolution, stages, mineStages } from './evolution'
import { isStudy, attempts } from './oversoldForward'
import { readPoolCheck } from './poolCheck'
import { validPrice } from './priceAudit'
import type { ArchiveInfo, Evaluation } from '../types/tracking'
import { countOrNull, isFiniteNumber, isRecord, fundamentalsHealth, marketFundamentals, textOrNull } from './screener'
import { validDate, validationGroups, type PeriodStats, type ValidationPeriod } from './validation'

export const OPS_SOURCES = {
  screener: 'screener_results.json', tracking: 'tracking.json', lab: 'lab.json',
  research: 'research.json', longResearch: 'long_research.json',
  oversold: 'oversold_forward.json', evolution: 'evolution.json',
} as const

type Source = keyof typeof OPS_SOURCES
type Market = 'HK' | 'US'
type Severity = 'blocker' | 'warning' | 'monitor'
interface Trigger {
  id: string
  severity: Severity
  title: string
  detail: string
  target: string
}

const SOURCES: Source[] = ['screener', 'tracking', 'lab', 'research', 'longResearch', 'oversold', 'evolution']
const SOURCE_NAMES: Record<Source, string> = {
  screener: '选股扫描', tracking: '模拟追踪', lab: '参数分支', research: '因子研究', longResearch: '长期验证',
  oversold: '超跌模拟', evolution: '策略进化',
}
const SEVERITY_ORDER = { blocker: 0, warning: 1, monitor: 2 }
const CHECKPOINTS = [20, 40, 60]
const DAY_MS = 86_400_000
const hongKongDay = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Hong_Kong', dateStyle: 'short' })
const record = (value: unknown) => isRecord(value) ? value : {}
const rows = (value: unknown) => Array.isArray(value) ? value.filter(isRecord) : []
const finiteOrNull = (value: unknown) => isFiniteNumber(value) ? value : null
const marketOf = (value: unknown): Market | null => value === 'HK' || value === 'US' ? value : null
const pctLabel = (value: number) => `${value.toFixed(2)}%`

function timestamp(value: unknown) {
  return typeof value === 'string' && /^\d{4}-\d{2}-\d{2}T.*(?:Z|[+-]\d{2}:?\d{2})$/i.test(value) &&
    Number.isFinite(Date.parse(value)) ? value : null
}

export function labCountdown(trial: unknown, policy: unknown) {
  const branch = record(trial)
  const rules = record(policy)
  const metrics = record(branch.metrics)
  const due = countOrNull(metrics.due)
  const paired = countOrNull(metrics.paired)
  const floorPct = finiteOrNull(rules.worst_period_floor_pct)
  const worstPct = finiteOrNull(metrics.worst_period_pct)
  const last = rows(branch.assessments).reduce((checkpoint, row) =>
    Math.max(checkpoint, countOrNull(row.checkpoint) ?? 0), countOrNull(branch.last_checkpoint) ?? 0)
  const supplied = Array.isArray(rules.checkpoints) ? [...new Set(rules.checkpoints.filter(
    (value): value is number => (countOrNull(value) ?? 0) > 0,
  ))].sort((a, b) => a - b) : []
  const nextCheckpoint = (supplied.length ? supplied : CHECKPOINTS).find(n => n > last) ?? null
  const remaining = due !== null && nextCheckpoint !== null ? Math.max(0, nextCheckpoint - due) : null
  const progressPct = due !== null && nextCheckpoint !== null ? Math.min(100, due / nextCheckpoint * 100) : null
  return { due, paired, nextCheckpoint, lastCheckpoint: last || null, remaining, progressPct, worstPct, floorPct,
    floorBreached: floorPct !== null && worstPct !== null && worstPct < floorPct }
}

function labStatus(data: Record<string, unknown>, triggers: Trigger[]) {
  return rows(data.trials).flatMap(trial => {
    const id = textOrNull(trial.id)
    const market = marketOf(trial.market)
    if (!id || !market || (trial.status !== 'testing' && trial.status !== 'review')) return []
    const countdown = labCountdown(trial, data.policy)
    const name = textOrNull(trial.name) ?? id
    if (countdown.floorBreached) triggers.push({ id: `floor-${id}`, severity: 'blocker',
      title: `${market} · ${name}跌破风控底线`,
      detail: `最差单期 ${pctLabel(countdown.worstPct!)}，底线 ${pctLabel(countdown.floorPct!)}。复核该期价格和费用。`, target: '/lab' })
    const review = trial.status === 'review'
    if (review || countdown.remaining === 0) {
      const checkpoint = review ? countdown.lastCheckpoint : countdown.nextCheckpoint
      triggers.push({ id: `checkpoint-${id}`, severity: 'warning', title: `${market} · ${name}待审`,
        detail: `${checkpoint ? `已到 ${checkpoint} 期检查点。` : '分支已进入待审核状态。'}核对冻结证据与配对覆盖率。`, target: '/lab' })
    }
    return review ? [] : [{ id, market, name, ...countdown }]
  }).sort((a, b) => Number(b.floorBreached) - Number(a.floorBreached) || a.market.localeCompare(b.market) || a.id.localeCompare(b.id))
}

function missingCodes(baskets: unknown) {
  const codes = new Set<string>()
  for (const basket of Object.values(record(baskets))) {
    for (const holding of rows(record(basket).holdings)) {
      if (holding.status !== 'missing_entry' && holding.status !== 'missing_exit') continue
      if (typeof holding.code === 'string' && /^(?:HK\.\d{5}|US\.[A-Z0-9][A-Z0-9.-]{0,29})$/.test(holding.code)) {
        codes.add(holding.code)
      }
    }
  }
  return [...codes].sort()
}

function longHorizon(data: Record<string, unknown>, triggers: Trigger[]) {
  const cohorts = rows(data.cohorts).filter(row => marketOf(row.market))
  const due = cohorts.filter(row => row.due === true)
  const blockers = due.flatMap(row => {
    const baskets = record(row.baskets)
    const incomplete = ['combined', 'momentum', 'liquidity'].filter(key => {
      const basket = record(baskets[key])
      return basket.complete !== true || !isFiniteNumber(basket.return_pct)
    })
    const benchmarkMissing = !isFiniteNumber(row.benchmark_pct)
    const codes = missingCodes(Object.fromEntries(incomplete.map(key => [key, baskets[key]])))
    if (!incomplete.length && !benchmarkMissing) return []
    const id = textOrNull(row.id)
    const exit = countOrNull(row.exit_date)
    return [{ id, exit, market: marketOf(row.market)!, codes, benchmarkMissing, incomplete }]
  })
  for (const market of ['HK', 'US']) {
    const affected = blockers.filter(row => row.market === market)
    if (!affected.length) continue
    const codes = [...new Set(affected.flatMap(row => row.codes))].sort()
    triggers.push({ id: `long-gap-${market}`, severity: 'blocker',
      title: `${market} 长期验证有 ${affected.length} 个到期窗口缺证`,
      detail: codes.length ? `核对 ${codes.join('、')} 在原排期的开盘价。` : '核对到期篮子的完备性和同期基准开盘价。',
      target: '/lab/long-horizon' })
  }
  return { cohorts: cohorts.length, due: due.length, blockers }
}

function allowed(value: unknown, options: string[]) {
  if (value == null) return null
  return typeof value === 'string' && options.includes(value) ? value : 'unknown'
}

function deepSeek(data: Record<string, unknown>) {
  const model = record(data.model_research)
  const calls = rows(model.calls).map(call => {
    const usage = record(call.usage)
    return {
      at: timestamp(call.at),
      status: allowed(call.status, ['completed', 'incomplete', 'input_too_large', 'http_error',
        'response_limit', 'network_error', 'invalid_response', 'invalid_proposals', 'interrupted']) ?? 'unknown',
      providerStatus: allowed(call.provider_status, ['completed', 'incomplete', 'failed', 'cancelled', 'queued', 'in_progress']),
      abortReason: allowed(call.abort_reason ?? record(call.incomplete_details).reason,
        ['max_output_tokens', 'content_filter', 'server_error', 'rate_limit_exceeded', 'invalid_prompt', 'timeout']),
      attempts: countOrNull(call.attempts), maxOutputTokens: countOrNull(call.max_output_tokens),
      usage: { inputTokens: countOrNull(usage.input_tokens), outputTokens: countOrNull(usage.output_tokens),
        totalTokens: countOrNull(usage.total_tokens) },
    }
  }).sort((a, b) => (b.at ? Date.parse(b.at) : 0) - (a.at ? Date.parse(a.at) : 0))
  const connection = allowed(model.connection, ['verified', 'missing_key', 'authentication_failed', 'unavailable', 'model_unavailable'])
    ?? (data.model_connected === true ? 'verified' : 'unknown')
  return { connection, calls, maxCalls: countOrNull(model.max_calls), checkedAt: timestamp(model.checked_at),
    incompleteCalls: calls.filter(call => call.status !== 'completed').length }
}

function researchHealth(data: Record<string, unknown>, triggers: Trigger[]) {
  const parents = rows(data.programs).flatMap(program => {
    const id = textOrNull(program.id)
    const market = marketOf(program.market)
    if (!id || !market || program.parent_id) return []
    const metrics = record(program.metrics)
    const signalRate = isFiniteNumber(metrics.signal_rate) && metrics.signal_rate >= 0 && metrics.signal_rate <= 1
      ? metrics.signal_rate : null
    return [{ id, market, name: textOrNull(program.name) ?? id, signalRate,
      signalBlocked: signalRate !== null && signalRate < 0.5,
      due: countOrNull(metrics.due), paired: countOrNull(metrics.paired),
      meanDelta: finiteOrNull(metrics.mean_delta_pp), lowerDelta: finiteOrNull(metrics.lower_delta_pp) }]
  })
  const blocked = parents.filter(parent => parent.signalBlocked).length
  if (blocked) triggers.push({ id: 'factor-signal', severity: 'monitor', title: `${blocked} 个因子父式触发率低于 50%`,
    detail: '待新增前向样本结算后，复核触发率与配对区间下界。', target: '/lab/research' })
  const model = deepSeek(data)
  if (model.incompleteCalls) triggers.push({ id: 'deepseek', severity: 'monitor', title: `DeepSeek ${model.incompleteCalls} 次留档调用未完成`,
    detail: '查看已公开的调用状态与诊断字段。', target: '/lab/research' })
  return { parents, deepSeek: model }
}

function withDelta(stats: PeriodStats, periods: ValidationPeriod[]) {
  const delta = stats.net === null ? null : periods.reduce((total, { row, state }) => state === 'complete'
    ? total + (row.baskets.selected.return_pct! - row.baskets.original!.return_pct!) : total, 0) / stats.complete
  return { ...stats, net: finiteOrNull(stats.net), benchmark: finiteOrNull(stats.benchmark),
    excess: finiteOrNull(stats.excess), delta: finiteOrNull(delta) }
}

function eventLinks(refresh:unknown) {
  const result=new Map<string,{code:string, first:number, filing:string}>()
  for (const item of rows(record(refresh).event_gaps)) {
    const {snapshot_id,strategy_id,horizon,code,first,filing}=item
    if (typeof snapshot_id!=='string' || !/^[a-f0-9]{24}$/.test(snapshot_id)
        || typeof strategy_id!=='string' || !strategy_id || ![5,20,60].includes(Number(horizon))
        || typeof horizon!=='number' || typeof code!=='string' || !/^US\.[A-Z0-9.-]{1,24}$/.test(code)
        || typeof first!=='number' || !/^20\d{6}$/.test(String(first)) || typeof filing!=='string'
        || !/^https:\/\/www\.sec\.gov\/Archives\/edgar\/data\/\d+\/\d+\/[A-Za-z0-9_.-]+\.htm[l]?$/.test(filing)) continue
    result.set(JSON.stringify([snapshot_id,strategy_id,horizon,code]),{code,first,filing})
  }
  return result
}

function historicalNotes(data: Record<string, unknown>) {
  const raw=rows(record(data.history_refresh).event_reviews)
  const byKey=new Map(rows(data.evaluations).filter(v=>v.prospective===true && v.market==='US')
    .map(v=>[JSON.stringify([v.snapshot_id,v.strategy_id,v.horizon]),v]))
  const freezes=new Map(rows(data.archives).map(v=>[v.id,timestamp(v.frozen_at)]))
  const result=new Map<string,{code:string,entry:number,exit:number,period:string,filing:string,dividend:boolean,frozen:string|null}>()
  for (const item of raw) {
    const {snapshot_id,strategy_id,horizon,code,entry,exit,side}=item
    const [link]=eventLinks({event_gaps:[item]}).values()
    if (!link || !validDate(entry) || !validDate(exit) || !validDate(link.first) || entry>=exit
      || link.first>exit || !['selected','original'].includes(String(side))
      || typeof side!=='string' || typeof strategy_id!=='string' || !/^[a-z0-9_]+$/.test(strategy_id)) continue
    const r=byKey.get(JSON.stringify([snapshot_id,strategy_id,horizon]))
    if (!r || r.entry_date!==entry || r.exit_date!==exit) continue
    const target=rows(record(record(r.baskets)[side]).holdings)
      .find(v=>v.code===code && v.status==='matured' && isFiniteNumber(v.return_pct) && !v.price_evidence)
    if (!target) continue
    const period=[snapshot_id,strategy_id,horizon,side].join(':')
    result.set(link.code+period,{code:link.code,entry,exit,period,filing:link.filing,frozen:freezes.get(snapshot_id)??null,
      dividend:link.code==='US.BKH' && entry<20261117 && exit>=20261117})
  }
  return [...result.values()].sort((a,b)=>Number(b.dividend)-Number(a.dividend)||b.exit-a.exit)
}

function trackingHealth(data: Record<string, unknown>, triggers: Trigger[]) {
  const rawArchives = Array.isArray(data.archives) ? data.archives : []
  const archives = rawArchives.filter((a): a is ArchiveInfo => isRecord(a) && typeof a.id === 'string' &&
    typeof a.strategy_version === 'string' && !!a.strategy_version && !!timestamp(a.frozen_at))
  const prospective = archives.filter(a => a.provenance === 'prospective')
  const latest = prospective.reduce<ArchiveInfo | null>((recent, a) => {
    if (!recent) return a
    const order = Date.parse(a.frozen_at) - Date.parse(recent.frozen_at) || a.id.localeCompare(recent.id)
    return order > 0 ? a : recent
  }, null)
  const evaluations = (Array.isArray(data.evaluations) ? data.evaluations : []) as Evaluation[]
  const { groups, invalid } = validationGroups({ archives, evaluations })
  const missing = groups.flatMap(group => group.periods.filter(period => period.state === 'missing'))
  const missingBenchmark = missing.filter(period => !isFiniteNumber(period.row.benchmark_pct)).length
  const counts = new Map<string, number>()
  const eventIds=eventLinks(data.history_refresh)
  const cases=new Map<string,{code:string,first:number,filing:string,periods:number}>()
  let eventOnly=0
  for (const {row} of missing) {
    const codes=missingCodes(row.baskets)
    let allExplained=codes.length>0 && isFiniteNumber(row.benchmark_pct)
    for (const code of codes) {
      const link=eventIds.get(JSON.stringify([row.snapshot_id,row.strategy_id,row.horizon,code]))
      const explained=link && row.market==='US' && Object.values(record(row.baskets)).flatMap(b=>rows(record(b).holdings))
        .filter(h=>h.code===code && (h.status==='missing_entry' || h.status==='missing_exit'))
        .every(h=>(h.status==='missing_entry'?row.entry_date??0:row.exit_date??0)>=link.first)
      if (link && explained) {
        cases.set(code,{...link,periods:(cases.get(code)?.periods??0)+1})
      } else {
        allExplained=false
        counts.set(code,(counts.get(code)??0)+1)
      }
    }
    if (allExplained) eventOnly++
  }
  const companyEvents=[...cases.values()].sort((a,b)=>b.periods-a.periods||a.code.localeCompare(b.code))
  const unpriced=missing.length-eventOnly
  const positions=rows(data.evaluations).flatMap(row=>Object.values(record(row.baskets))
    .flatMap(b=>rows(record(b).holdings)))
  const conflicts=positions.filter(h=>h.entry_conflict!=null && h.return_pct===null)
  const distinctConflictCodes=new Set(conflicts.map(h=>h.code)).size
  const receiptCount=rows(data.evaluations).reduce((n,r)=>n+Object.values(record(r.baskets))
    .flatMap(b=>rows(record(b).holdings))
    .filter(h=>['tencent_us_daily','yahoo_chart'].includes(String(record(h.price_evidence).source))
      && validPrice(h,h.code,r.entry_date,r.exit_date,record(data.protocol).cost_bps_per_side,true)).length,0)
  const reviews=historicalNotes(data)
  if (reviews.length) triggers.push({id:'tracking-review',severity:'monitor',
    title:reviews.length+' 条旧成交跨过公司变动日',
    detail:'与已核实的更名成交分开列出。原成绩保留，重点查看是否跨过分红日。',target:'#tracking-overview'})
  if (companyEvents.length) triggers.push({id:'tracking-events',severity:'warning',
    title:'公司事件涉及 '+companyEvents.length+' 只股票',
    detail:'停牌、并购或代码变化后，先核对证券身份和实际对价。保留缺口，不把没有成交的报价当成收益。',target:'/tracking'})
  if (conflicts.length) triggers.push({id:'tracking-opens',severity:'monitor',
    title:distinctConflictCodes+' 只股票出现买入价差异',
    detail:'原模拟买价已锁定。到期时尝试核实原始开盘和持有期间的分红，核不上的继续留空。',target:'/tracking'})
  const hotspots = [...counts].map(([code, periods]) => ({ code, periods }))
    .sort((a, b) => b.periods - a.periods || a.code.localeCompare(b.code)).slice(0, 5)
  if (unpriced) triggers.push({ id: 'tracking-gaps', severity: 'blocker', title: `追踪有 ${unpriced} 个到期窗口仍要补价`,
    detail: hotspots.length ? `优先核对 ${hotspots.map(h => h.code).join('、')} 的开盘价。` : '核对同期基准和配对篮子数据。',
    target: '/tracking' })
  if (invalid) triggers.push({ id: 'tracking-invalid', severity: 'warning', title: `追踪有 ${invalid} 条记录未通过校验`,
    detail: '核对冻结版本和原排期后再复算。', target: '/validation' })
  const overview = groups.filter(g => g.version === latest?.strategy_version && (g.horizon === 5 || g.horizon === 20))
    .map(g => ({ strategy: g.strategy, name: textOrNull(g.name) ?? g.strategy, market: g.market, horizon: g.horizon,
      all: withDelta(g.all, g.periods), separated: withDelta(g.separated, g.periods.filter(p => p.separated)) }))
    .sort((a, b) => a.strategy.localeCompare(b.strategy) || a.market.localeCompare(b.market) || a.horizon - b.horizon)
  return { archiveCount: rawArchives.length, prospectiveCount: prospective.length, version: latest?.strategy_version ?? null,
    missingWindows: missing.length, missingBenchmark, hotspots, overview, eventOnly, unpriced, companyEvents,
    reviews,receiptCount, conflicts:conflicts.length, distinctConflictCodes }
}

function experimentStatus(input: Partial<Record<Source,unknown>>, triggers:Trigger[]) {
  const screener=record(input.screener), tracking=record(input.tracking)
  const health=record(screener.market_health), report=record(input.evolution)
  const summary=isEvolution(input.evolution) ? input.evolution:null
  const forward=isStudy(input.oversold)?input.oversold:null
  if (isRecord(input.evolution) && !summary) triggers.push({id:'adaptive-invalid',severity:'blocker',
    title:'进化实验未通过核验',detail:'本次不显示进度，核对原始记录。',target:'/lab/evolution'})
  if (isRecord(input.oversold) && !forward) triggers.push({id:'oversold-invalid',severity:'blocker',
    title:'超跌模拟未通过核验',detail:'本次不显示成绩，核对模拟账本。',target:'/tracking/oversold'})
  const marketStatus=(['US','HK'] as const).map(m=>{
    const region=record(health[m]), label=m==='US'?'美股':'港股'
    const market=summary?.markets[m]
    const missing=['missing','failed'].includes(String(region.status))
    if (missing) triggers.push({id:'scan-'+m,severity:'warning',title:label+'最近一次扫描未完成',
      detail:region.included?'仍展示上次名单，只结算旧记录。':'本轮没有新名单，继续结算旧记录。',target:'/'})
    const rounds=market?.mining?.rounds, current=rounds?.at(-1)
    const paid=market?.mining?.trials.filter(t=>t.round===current?.id && market.results[t.decision]).length
    const gaps=market && Object.keys(market.missing).length
    if (gaps) triggers.push({id:'evolution-gap-'+m,severity:'warning',title:label+'进化实验还有 '+gaps+' 期缺价',
      detail:'已锁定的名单和时间仍保留，等补齐价格后再复核。',target:'/lab/evolution'})
    if (market && ['suspect','stale','retained','coverage'].includes(market.stage))
      triggers.push({id:'evolution-stage-'+m,severity:'warning',title:label+'进化实验暂缓',
        detail:stages[market.stage]+'。查看固定池覆盖和最近一份名单。',target:'/lab/evolution'})
    if (market?.mining_status && ['retained','exhausted','late'].includes(market.mining_status))
      triggers.push({id:'mining-'+m,severity:'warning',title:label+'新公式挖掘需要查看',
        detail:mineStages[market.mining_status]+'。',target:'/lab/evolution'})
    const check=market?.checks.at(-1)
    if (check?.verdict==='review') triggers.push({id:'evolution-review-'+m,severity:'monitor',
      title:label+'轮换实验达到预设复核条件',detail:'请核对原始成交、风险和近期市场。正式规则未变。',target:'/lab/evolution'})
    return {m,label,missing,lastSuccess:timestamp(region.last_success),state:textOrNull(region.status),
      stage:market?stages[market.stage]:null,ready:market?Object.keys(market.results).length:null,
      decisions:market?.decisions.length, generation:current?.generation, paid:current?.pick?paid:null,
      formula:market?.mining_status?mineStages[market.mining_status]:null}
  })
  if (summary && ((timestamp(tracking.generated_at) && report.tracking_at!==tracking.generated_at) ||
      (textOrNull(screener.archive_id) && report.source!==screener.archive_id))) {
    triggers.push({id:'evolution-lag',severity:'warning',title:'进化实验沿用更早的名单或跟踪记录',
      detail:'网站已更新，研究尚未与本次同步。',target:'/lab/evolution'})
  }
  if (summary && Object.values(summary.studies).some(x=>x.status==='retained'))
    triggers.push({id:'studies-lag',severity:'warning',title:'部分研究沿用了上次记录',
      detail:'每日选股和研究可以分开更新，检查各报告的日期。',target:'/lab/evolution'})
  const usDay=countOrNull(record(tracking.settled_through).US)
  const lastAttempt=forward?.attempts.at(-1)
  if (forward && ((usDay && forward.through<usDay) ||
      (lastAttempt && ['failed','rejected','stale'].includes(lastAttempt.status))))
    triggers.push({id:'oversold-lag',severity:'warning',title:'超跌模拟需要核对',
      detail:usDay && forward.through<usDay?'结算交易日落后于主站。':attempts[lastAttempt!.status]+'。',target:'/tracking/oversold'})
  if (forward && Object.values(forward.accounts).some(book=>book.unknown>0))
    triggers.push({id:'oversold-gap',severity:'monitor',title:'超跌模拟存在未能判定的名单',
      detail:'证据不齐时跳过相应判定，数值保留未知。',target:'/tracking/oversold'})
  return {marketStatus, forward:forward?{through:forward.through,signals:forward.signals.length,
    last:lastAttempt?attempts[lastAttempt.status]:null}:null}
}

export type OpsSummary = ReturnType<typeof buildOpsSummary>

/** Aggregates only the supplied public snapshots. The reference instant is explicit for reproducibility. */
export function buildOpsSummary(input: Partial<Record<Source, unknown>>, referenceTime: number) {
  const triggers: Trigger[] = []
  const referenceDay = Number.isFinite(new Date(referenceTime).getTime()) ? hongKongDay.format(referenceTime) : null
  const sources = SOURCES.map(source => {
    const value = input[source]
    const generatedAt = timestamp(record(value).generated_at)
    const ageDays = generatedAt && referenceDay
      ? (Date.parse(referenceDay) - Date.parse(hongKongDay.format(Date.parse(generatedAt)))) / DAY_MS : null
    const state = !isRecord(value) ? 'unavailable' : ageDays === null ? 'unknown'
      : ageDays > 3 ? 'stale' : Date.parse(generatedAt!) > referenceTime ? 'future' : 'current'
    const label = SOURCE_NAMES[source]
    const issue = { unavailable: '读取失败', unknown: '生成时间待核对', stale: '数据已陈旧', future: '时间晚于巡检时刻', current: null }[state]
    if (issue) triggers.push({ id: `source-${source}`, severity: 'warning', title: `${label} · ${issue}`,
      detail: state === 'stale' ? `距巡检日 ${ageDays} 个自然日。核对云端生成和公开数据更新时间。` : '核对公开快照与本轮云端回执。',
      target: '#scan-health' })
    return { source, label, generatedAt, ageDays, state } as const
  })

  const screener = record(input.screener)
  const quality = record(screener.data_quality)
  const fundamentals = (['HK', 'US'] as const).map(market => fundamentalsHealth(marketFundamentals(screener, market), market))
  for (const f10 of fundamentals) {
    if (f10.state === 'available' || f10.state === 'not_applicable') continue
    const label = f10.market === 'HK' ? '港股 F10' : '美股 F10 双源'
    const issue = f10.state === 'intraday_reference' ? '盘中参考' : f10.state === 'unavailable' ? '核验不可用' : '尚无核验状态'
    triggers.push({ id: `f10-${f10.market}`, severity: f10.state === 'unavailable' ? 'warning' : 'monitor',
      title: `${label} · ${issue}`, detail: '收盘后核对报价日期、核验覆盖率与云端回执。', target: '#scan-health' })
  }
  const failedBatches = countOrNull(quality.failed_batches)
  if (failedBatches) triggers.push({ id: 'scan-batches', severity: 'blocker', title: `选股扫描有 ${failedBatches} 个失败批次`,
    detail: '核对行情覆盖及失败批次。', target: '#scan-health' })
  const scan = { fundamentals, failedBatches, coveragePct: finiteOrNull(quality.coverage_pct),
    requested: countOrNull(quality.requested_count ?? screener.universe_total),
    received: countOrNull(quality.received_count ?? quality.snapshot_count),
    afterFilter: countOrNull(screener.universe_after_filter) }
  const labCountdowns = labStatus(record(input.lab), triggers)
  const longHorizonStatus = longHorizon(record(input.longResearch), triggers)
  const researchStatus = researchHealth(record(input.research), triggers)
  const trackingOverview = trackingHealth(record(input.tracking), triggers)
  const pool = readPoolCheck(input.tracking)
  if (isRecord(input.tracking) && !pool) triggers.push({id:'pool-absent',severity:'monitor',
    title:'日线核对记录暂不可用',detail:'这份跟踪记录缺少完整的行情说明，不能确认行情已更新。',target:'#pool-check'})
  if (pool) {
    if (pool.issues) triggers.push({id:'pool-issues',severity:'warning',title:'历史行情有待核实的价格',
      detail:'核对异常行情后再使用相关回测。正式模拟的买卖另按成交凭证检查。',target:'#pool-check'})
    if (pool.late || pool.partial) triggers.push({id:'pool-lag',severity:'warning',title:'部分日线没有跟上结算日期',
      detail:'查看两地日线和指数的最后交易日。上次有效行情仍可查看。',target:'#pool-check'})
  }
  const experiments=experimentStatus(input,triggers)
  return { referenceDay, sources, scan, pool, experiments, labCountdowns, longHorizon: longHorizonStatus, researchStatus, trackingOverview,
    triggers: triggers.sort((a, b) => SEVERITY_ORDER[a.severity] - SEVERITY_ORDER[b.severity]) }
}
