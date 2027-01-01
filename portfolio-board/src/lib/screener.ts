import type { ScreenHit, ScreenerResults } from '../types/screener'

export type MarketFilter = 'ALL' | 'US' | 'HK'
export type SortKey = 'strategy' | 'code' | 'last_price' | 'change_rate' | 'circular_market_val' | 'factor_score'
  | 'turnover' | 'pe_ttm_ratio' | 'pb_ratio' | 'dividend_ratio_ttm' | 'volatility_20d_pct' | 'drawdown_120d_pct' | 'off_52w_high_pct'
export type SortDirection = 'asc' | 'desc'

export function isFiniteNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value)
}

export function marketOf(code: string) {
  return code.startsWith('US.') ? 'US' : code.startsWith('HK.') ? 'HK' : '?'
}

export function currencyOf(code: string) {
  return marketOf(code) === 'US' ? 'USD' : marketOf(code) === 'HK' ? 'HKD' : ''
}

export function formatNumber(value: unknown, digits = 2) {
  return isFiniteNumber(value) ? value.toFixed(digits) : '-'
}

export function marketValue(hit: ScreenHit) {
  const basis = marketValueBasis(hit)
  if (basis === 'us_total') {
    return isFiniteNumber(hit.us_total_market_val) ? hit.us_total_market_val : hit.circular_market_val
  }
  return basis === 'hk_listed' ? hit.hk_market_val : hit.circular_market_val
}

export function marketValueBasis(hit: ScreenHit) {
  return hit.market_cap_basis ?? (marketOf(hit.code) === 'US' && isFiniteNumber(hit.us_total_market_val) ? 'us_total' : undefined)
}

export function filterAndSortHits(
  hits: ScreenHit[],
  query: string,
  market: MarketFilter,
  sort: SortKey,
  direction: SortDirection,
) {
  const needle = query.trim().toLocaleLowerCase()
  const selected = hits.filter((hit) =>
    (market === 'ALL' || marketOf(hit.code) === market) &&
    (!needle || hit.code.toLocaleLowerCase().includes(needle) || hit.name.toLocaleLowerCase().includes(needle)),
  )
  if (sort === 'strategy') return selected
  const sign = direction === 'asc' ? 1 : -1
  return selected.map((hit, index) => ({ hit, index })).sort((a, b) => {
    if (sort === 'code') return sign * a.hit.code.localeCompare(b.hit.code) || a.index - b.index
    const av = sort === 'circular_market_val' ? marketValue(a.hit) : a.hit[sort]
    const bv = sort === 'circular_market_val' ? marketValue(b.hit) : b.hit[sort]
    // Missing values stay last for both sort directions; ties retain strategy order.
    if (!isFiniteNumber(av)) return isFiniteNumber(bv) ? 1 : a.index - b.index
    if (!isFiniteNumber(bv)) return -1
    return sign * (av - bv) || a.index - b.index
  }).map(({ hit }) => hit)
}

export function csvCell(value: unknown) {
  let text = value == null || (typeof value === 'number' && !Number.isFinite(value)) ? '' : String(value)
  // Spreadsheet formulas can be introduced after leading whitespace or control characters.
  if (typeof value === 'string' && /^[\s\u0000-\u001f]*[=+@-]/u.test(text)) text = `'${text}`
  return `"${text.replaceAll('"', '""')}"`
}

export function hitsToCsv(hits: ScreenHit[], strategyName: string, generatedAt: string) {
  const rows: unknown[][] = [[
    'strategy', 'generated_at', 'code', 'name', 'market', 'currency', 'last_price',
    'change_rate_pct', 'market_cap', 'turnover', 'factor_rank', 'factor_score',
    'factor_status', 'factor_as_of', 'reason', 'market_cap_basis', 'pe_ttm', 'pb',
    'dividend_yield_ttm_pct', 'fundamentals_source', 'fundamentals_fetched_at', 'report_period_end',
    'quote_time', 'low_52w', 'high_52w', 'off_52w_high_pct', 'volatility_20d_pct', 'drawdown_120d_pct', 'risk_as_of',
  ]]
  for (const hit of hits) rows.push([
    strategyName, generatedAt, hit.code, hit.name, marketOf(hit.code), currencyOf(hit.code),
    hit.last_price, hit.change_rate, marketValue(hit), hit.turnover,
    hit.factor_rank, hit.factor_score, hit.factor_status, hit.factor_as_of, hit.reason,
    marketValueBasis(hit), hit.pe_ttm_ratio, hit.pb_ratio, hit.dividend_ratio_ttm,
    hit.fundamentals_source, hit.fundamentals_fetched_at, hit.fundamentals_report_date,
    hit.quote_time, hit.lowest52weeks_price, hit.highest52weeks_price, hit.off_52w_high_pct,
    hit.volatility_20d_pct, hit.drawdown_120d_pct, hit.risk_as_of,
  ])
  return '\uFEFF' + rows.map((row) => row.map(csvCell).join(',')).join('\r\n') + '\r\n'
}

export function scanTimeInfo(generatedAt: string, now = Date.now()) {
  const timezoneKnown = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(generatedAt)
  const timestamp = timezoneKnown ? Date.parse(generatedAt) : NaN
  if (!Number.isFinite(timestamp)) return { display: generatedAt, ageHours: null, stale: false, future: false }
  const ageHours = (now - timestamp) / 3_600_000
  return {
    display: new Intl.DateTimeFormat('zh-CN', {
      timeZone: 'Asia/Hong_Kong', year: 'numeric', month: '2-digit', day: '2-digit',
      hour: '2-digit', minute: '2-digit', hour12: false,
    }).format(timestamp),
    ageHours,
    stale: ageHours > 72,
    future: ageHours < -1,
  }
}

export function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

export function countOrNull(value: unknown): number | null {
  return isFiniteNumber(value) && Number.isSafeInteger(value) && value >= 0 ? value : null
}

export function textOrNull(value: unknown): string | null {
  return typeof value === 'string' && value.trim() ? value : null
}

export function fundamentalsHealth(value: unknown, market: 'HK' | 'US') {
  const data = isRecord(value) ? value : {}
  const status = data.status
  const intradayCount = countOrNull(data.intraday_reference_count)
  const mode = data.quote_mode === 'intraday_reference' || status === 'intraday_reference' || data.status_reason === 'intraday_reference'
    ? 'intraday_reference' : data.quote_mode === 'completed_session' ? 'completed_session' : null
  const state = data.error || status === 'error' ? 'unavailable'
    : mode === 'intraday_reference' || (intradayCount ?? 0) > 0 ? 'intraday_reference'
    : status === 'ok' ? 'available'
    : status === 'unavailable' ? 'unavailable'
    : status === 'not_applicable' ? 'not_applicable' : 'unknown'
  const requested = countOrNull(data.requested_count)
  const verified = countOrNull(data.verified_count)
  const candidates = countOrNull(data.candidate_count)
  const denominator = market === 'US' ? candidates : requested
  const suppliedPct = data.candidate_verified_pct
  const verifiedPct = denominator === 0 ? null
    : isFiniteNumber(suppliedPct) && suppliedPct >= 0 && suppliedPct <= 100 ? suppliedPct
    : denominator && verified !== null && verified <= denominator ? verified / denominator * 100 : null
  const failures = Object.entries(isRecord(data.failure_reason_counts) ? data.failure_reason_counts : {}).flatMap(([reason, value]) => {
    const count = countOrNull(value)
    return count && /^[a-z][a-z0-9_]{0,59}$/.test(reason) && reason !== 'outside_candidate_envelope' ? [{ reason, count }] : []
  }).sort((a, b) => b.count - a.count || a.reason.localeCompare(b.reason))
  return { market, state, mode, verifiedPct, requested, verified, candidates, intradayCount, failures,
    matched: countOrNull(data.matched_count), dividends: countOrNull(data.dividend_available_count),
    source: textOrNull(data.source), fetchedAt: textOrNull(data.fetched_at), session: textOrNull(data.completed_session),
    noCandidates: data.status_reason === 'no_candidates',
  } as const
}

export function marketFundamentals(value: unknown, market: 'HK' | 'US') {
  const scan = isRecord(value) ? value : {}
  const summary = market === 'HK' ? scan.fundamentals : scan.us_fundamentals
  if (isRecord(summary)) return summary
  const strategies: unknown[] = Array.isArray(scan.strategies) ? scan.strategies : []
  const id = market === 'HK' ? 'value_dividend_hk' : 'value_dividend_us'
  const fallback = strategies.find(strategy => isRecord(strategy) && isRecord(strategy.meta) && strategy.meta.id === id)
  return isRecord(fallback) && isRecord(fallback.meta) ? fallback.meta.fundamentals : undefined
}

export function isScreenerResults(value: unknown): value is ScreenerResults {
  if (!isRecord(value) || typeof value.generated_at !== 'string' ||
      !isFiniteNumber(value.universe_total) || !isFiniteNumber(value.universe_after_filter) ||
      !Array.isArray(value.strategies)) return false
  return value.strategies.every((strategy) => {
    if (!isRecord(strategy) || !isRecord(strategy.meta) || !Array.isArray(strategy.hits)) return false
    const meta = strategy.meta
    return ['id', 'name', 'principle', 'source', 'risk'].every((key) => typeof meta[key] === 'string') &&
      ['active', 'watch', 'paused'].includes(String(meta.status)) &&
      isFiniteNumber(meta.hit_count) && isRecord(meta.params) &&
      Array.isArray(meta.markets) && meta.markets.every((market) => typeof market === 'string') &&
      strategy.hits.every((hit) => isRecord(hit) && typeof hit.code === 'string' &&
        typeof hit.name === 'string' && typeof hit.reason === 'string')
  })
}
