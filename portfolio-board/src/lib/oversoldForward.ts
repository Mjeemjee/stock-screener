/** Public projection of the paper accounts. Decisions and returns come from the daily ledger. */
export const options = ['S20', 'SM60', 'SM60W'] as const
export type Candidate = typeof options[number]
export type Key = Candidate | 'B20' | 'B60' | 'B60W'
export const variants = {
  S20: { name: '20 日企稳', field: 'steady', base: 'B20', horizon: 20, wait: 0 },
  SM60: { name: '60 日限仓', field: 'combo', base: 'B60', horizon: 60, wait: 0 },
  SM60W: { name: '60 日限仓 · 等 5 日', field: 'combo', base: 'B60W', horizon: 60, wait: 5 },
} as const
export type Amount = number | null
export const reasons = {
  planned: '按计划模拟', same_open: '同一次开盘已记录', holding: '上期还没到期',
  waiting: '到期后等 5 个交易日', unknown: '资料缺失，跳过本次', no_signal: '没有符合条件的股票',
}
export const attempts = {
  recorded: '已记录新名单', failed: '这次扫描失败，只更新了已有记录', settle: '这次只更新已有记录',
  duplicate: '名单已记录，已跳过重复项', stale: '名单已过时，未补选', rejected: '名单未通过检查，已跳过',
}
export const sources = { nasdaq: 'Nasdaq 主表', nasdaq_table: 'Nasdaq 备用表', nasdaq_directory: 'Nasdaq 交易目录（覆盖较少）' }
type Reason = keyof typeof reasons
type Attempt = keyof typeof attempts
export type Signal = {
  snapshot: string; signal: number; decided_at: string; frozen_at: string; entry: number
  source: keyof typeof sources; candidate_count: number; draw_pct: Amount; peak: Amount
  base: string[]; steady: string[] | null; combo: string[] | null; gaps: string[]
  steady_count: number; combo_count: number; missing_quotes: number; counts: Record<string, number>
}
export type Leg = {
  code: string; weight_pct: number; raw_entry: Amount; entry: Amount; exit: Amount
  gross_pct: Amount; source: 'yahoo_adjusted' | 'tencent_qfq' | null
}
type Trade = { return_pct: Amount; fees: Amount; legs: Leg[]; missing: string[] }
type Account = Omit<Trade, 'legs'> & { balance: Amount; paid_fees?: number; estimated_sale_fee?: number }
export type Period = {
  snapshot: string; entry: number; exit: number; eligible: number; state: 'planned' | 'holding' | 'closed' | 'missing'
  as_of: Amount; portfolio: Trade; original: Trade; spy_pct: Amount; spy_entry: Amount; spy_exit: Amount
  gap_spy: Amount; gap_base: Amount; missing: string[]
}
export type Book = {
  log: Reason[]; periods: Period[]; normal: Account; stress: Account; matched: Account
  completed: number; unknown: number; beat_original: number; beat_spy: number; beat_both: number
  horizon: number; wait: number
}
export type OpeningCheck = {
  code: string; entry: number; end: number; initial: number; current: number
  final: boolean; source: NonNullable<Leg['source']>
}

/** Older snapshots exposed the registered raw opening inside each leg only.
 *  Show a difference as a question, never infer an unconfirmed loss or dividend. */
export function openingChecks(r: Study): OpeningCheck[] {
  if (r.opening_checks) return r.opening_checks
  const found = new Map<string, OpeningCheck>()
  for (const book of Object.values(r.accounts)) {
    for (const p of book.periods) {
      if (p.as_of === null || p.state === 'closed') continue
      for (const leg of [...p.portfolio.legs, ...p.original.legs]) {
        if (!leg.source || leg.raw_entry === null || leg.entry === null || leg.exit === null ||
            Math.abs(leg.raw_entry - leg.entry) <= 0.00501) continue
        found.set([leg.code, p.entry, p.as_of].join('/'), { code: leg.code, entry: p.entry,
          end: p.as_of, source: leg.source, initial: leg.raw_entry, current: leg.entry, final: false })
      }
    }
  }
  return [...found.values()]
}

export function observationChanges(r: Study) {
  const point = r.observations.at(-1)
  if (!point || point.day !== r.through) return []
  return (['S20', 'B20', 'SM60', 'B60', 'SM60W', 'B60W', 'SPY'] as const).flatMap(key => {
    const before = point[key]
    const now = key === 'SPY' ? r.spy_pct : r.accounts[key].normal.return_pct
    if (before === now) return []
    return [{ key, before, now }]
  })
}

export type Study = {
  mark_digest?: string; opening_checks?: OpeningCheck[]
  schema: number; version: string; through: number; start: Amount; generated_at: string
  signals: Signal[]; attempts: { at: string; status: Attempt; through: number }[]
  rules: { cost_bps: number; stress_bps: number; capital: number; paired_min: number }
  accounts: Record<Key, Book>; spy_pct: Amount
  index_prices?: { entry: number; mark: number; source: 'yahoo_adjusted' | 'tencent_qfq' }
  observations: ({ day: number } & Record<Key | 'SPY', Amount>)[]
  risk: Record<Key | 'SPY', { drawdown_pct: Amount; observed: number; missing_days: number }>
}

const amount = (v: unknown) => v === null || Number.isFinite(v)
const date = (v: number) => Number.isInteger(v) && v >= 20000101 && v <= 29991231
const counts = (...items: number[]) => items.every(n => Number.isInteger(n) && n >= 0)
const codes = (xs: string[]) => Array.isArray(xs) && xs.length === new Set(xs).size &&
  xs.every(x => typeof x === 'string' && /^US\.[A-Z0-9][A-Z0-9.-]{0,29}$/.test(x))
const known = (v: string, keys: object) => typeof v === 'string' && Object.hasOwn(keys, v)
const stamp = (v: string) => typeof v === 'string' && Number.isFinite(Date.parse(v))
const money = (a: Account | Trade) => amount(a.return_pct) && amount(a.fees) && codes(a.missing) &&
  (!a.missing.length || (a.return_pct == null && a.fees == null))
function validTrade(t: Trade) {
  return money(t) && Array.isArray(t.legs) && t.legs.length > 0 && codes(t.legs.map(x => x.code)) &&
    t.legs.every(x => Number.isFinite(x.weight_pct) && x.weight_pct > 0 &&
      [x.raw_entry, x.entry, x.exit, x.gross_pct].every(amount) &&
      [null, 'yahoo_adjusted', 'tencent_qfq'].includes(x.source) &&
      (x.gross_pct === null ? x.exit === null :
        (x.entry !== null && x.exit !== null && x.entry > 0 && x.exit > 0 && !!x.source &&
          100 * ((x.exit - 0.00000051) / (x.entry + 0.00000051) - 1) - 0.00000051 <= x.gross_pct &&
          100 * ((x.exit + 0.00000051) / (x.entry - 0.00000051) - 1) + 0.00000051 >= x.gross_pct))) &&
    Math.abs(t.legs.reduce((n, x) => n + x.weight_pct, 0) - 100) < 0.001
}

export function isStudy(value: unknown): value is Study {
  try {
    const r = value as Study
    if (r?.schema !== 1 || r.version !== 'oversold-forward-v1' || !stamp(r.generated_at) ||
        r.rules.cost_bps !== 15 || r.rules.stress_bps !== 30 || r.rules.capital !== 10000 ||
        r.rules.paired_min !== 30 || !date(r.through) || !amount(r.spy_pct) ||
        !Array.isArray(r.attempts) || !r.attempts.every(a => stamp(a.at) && known(a.status, attempts) && date(a.through)) ||
        !Array.isArray(r.signals) || r.start !== (r.signals[0]?.entry ?? null) || !Array.isArray(r.observations)) return false
    if (r.mark_digest !== undefined || r.opening_checks !== undefined) {
      if (!r.mark_digest || !/^[a-f0-9]{64}$/.test(r.mark_digest) || !Array.isArray(r.opening_checks) ||
          !r.opening_checks.every(c => codes([c.code]) && date(c.entry) && date(c.end) && r.start !== null &&
            c.entry >= r.start && c.end >= c.entry && c.end <= r.through &&
            Number.isFinite(c.initial) && Number.isFinite(c.current) && c.initial > 0 && c.current > 0 &&
            Math.abs(c.initial - c.current) > 0.005 && typeof c.final === 'boolean' &&
            ['yahoo_adjusted', 'tencent_qfq'].includes(c.source))) return false
      if (new Set(r.opening_checks.map(c => [c.code, c.entry, c.end].join('/'))).size !== r.opening_checks.length) return false
    }
    if (r.spy_pct !== null && (!r.index_prices || !Number.isFinite(r.index_prices.entry) ||
      r.index_prices.entry <= 0 || !Number.isFinite(r.index_prices.mark) || r.index_prices.mark <= 0 ||
      !['yahoo_adjusted', 'tencent_qfq'].includes(r.index_prices.source))) return false
    const ids = new Set(r.signals.map(s => s.snapshot))
    if (ids.size !== r.signals.length || !r.signals.every(s => /^[a-f0-9]{24}$/.test(s.snapshot) &&
        date(s.signal) && date(s.entry) && s.entry > s.signal && stamp(s.decided_at) && stamp(s.frozen_at) &&
        known(s.source, sources) && counts(s.candidate_count, s.steady_count, s.combo_count, s.missing_quotes) &&
        s.steady_count <= s.candidate_count && s.combo_count <= s.steady_count &&
        amount(s.draw_pct) && (s.peak === null || date(s.peak)) && codes(s.base) && codes(s.gaps) &&
        [s.steady, s.combo, s.base].every(a => a === null || (codes(a) && a.length <= 10)) &&
        counts(...Object.values(s.counts)))) return false
    const keys: (Key | 'SPY')[] = ['S20', 'SM60', 'SM60W', 'B20', 'B60', 'B60W', 'SPY']
    return keys.every(key => {
      const risk = r.risk[key]
      if (!amount(risk.drawdown_pct) || !counts(risk.observed, risk.missing_days) ||
          !r.observations.every((m, i) => date(m.day) && m.day <= r.through && amount(m[key]) &&
            (!i || m.day > r.observations[i - 1].day))) return false
      if (key === 'SPY') return true
      const b = r.accounts[key]
      return b.horizon === (key.endsWith('20') ? 20 : 60) && b.wait === (key.endsWith('W') ? 5 : 0) &&
        Array.isArray(b.log) && b.log.length === r.signals.length && b.log.every(x => known(x, reasons)) &&
        counts(b.completed, b.unknown, b.beat_original, b.beat_spy, b.beat_both) &&
        [b.normal, b.stress, b.matched].every(a => money(a) && amount(a.balance) &&
          (a.balance === null || (Number.isFinite(a.paid_fees) && Number.isFinite(a.estimated_sale_fee)))) &&
        Array.isArray(b.periods) && b.completed === b.periods.filter(p => p.state === 'closed').length &&
        b.unknown === b.periods.filter(p => p.state === 'missing').length &&
        b.periods.length === b.log.filter(x => x === 'planned').length &&
        b.periods.every((p, i) => ids.has(p.snapshot) && date(p.entry) && date(p.exit) &&
          date(p.eligible) && p.exit > p.entry && p.eligible >= p.exit && (!i || p.entry >= b.periods[i - 1].eligible) &&
          ['planned', 'holding', 'closed', 'missing'].includes(p.state) && codes(p.missing) &&
          (p.as_of === null || date(p.as_of)) && [p.spy_pct, p.spy_entry, p.spy_exit, p.gap_base, p.gap_spy].every(amount) &&
          validTrade(p.portfolio) && validTrade(p.original) &&
          (p.state !== 'closed' || (!p.missing.length && p.as_of === p.exit && p.gap_base !== null && p.gap_spy !== null)))
    })
  } catch { return false }
}

export function day(v: Amount) {
  return v === null ? '待定' : String(v).replace(/^(\d{4})(\d{2})(\d{2})$/, '$1-$2-$3')
}
export function signed(v: Amount, unit = '%') {
  if (v == null) return '—'
  const n = Math.abs(v) < 0.005 ? 0 : v
  return (n > 0 ? '+' : '') + n.toFixed(2) + unit
}
export const relative = (x: Amount, y: Amount) => x === null || y === null ? null : x - y
export function position(r: Study, key: Candidate) {
  const b = r.accounts[key]
  const last = b.periods.at(-1)
  const live = last && (last.state === 'planned' || r.through < last.exit) ? last : undefined
  const record = b.log.at(-1)
  const missing = record === 'unknown' && !live
  const left = live?.portfolio.legs.filter(leg => leg.code !== 'US.SPY') ?? []
  const exposure = live ? (key === 'S20' ? 100 : left.length * 10) : 0
  const idle = key === 'S20' ? '现金' : 'SPY'
  const waiting = last && !live && last.eligible > r.through && last.eligible > last.exit
  const state = !r.signals.length ? '等待名单' : live?.state === 'planned' ? '等待开盘' :
    live?.state === 'missing' ? '等待补价' : live ? '模拟持有' : missing ? '无法判定' :
    waiting ? '等待下一轮' : key === 'S20' ? '保留现金' : '仅配置 SPY'
  return { live, last, left, idle, state, waiting, missing, exposure }
}
