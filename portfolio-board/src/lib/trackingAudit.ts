import type { Basket, Evaluation, TrackingData, TrackingSummary } from '../types/tracking'
import { validationGroups } from './validation'

/** SEC Form 8-K, item 3.01. Applies only to the former NorthWestern security. */
export const NWE_SUSPENSION = Object.freeze({
  code: 'US.NWE',
  firstDay: 20261116,
  source: 'https://www.sec.gov/Archives/edgar/data/1993004/000199300426000072/nwe-20261113.htm',
  message: 'NWE 于 2026 年 11 月 16 日开盘前停牌。涉及停牌后成交的组合收益暂留空，不计入配对平均，原始记录保留。',
})

type Holding = Basket['holdings'][number]
type GroupKey = Pick<TrackingSummary, 'market' | 'strategy_id' | 'horizon' | 'strategy_version'>
const groupKey = (r: GroupKey) => JSON.stringify([r.market, r.strategy_id, r.horizon, r.strategy_version])

export function isNweSuspended(code: string, day: number | null | undefined): boolean {
  return code === NWE_SUSPENSION.code && day != null && day >= NWE_SUSPENSION.firstDay
}

function affected(row: Evaluation, h: Holding) {
  // No-trade cash positions have no attempted sell. Scheduled dates alone are not fills.
  if (row.market !== 'US' || (h.status === 'no_trade' && h.return_pct === 0 &&
    h.entry_price === undefined && h.exit_price === undefined)) return false
  // A future listing could reuse this ticker. Only flag the original
  // cohorts whose buy was due no later than the suspension session.
  const entry=row.scheduled_entry_date ?? row.entry_date
  if (entry!=null && entry>NWE_SUSPENSION.firstDay) return false
  return isNweSuspended(h.code, row.entry_date) || isNweSuspended(h.code, row.exit_date)
}

/** Includes a missing quote on a suspended date, so an existing gap can be explained too. */
export function hasNweSuspension(row: Evaluation): boolean {
  return row.baskets.selected.holdings.some(h => affected(row, h)) ||
    !!row.baskets.original?.holdings.some(h => affected(row, h))
}

function projectBasket(row: Evaluation, basket: Basket): Basket {
  if (!basket.holdings.some(h => affected(row, h))) return basket
  let changed = false
  let known = 0
  const holdings = basket.holdings.map(h => {
    if (!affected(row, h)) {
      if ((h.status === 'matured' || h.status === 'no_trade') && Number.isFinite(h.return_pct)) known++
      return h
    }

    const lostEntry = isNweSuspended(h.code, row.entry_date) || h.status === 'missing_entry'
    const status = lostEntry ? 'missing_entry' : 'missing_exit'
    if (h.status === status && h.return_pct === null && h.exit_price === undefined &&
      (!lostEntry || h.entry_price === undefined)) return h

    // Strip the impossible execution marker as well as the profit. A valid earlier buy is kept.
    changed = true
    const view: Holding = { ...h, status, return_pct: null }
    if (lostEntry) delete view.entry_price
    delete view.exit_price
    return view
  })
  if (!changed && !basket.complete && basket.return_pct === null && basket.known_count === known) return basket
  return { ...basket, holdings, known_count: known, complete: false, return_pct: null }
}

/**
 * Display projection only. Never overwrite the saved archive or estimate a conversion price.
 * Reserve the original windows first via the same validator as the strategy comparison page.
 */
export function auditTracking(data: TrackingData): TrackingData {
  const affectedKeys = new Set<string>()
  const evaluations = data.evaluations.map(row => {
    const selected = projectBasket(row, row.baskets.selected)
    const original = row.baskets.original && projectBasket(row, row.baskets.original)
    if (selected === row.baskets.selected && original === row.baskets.original) return row
    if (row.prospective) affectedKeys.add(groupKey(row))
    return { ...row, baskets: { ...row.baskets, selected, ...(original ? { original } : {}) } }
  })
  if (affectedKeys.size === 0) {
    return evaluations.every((row, i) => row === data.evaluations[i]) ? data : { ...data, evaluations }
  }

  const relevant = evaluations.filter(r => affectedKeys.has(groupKey(r)))
  const { groups } = validationGroups({ archives: data.archives, evaluations: relevant })
  const byKey = new Map(groups.map(g => [JSON.stringify([g.market, g.strategy, g.horizon, g.version]), g]))
  const summary = data.summary.map(item => {
    const key = groupKey(item)
    if (!affectedKeys.has(key)) return item
    const group = byKey.get(key)
    const paired = group?.periods.filter(p => p.state === 'complete') ?? []
    let original = 0
    let delta = 0
    for (const { row } of paired) {
      const base = row.baskets.original!.return_pct!
      original += base
      delta += row.baskets.selected.return_pct! - base
    }
    return { ...item,
      cohorts: group?.periods.length ?? 0,
      matured_pairs: paired.length,
      mean_selected_pct: group?.all.net ?? null,
      mean_original_pct: paired.length ? original / paired.length : null,
      mean_benchmark_pct: group?.all.benchmark ?? null,
      mean_delta_pp: paired.length ? delta / paired.length : null,
    }
  })
  return { ...data, evaluations, summary }
}
