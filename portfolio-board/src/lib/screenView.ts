import type { ScreenHit } from '../types/screener'
import type { MarketFilter, SortDirection, SortKey } from './screener'

export type ColumnView = 'quote' | 'risk' | 'valuation'
export type Move = 'all' | 'up' | 'flat' | 'down'
export const METRICS = {
  yield: { key: 'dividend_ratio_ttm', label: '股息率 TTM', unit: '%', absolute: false },
  pe: { key: 'pe_ttm_ratio', label: '市盈率 TTM', unit: '倍', absolute: false },
  pb: { key: 'pb_ratio', label: '市净率', unit: '倍', absolute: false },
  volatility: { key: 'volatility_20d_pct', label: '20 日年化波动', unit: '%', absolute: false },
  drawdown: { key: 'drawdown_120d_pct', label: '120 日回撤幅度', unit: '%', absolute: true },
  offHigh: { key: 'off_52w_high_pct', label: '距 52 周高点', unit: '%', absolute: true },
} as const
export type Metric = keyof typeof METRICS
export type RangeInput = { metric: Metric; lower: string; upper: string }
export type MetricRange = { metric: Metric; lower: number | null; upper: number | null }
export const METRIC_IDS = Object.keys(METRICS) as Metric[]

export function metricValue(hit: ScreenHit, metric: Metric) {
  const { key, absolute } = METRICS[metric]
  const value = hit[key]
  if (typeof value !== 'number' || !Number.isFinite(value)) return null
  // Use precisely the value displayed in the table, including the two-decimal rounding.
  return Number((absolute ? Math.abs(value) : value).toFixed(2))
}

export function readRange({ metric, lower, upper }: RangeInput): MetricRange | string {
  const parse = (raw: string) => {
    const s = raw.trim()
    if (!s) return null
    return /^-?(?:\d{1,12}(?:\.\d{0,2})?|\.\d{1,2})$/.test(s) ? Number(s) : NaN
  }
  const low = parse(lower)
  const high = parse(upper)
  if (low === null && high === null) return '请填入下限或上限。'
  if (Number.isNaN(low) || Number.isNaN(high)) return '请填数字，最多保留两位小数。'
  if (metric !== 'pe' && metric !== 'pb' && ((low ?? 0) < 0 || (high ?? 0) < 0)) return '请用非负数填写幅度。'
  if (low !== null && high !== null && low > high) return '下限不能超过上限。'
  return { metric, lower: low, upper: high }
}

export function formatRange({ metric, lower, upper }: MetricRange) {
  const { label, unit } = METRICS[metric]
  const bounds = lower === null ? '≤ ' + upper + unit : upper === null ? '≥ ' + lower + unit :
    lower === upper ? '= ' + lower + unit : lower + unit + ' 至 ' + upper + unit
  return label + ' ' + bounds
}

export function matchesRanges(hit: ScreenHit, ranges: MetricRange[]) {
  return ranges.every(({ metric, lower, upper }) => {
    const value = metricValue(hit, metric)
    return value !== null && (lower === null || value >= lower) && (upper === null || value <= upper)
  })
}

function decodeRanges(params: URLSearchParams) {
  const ranges: MetricRange[] = []
  for (const text of params.getAll('range').slice(0, METRIC_IDS.length)) {
    const parts = text.split(':')
    const metric = METRIC_IDS.find(id => id === parts[0])
    if (!metric || parts.length !== 3 || ranges.some(range => range.metric === metric)) continue
    const parsed = readRange({ metric, lower: parts[1], upper: parts[2] })
    if (typeof parsed !== 'string') ranges.push(parsed)
  }
  return ranges
}

export type ScreenView = {
  strategy: string
  q: string
  market: MarketFilter
  sort: SortKey
  dir: SortDirection
  view: ColumnView
  move: Move
  watch: boolean
  scored: boolean
  focus: string
  ranges: MetricRange[]
}

export const DEFAULT_VIEW: ScreenView = {
  strategy: '', q: '', market: 'ALL', sort: 'strategy', dir: 'desc',
  view: 'quote', move: 'all', watch: false, scored: false, focus: '', ranges: [],
}
export const SORT_LABELS: Record<SortKey, string> = {
  strategy: '策略原序', code: '股票代码', last_price: '价格（原币）', change_rate: '当日涨跌',
  circular_market_val: '市值（原币）', factor_score: '因子评分',
  turnover: '成交额（原币）', pe_ttm_ratio: '市盈率 TTM', pb_ratio: '市净率', dividend_ratio_ttm: '股息率 TTM',
  volatility_20d_pct: '20 日年化波动', drawdown_120d_pct: '120 日最大回撤', off_52w_high_pct: '距 52 周高点',
}
export const VIEWS: Record<ColumnView, string> = { quote: '行情', valuation: '估值', risk: '风险' }
export const MOVES: Record<Move, string> = { all: '不限涨跌', up: '上涨', flat: '平盘', down: '下跌' }

export function decodeView(params: URLSearchParams): ScreenView {
  function choice<T extends string>(key: string, list: readonly T[], fallback: T) {
    return list.find(option => option === params.get(key)) ?? fallback
  }
  const sort = choice('sort', Object.keys(SORT_LABELS) as SortKey[], 'strategy')
  return {
    strategy: (params.get('strategy') ?? '').slice(0, 120),
    q: (params.get('q') ?? '').slice(0, 80),
    market: choice('market', ['ALL', 'HK', 'US'] as const, 'ALL'),
    sort,
    dir: sort === 'strategy' ? 'desc' : choice('dir', ['desc', 'asc'] as const, 'desc'),
    view: choice('view', ['quote', 'risk', 'valuation'] as const, 'quote'),
    move: choice('move', ['all', 'up', 'flat', 'down'] as const, 'all'),
    watch: params.get('watch') === '1',
    scored: params.get('scored') === '1',
    focus: (params.get('focus') ?? '').slice(0, 48),
    ranges: decodeRanges(params),
  }
}

export function encodeView(view: ScreenView) {
  const params = new URLSearchParams()
  for (const key of Object.keys(DEFAULT_VIEW) as (keyof ScreenView)[]) {
    if (key === 'ranges') {
      for (const { metric, lower, upper } of view.ranges) params.append('range', [metric, lower, upper].join(':'))
      continue
    }
    const value = view[key]
    if (value === DEFAULT_VIEW[key] || (key === 'dir' && view.sort === 'strategy')) continue
    params.set(key, typeof value === 'boolean' ? '1' : value)
  }
  return params
}

export function moveOf(hit: ScreenHit): Move | null {
  const rate = hit.change_rate
  if (typeof rate !== 'number' || !Number.isFinite(rate)) return null
  return rate > 0 ? 'up' : rate < 0 ? 'down' : 'flat'
}

export function rangePosition(hit: ScreenHit) {
  const { lowest52weeks_price: low, highest52weeks_price: high, last_price: now } = hit
  if (typeof low !== 'number' || typeof high !== 'number' || typeof now !== 'number'
    || ![low, high, now].every(Number.isFinite) || high <= low || low < 0 || now < low || now > high) return null
  return (now - low) / (high - low) * 100
}

export type SavedScreen = { name: string; search: string }
export const SAVED_KEY = 'desk.savedScreens.v1'
export function parseSaved(raw: string): SavedScreen[] {
  try {
    const values: unknown = JSON.parse(raw)
    if (!Array.isArray(values)) return []
    const results: SavedScreen[] = []
    for (const item of values.slice(0, 40)) {
      if (!item || typeof item.name !== 'string' || !item.name.trim() || typeof item.search !== 'string') continue
      const name = item.name.trim().slice(0, 32)
      if (results.some(r => r.name === name)) continue
      const view = decodeView(new URLSearchParams(item.search))
      results.push({ name, search: encodeView({ ...view, focus: '' }).toString() })
    }
    return results
  } catch { return [] }
}
