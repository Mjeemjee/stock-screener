import { validDate } from './validation'
import type { WatchItem } from '../hooks/useWatchlist'
import type { ScreenHit, ScreenerResults } from '../types/screener'
import type { Evaluation, TrackingData } from '../types/tracking'
import { csvCell, currencyOf, isFiniteNumber, marketOf, textOrNull, type MarketFilter } from './screener'

export type WatchlistSort = 'added' | 'volatility_asc' | 'drawdown_desc' | 'dividend_desc'
type SecuritiesData = Pick<TrackingData, 'securities'>
type HistoryData = Pick<TrackingData, 'archives' | 'evaluations' | 'securities'>
type ScanHit = { hit: ScreenHit; observedAt: string }
type StrategyMatch = { id: string; name: string }
type StockScan = { rows: ScanHit[]; strategies: Map<string, StrategyMatch> }
type FundamentalsField = 'pe_ttm_ratio' | 'pb_ratio' | 'dividend_ratio_ttm'
type CapField = 'us_total_market_val' | 'hk_market_val' | 'circular_market_val'
type CapBasis = 'us_total' | 'hk_listed' | 'circulating'

export interface FundamentalMetric {
  value: number | null
  source: string | null
  reportDate: string | null
}

export interface HoldingHistory {
  horizon: 5 | 20 | 60
  appearances: number
  matured: number
  missingPrices: number
  winRatePct: number | null
  meanNetReturnPct: number | null
  worstNetReturnPct: number | null
  bestNetReturnPct: number | null
}

// Feeds use both ISO timestamps and compact completed-session dates.
function timestamp(value?: string | null): number {
  if (!value) return Number.NEGATIVE_INFINITY
  const normalized = value.replace(/^(\d{4})(\d{2})(\d{2})$/, '$1-$2-$3').replaceAll('/', '-').replace(' ', 'T')
  const hasLocalTime = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?$/.test(normalized)
  const parsed = Date.parse(hasLocalTime ? normalized + 'Z' : normalized)
  return Number.isFinite(parsed) ? parsed : Number.NEGATIVE_INFINITY
}

function newestFirst(rows: ScanHit[], date: (row: ScanHit) => number) {
  return [...rows].sort((a, b) => {
    const first = date(a)
    const second = date(b)
    return first === second ? 0 : first > second ? -1 : 1
  })
}

function scanIndex(scan?: ScreenerResults | null) {
  const index = new Map<string, StockScan>()
  if (!scan) return index
  for (const { meta, hits } of scan.strategies) {
    if (meta.status === 'paused' || (meta.execution_status && meta.execution_status !== 'ok')) continue
    for (const hit of hits) {
      const entry: StockScan = index.get(hit.code) ?? { rows: [], strategies: new Map() }
      entry.rows.push({ hit, observedAt: scan.generated_at })
      entry.strategies.set(meta.id, { id: meta.id, name: meta.name })
      index.set(hit.code, entry)
    }
  }
  return index
}

function metric(row: ScanHit | undefined, field: FundamentalsField | CapField): FundamentalMetric {
  return {
    value: row?.hit[field] ?? null,
    source: textOrNull(row?.hit.fundamentals_source),
    reportDate: textOrNull(row?.hit.fundamentals_report_date),
  }
}

function marketCap(code: string, rows: ScanHit[]): FundamentalMetric & { basis: CapBasis | null } {
  const market = marketOf(code)
  const basis = market === 'US' ? 'us_total' : 'hk_listed'
  const field = market === 'US' ? 'us_total_market_val' : 'hk_market_val'
  const explicit = rows.find(({ hit }) =>
    (isFiniteNumber(hit[field]) && hit[field] > 0) ||
    (market === 'US' && hit.market_cap_basis === 'us_total' && isFiniteNumber(hit.circular_market_val) && hit.circular_market_val > 0))
  if (explicit && market !== '?') {
    const supplied = isFiniteNumber(explicit.hit[field]) && explicit.hit[field] > 0 ? field : 'circular_market_val'
    return { ...metric(explicit, supplied), basis }
  }
  const circulating = rows.find(({ hit }) =>
    (!hit.market_cap_basis || hit.market_cap_basis === 'circulating' || hit.market_cap_basis === 'hk_listed') &&
    isFiniteNumber(hit.circular_market_val) && hit.circular_market_val > 0)
  return {
    value: circulating?.hit.circular_market_val ?? null,
    basis: circulating ? 'circulating' : null,
    source: null,
    reportDate: null,
  }
}

function stockSnapshot(code: string, security: TrackingData['securities'][string] | undefined, hits: ScanHit[]) {
  const rows = security ? [...hits, { hit: security, observedAt: security.last_seen ?? '' }] : hits
  const observedRows = newestFirst(rows, row => timestamp(row.observedAt))
  const quoteRows = newestFirst(observedRows, ({ hit, observedAt }) => {
    const quoteTime = timestamp(hit.quote_time)
    return Number.isFinite(quoteTime) ? quoteTime : timestamp(observedAt)
  })
  const quote = quoteRows.find(({ hit }) => isFiniteNumber(hit.last_price) && hit.last_price > 0)?.hit
  const riskRows = newestFirst(observedRows, ({ hit }) => timestamp(hit.risk_as_of))
  const riskValue = (field: 'volatility_20d_pct' | 'median_turnover_20d') =>
    riskRows.find(({ hit }) => isFiniteNumber(hit[field]))?.hit[field] ?? null
  const drawdown = riskRows.find(({ hit }) => isFiniteNumber(hit.drawdown_120d_pct))?.hit
  const fundamentalsRows = newestFirst(observedRows, ({ hit, observedAt }) =>
    timestamp(hit.fundamentals_quote_date || hit.fundamentals_fetched_at || observedAt))
  const fundamental = (field: FundamentalsField) =>
    metric(fundamentalsRows.find(({ hit }) => isFiniteNumber(hit[field])), field)
  return {
    code, name: observedRows[0]?.hit.name, market: marketOf(code), currency: currencyOf(code),
    last_price: quote?.last_price ?? null,
    change_rate: isFiniteNumber(quote?.change_rate) ? quote.change_rate : null,
    quote_time: textOrNull(quote?.quote_time),
    volatility_20d_pct: riskValue('volatility_20d_pct'),
    drawdown_120d_pct: drawdown?.drawdown_120d_pct ?? null,
    median_turnover_20d: riskValue('median_turnover_20d'),
    risk_window_sessions: drawdown?.risk_window_sessions ?? null,
    fundamentals: {
      pe_ttm_ratio: fundamental('pe_ttm_ratio'),
      pb_ratio: fundamental('pb_ratio'),
      dividend_ratio_ttm: fundamental('dividend_ratio_ttm'),
      marketCap: marketCap(code, fundamentalsRows),
    },
  }
}

export function buildWatchlistRows(
  items: readonly WatchItem[],
  trackingData?: SecuritiesData | null,
  screenerResults?: ScreenerResults | null,
  { market = 'ALL', sort = 'added' }: { market?: MarketFilter; sort?: WatchlistSort } = {},
) {
  const scans = scanIndex(screenerResults)
  const rows = items.filter(item => market === 'ALL' || marketOf(item.code) === market).map(item => {
    const code = item.code.toUpperCase()
    const scan = scans.get(code)
    const { fundamentals, ...stock } = stockSnapshot(code, trackingData?.securities[code], scan?.rows ?? [])
    return {
      ...stock, ...item, name: stock.name || item.name,
      strategies: [...(scan?.strategies.values() ?? [])],
      pe_ttm_ratio: fundamentals.pe_ttm_ratio.value,
      pb_ratio: fundamentals.pb_ratio.value,
      dividend_ratio_ttm: fundamentals.dividend_ratio_ttm.value,
    }
  })
  if (sort === 'added') return rows
  const key = {
    volatility_asc: 'volatility_20d_pct', drawdown_desc: 'drawdown_120d_pct', dividend_desc: 'dividend_ratio_ttm',
  } as const
  const direction = sort === 'volatility_asc' ? 1 : -1
  return rows.sort((a, b) => {
    const x = a[key[sort]]
    const y = b[key[sort]]
    if (x === null) return y === null ? 0 : 1
    if (y === null) return -1
    return direction * (x - y)
  })
}

export type WatchlistRow = ReturnType<typeof buildWatchlistRows>[number]

export function watchlistToCsv(rows: readonly WatchlistRow[]) {
  const headers = [
    'code', 'name', 'market', 'currency', 'last_price', 'change_rate_pct', 'quote_time', 'strategies',
    'volatility_20d_pct', 'drawdown_120d_pct', 'risk_window_sessions', 'median_turnover_20d',
    'pe_ttm_ratio', 'pb_ratio', 'dividend_ratio_ttm', 'added_at',
  ]
  const values = rows.map(row => [
    row.code, row.name, row.market, row.currency, row.last_price, row.change_rate, row.quote_time,
    row.strategies.map(strategy => strategy.name).join(' / '), row.volatility_20d_pct, row.drawdown_120d_pct,
    row.risk_window_sessions, row.median_turnover_20d, row.pe_ttm_ratio, row.pb_ratio, row.dividend_ratio_ttm, row.added_at,
  ])
  return '\uFEFF' + [headers, ...values].map(row => row.map(csvCell).join(',')).join('\r\n') + '\r\n'
}

function stockHistory(code: string, data?: HistoryData | null) {
  const archives = new Map(data?.archives.map(archive => [archive.id, archive]))
  const market = marketOf(code)
  const cohorts = new Map<string, { frozenAt: number; row: Evaluation }>()
  for (const row of data?.evaluations ?? []) {
    if (row.market !== market || ![5,20,60].includes(row.horizon)) continue
    const archive = archives.get(row.snapshot_id)
    if (archive?.provenance !== 'prospective' || row.prospective === false) continue
    const frozenAt = timestamp(archive.frozen_at)
    if (!Number.isFinite(frozenAt)) continue
    const key = JSON.stringify([row.strategy_id, row.horizon, row.scheduled_entry_date ?? row.entry_date ?? row.snapshot_id])
    const existing = cohorts.get(key)
    if (!existing || frozenAt < existing.frozenAt ||
        (frozenAt === existing.frozenAt && row.snapshot_id < existing.row.snapshot_id)) {
      cohorts.set(key, { frozenAt, row })
    }
  }
  // Use the frozen selected basket before looking up the stock, so a later scan cannot add exposure retroactively.
  const holdings = [...cohorts.values()].flatMap(({ row }) => {
    const holding = row.baskets.selected?.holdings.find(item => item.code === code)
    return holding ? [{ row, holding }] : []
  })
  return ([5, 20, 60] as const).map(horizon => {
    const observations = holdings.filter(({ row }) => row.horizon === horizon)
    type Observation = typeof observations[number]
    function stats(items: Observation[], strict = false): HoldingHistory & { dueMissing: number; pending: number; noTrade: number } {
      const net = items.flatMap(({ row, holding }) =>
        row.entry_date != null && row.exit_date != null && holding.status === 'matured' &&
        isFiniteNumber(holding.return_pct) ? [holding.return_pct] : [])
      const matured = net.length
      const pending = items.filter(({row}) => row.exit_date == null).length
      const noTrade = items.filter(({row,holding}) => row.exit_date != null && holding.status === 'no_trade' && holding.return_pct === 0).length
      const dueMissing = items.length - matured - pending - noTrade
      const usable = matured && (!strict || !dueMissing)
      return {
        horizon, appearances: items.length, matured, dueMissing, pending, noTrade,
        missingPrices: items.filter(({ holding }) => holding.status === 'missing_entry' ||
          holding.status === 'missing_exit' || (holding.status === 'matured' && !isFiniteNumber(holding.return_pct))).length,
        winRatePct: usable ? net.filter(value => value > 0).length / matured * 100 : null,
        meanNetReturnPct: usable ? net.reduce((sum, value) => sum + value, 0) / matured : null,
        worstNetReturnPct: usable ? net.reduce((min, value) => Math.min(min, value)) : null,
        bestNetReturnPct: usable ? net.reduce((max, value) => Math.max(max, value)) : null,
      }
    }

    // Aggregate the same exposure once, after choosing each strategy's first locked list.
    // Never pick a better or more complete result among contradictory accounts.
    const byStart = new Map<number, Observation[]>()
    let conflicts = 0
    for (const item of observations) {
      const start = item.row.scheduled_entry_date ?? item.row.entry_date
      if (!start) { conflicts++; continue }
      const entries = byStart.get(start) ?? []
      entries.push(item)
      byStart.set(start, entries)
    }
    const windows: Observation[] = []
    const separated: Observation[] = []
    let freeFrom = 0
    let badSchedule = conflicts > 0
    let disputed = 0
    for (const [start, entries] of [...byStart].sort(([a],[b]) => a - b)) {
      const { row: first, holding: h } = entries[0]
      // Reserve the whole scheduled holding interval BEFORE seeing prices.
      // A disputed purchase cannot give a later overlapping winner the slot.
      const end = first.scheduled_exit_date ?? first.exit_date
      const reserve = start >= freeFrom
      if (!validDate(start) || !validDate(end) || start >= end) badSchedule = true
      else if (reserve) freeFrom = end
      if (entries.some(({row, holding}) =>
        row.entry_date !== first.entry_date || row.exit_date !== first.exit_date ||
        (row.entry_date != null && row.entry_date !== start) ||
        (row.scheduled_exit_date ?? row.exit_date) !== (first.scheduled_exit_date ?? first.exit_date) ||
        (row.scheduled_exit_date != null && row.exit_date != null && row.scheduled_exit_date !== row.exit_date) ||
        holding.status !== h.status || holding.entry_price !== h.entry_price ||
        holding.exit_price !== h.exit_price || !Object.is(holding.return_pct, h.return_pct))) {
        conflicts++
        if (reserve) disputed++
        if (entries.some(({row}) => (row.scheduled_exit_date ?? row.exit_date) !== end)) badSchedule = true
      } else {
        windows.push(entries[0])
        if (reserve) separated.push(entries[0])
      }
    }
    return { byStrategy: stats(observations), byOpening: stats(windows), conflicts,
      separated: badSchedule || disputed ? null : stats(separated, true) }
  })
}

export function summarizeStockHistory(code: string, trackingData?: HistoryData | null, screenerResults?: ScreenerResults | null) {
  const canonicalCode = code.toUpperCase()
  const scan = scanIndex(screenerResults).get(canonicalCode)
  const history = stockHistory(canonicalCode, trackingData)
  return {
    ...stockSnapshot(canonicalCode, trackingData?.securities[canonicalCode], scan?.rows ?? []),
    // Preserve the two original projections for existing consumers.
    periods: history.filter(p => p.byStrategy.horizon !== 60).map(({ byStrategy }) => {
      const { dueMissing: _due, pending: _pending, noTrade: _cash, ...period } = byStrategy
      return period
    }),
    windows: history,
  }
}
