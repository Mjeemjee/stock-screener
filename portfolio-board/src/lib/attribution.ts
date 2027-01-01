import type { Basket, TrackingData } from '@/types/tracking'
import { validationGroups, type ValidationGroup } from './validation'

type TrackingInput = Pick<TrackingData, 'archives' | 'evaluations'> | null | undefined
interface AttributionFilter {
  strategyId: string
  market: string
  horizon: number
  version?: string
}

export const CAPITAL_AMOUNTS = [10000, 20000, 30000, 100000, 300000] as const
export const BASKET_SIZES = [3, 5, 10] as const
export const USD_HKD = 7.80
export const HK_ROUND_TRIP_MINIMUM = 36
const US_SIDE_MINIMUM = 1.99
const US_CLEARING_PER_SHARE = 0.003

type Holding = Basket['holdings'][number]
type SettledHolding = Holding & { return_pct: number }
type ContributionGroup = 'added' | 'dropped' | 'overlap'
export interface Contribution {
  group: ContributionGroup
  entryDate: number
  code: string
  netPct: number
  contributionPp: number
}

const finite = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value)
const positivePrice = (value: unknown): value is number => finite(value) && value > 0

function positions(basket: Basket | undefined) {
  if (basket?.complete !== true || !finite(basket.return_pct) || basket.count < 1 ||
    basket.known_count !== basket.count || !Array.isArray(basket.holdings) ||
    basket.holdings.length !== basket.count) return null

  const result = new Map<string, SettledHolding>()
  for (const holding of basket.holdings) {
    if (!holding?.code || result.has(holding.code) || !finite(holding.return_pct) ||
      !['matured', 'no_trade'].includes(holding.status)) return null
    result.set(holding.code, { ...holding, return_pct: holding.return_pct })
  }
  return result
}

function matchingGroup(data: TrackingInput, { strategyId, market, horizon, version }: AttributionFilter) {
  if (!data) return undefined
  return validationGroups(data).groups.find(group => group.strategy === strategyId &&
    group.market === market && group.horizon === horizon && (version === undefined || group.version === version))
}

/** Equal-weight attribution, including all windfalls. Cash is a sensitivity check only. */
export function explainOversold(data: TrackingInput, market: string, horizon: number) {
  return explainOversoldGroups(data ? validationGroups(data).groups : [], market, horizon)
}

export function explainOversoldGroups(groups: ValidationGroup[], market: string, horizon: number) {
  const group = groups.find(g => g.market === market && g.strategy === 'oversold_watch' &&
    g.horizon === horizon && g.all.complete > 0)
  if (!group || group.all.net == null || group.all.benchmark == null) return null
  const contributions = new Map<string, { code: string; count: number; points: number }>()
  const periods = group.periods.filter(p => p.state === 'complete')
  for (const p of periods) {
    const holdings = positions(p.row.baskets.selected)
    if (!holdings) return null
    let total = 0
    for (const h of holdings.values()) {
      total += h.return_pct / holdings.size
      const item = contributions.get(h.code) ?? { code: h.code, count: 0, points: 0 }
      item.points += h.return_pct / holdings.size / periods.length
      item.count++
      contributions.set(h.code, item)
    }
    if (Math.abs(total - p.row.baskets.selected.return_pct!) > 0.00001) return null
  }
  const ranked = [...contributions.values()].sort((a,b) => b.points - a.points || a.code.localeCompare(b.code))
  const best = ranked.find(r => r.points > 0)
  return { version: group.version, newer: groups[0] !== group, ranked, best,
    stats: group.all, separate: group.separated, cash: best ? group.all.net - best.points : null,
    recent: periods.slice(-4).reverse() }
}

// These transactions paid fixed cash to ordinary shareholders. Never treat the amount as an open.
const mergers = new Map<string, { date: number; cash: number; url: string }>([
  ['US.ITGR', {date: 20261117, cash: 127, url: 'https://www.sec.gov/Archives/edgar/data/1114483/000095010326017597/dp256691_ex9902.htm'}],
  ['US.TECH', {date: 20261202, cash: 73, url: 'https://www.sec.gov/Archives/edgar/data/842023/000114036126046493/ef20086889_8k.htm'}],
  ['US.OGN', {date: 20261211, cash: 14, url: 'https://www.sec.gov/Archives/edgar/data/1821825/000119312526493929/d269449d8k.htm'}],
])

export function cashComparison(basket: Basket | undefined, entry: number | null, exit: number | null, bps: number) {
  if (!basket || basket.complete || !entry || !exit || entry >= exit || !finite(bps) || bps < 0 || bps >= 10000 ||
    !basket.count || basket.holdings.length !== basket.count || new Set(basket.holdings.map(h=>h.code)).size !== basket.count) return null
  const events = []
  let net = 0
  const fee = bps / 10000
  for (const h of basket.holdings) {
    if (finite(h.return_pct) && ['matured','no_trade'].includes(h.status)) {
      net += h.return_pct
      continue
    }
    const action = mergers.get(h.code)
    if (!action || h.status !== 'missing_exit' || h.return_pct !== null || !positivePrice(h.entry_price) ||
        entry >= action.date || exit < action.date || entry < 20261001) return null
    events.push({code: h.code, ...action})
    net += 100 * (action.cash / h.entry_price * (1-fee)/(1+fee) - 1)
  }
  return events.length ? { events, net: net / basket.count } : null
}

export function computeRerankAttribution(data: TrackingInput, filter: AttributionFilter) {
  return groupAttribution(matchingGroup(data, filter))
}

export function groupAttribution(group?: ValidationGroup) {
  const totals = { added: 0, dropped: 0, overlap: 0 }
  const details: Contribution[] = []
  let maturePeriods = 0
  let changedPeriods = 0

  for (const { row, entry } of group?.periods ?? []) {
    if (!row.entry_date || !row.exit_date) continue
    const selected = positions(row.baskets?.selected)
    const original = positions(row.baskets?.original)
    if (!selected || !original) continue
    maturePeriods++
    let changed = false

    for (const holding of selected.values()) {
      const prior = original.get(holding.code)
      const contributionPp = holding.return_pct / selected.size - (prior ? prior.return_pct / original.size : 0)
      const category = prior ? 'overlap' : 'added'
      totals[category] += contributionPp
      details.push({ group: category, entryDate: entry, code: holding.code, netPct: holding.return_pct, contributionPp })
      if (!prior) changed = true
    }
    for (const holding of original.values()) {
      if (selected.has(holding.code)) continue
      const contributionPp = -holding.return_pct / original.size
      totals.dropped += contributionPp
      details.push({ group: 'dropped', entryDate: entry, code: holding.code, netPct: holding.return_pct, contributionPp })
      changed = true
    }
    if (changed) changedPeriods++
  }

  const addedPp = maturePeriods ? totals.added / maturePeriods : null
  const droppedPp = maturePeriods ? totals.dropped / maturePeriods : null
  const overlapPp = maturePeriods ? totals.overlap / maturePeriods : null
  const order = (a: Contribution, b: Contribution) => a.entryDate - b.entryDate || a.code.localeCompare(b.code)
  return {
    version: group?.version, maturePeriods, changedPeriods, hasRerankDiff: changedPeriods > 0,
    addedPp, droppedPp, overlapPp,
    totalPp: maturePeriods ? (totals.added + totals.dropped + totals.overlap) / maturePeriods : null,
    topPositive: details.filter(item => item.contributionPp > 0)
      .sort((a, b) => b.contributionPp - a.contributionPp || order(a, b)).slice(0, 3),
    topNegative: details.filter(item => item.contributionPp < 0)
      .sort((a, b) => a.contributionPp - b.contributionPp || order(a, b)).slice(0, 3),
  }
}

export interface SmallCapitalFilter extends AttributionFilter {
  capitalHkd: (typeof CAPITAL_AMOUNTS)[number]
  topN: (typeof BASKET_SIZES)[number]
}

const cents = (value: number) => Math.round((value + value * Number.EPSILON) * 100) / 100

// M4 fixed-plan model. Each entry/exit is a single order.
function usOrderFees(shares: number, price: number, sell = false) {
  const notional = shares * price
  const cap = notional * 0.005
  const commission = Math.max(0.99, Math.min(cap, shares * 0.0049))
  const platform = Math.max(1, Math.min(cap, shares * 0.005))
  const clearing = cents(shares * US_CLEARING_PER_SHARE)
  const cat = cents(shares * 0.000003)
  const sec = sell ? Math.max(0.01, cents(notional * 0.0000206)) : 0
  const taf = sell ? Math.min(9.79, Math.max(0.01, cents(shares * 0.000195))) : 0
  return cents(commission) + cents(platform) + clearing + cat + sec + taf
}

function affordableShares(price: number, budget: number) {
  let low = 0
  // Clearing rounds to cents, so 0.005 USD of headroom preserves the upper bound.
  let high = Math.floor((budget + 0.005) / (price + US_CLEARING_PER_SHARE))
  while (low < high) {
    const shares = Math.floor((low + high + 1) / 2)
    if (shares * price + usOrderFees(shares, price) <= budget + budget * Number.EPSILON) low = shares
    else high = shares - 1
  }
  return low
}

export function simulateSmallCapital(data: TrackingInput, filter: SmallCapitalFilter) {
  return replayCapital(matchingGroup(data, filter), filter)
}

export function compareCapitalTiers(data: TrackingInput, filter: Omit<SmallCapitalFilter, 'capitalHkd'>) {
  const group = matchingGroup(data, filter)
  return CAPITAL_AMOUNTS.map(capitalHkd => ({
    capitalHkd, ...replayCapital(group, { ...filter, capitalHkd }),
  }))
}

function replayCapital(group: ReturnType<typeof matchingGroup>, filter: SmallCapitalFilter) {
  const { market, capitalHkd, topN } = filter
  const lotSizeUnavailable = market === 'HK'
  const capitalUsd = capitalHkd / USD_HKD
  let maturePeriods = 0
  let replayedPeriods = 0
  let boughtSlots = 0
  let fullyBoughtPeriods = 0
  let deployed = 0
  let gross = 0
  let fees = 0

  for (const { row } of group?.periods ?? []) {
    if (!row.entry_date || !row.exit_date) continue
    const selected = positions(row.baskets?.selected)
    if (!selected) continue
    maturePeriods++
    if (lotSizeUnavailable) continue

    const holdings = [...selected.values()].slice(0, topN)
    if (holdings.some(h => h.status !== 'no_trade' && (!positivePrice(h.entry_price) || !positivePrice(h.exit_price)))) continue
    replayedPeriods++
    let bought = 0
    for (const holding of holdings) {
      if (holding.status === 'no_trade') continue
      const entry = holding.entry_price!
      const exit = holding.exit_price!
      const shares = affordableShares(entry, capitalUsd / topN)
      if (!shares) continue
      bought++
      deployed += shares * entry
      gross += shares * (exit - entry)
      fees += usOrderFees(shares, entry) + usOrderFees(shares, exit, true)
    }
    boughtSlots += bought
    if (bought === topN) fullyBoughtPeriods++
  }

  const rate = (dollars: number) => replayedPeriods ? dollars / capitalUsd / replayedPeriods * 100 : null
  return {
    version: group?.version, maturePeriods, replayedPeriods, lotSizeUnavailable,
    fixedFeeLowerBoundPp: lotSizeUnavailable ? HK_ROUND_TRIP_MINIMUM * topN / capitalHkd * 100 : null,
    buyablePct: replayedPeriods ? boughtSlots / (replayedPeriods * topN) * 100 : null,
    fullyBoughtPeriods: replayedPeriods ? fullyBoughtPeriods : null,
    deploymentPct: rate(deployed),
    fixedFeeDragPp: rate(boughtSlots * 2 * US_SIDE_MINIMUM),
    totalFeeDragPp: rate(fees),
    grossReturnPct: rate(gross),
    netReturnPct: rate(gross - fees),
  }
}
