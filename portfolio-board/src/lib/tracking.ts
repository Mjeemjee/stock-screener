import { validPrice } from './priceAudit'
import type { TrackingData } from '../types/tracking'

function record(value: unknown): value is Record<string, unknown> {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) return false
  const prototype = Object.getPrototypeOf(value)
  return prototype === Object.prototype || prototype === null
}

const count = (n: unknown) => typeof n === 'number' && Number.isSafeInteger(n) && n >= 0
const positive = (n: unknown) => count(n) && n !== 0
const nullable = (n: unknown) => n === null || Number.isFinite(n)
const optional = (n: unknown) => n === undefined || Number.isFinite(n)
const strings = (row: Record<string, unknown>, ...keys: string[]) => keys.every(key => typeof row[key] === 'string')
const list = (v: unknown, valid: (item: unknown) => boolean) => Array.isArray(v) && v.every(valid)

function basket(v: unknown, e:Record<string,unknown>, cost:unknown) {
  return record(v) && count(v.count) && count(v.known_count) && typeof v.complete === 'boolean'
    && nullable(v.return_pct) && list(v.holdings, h => record(h) && strings(h, 'code', 'status')
      && validPrice(h,h.code,e.entry_date,e.exit_date,cost,true)
      && nullable(h.return_pct) && optional(h.entry_price) && optional(h.exit_price)
      && (h.entry_conflict===undefined || (record(h.entry_conflict) && h.return_pct===null
        && typeof h.entry_conflict.recorded==='number' && h.entry_conflict.recorded>0
        && h.entry_conflict.recorded===h.entry_price && Array.isArray(h.entry_conflict.observed)
        && h.entry_conflict.observed.length>0 && h.entry_conflict.observed.every(p=>
          typeof p==='number' && Number.isFinite(p) && p>0 && p!==h.entry_price))))
}

export function isTrackingData(value: unknown): value is TrackingData {
  if (!record(value) || value.schema_version !== 1 || typeof value.generated_at !== 'string' || !value.generated_at) return false
  const { protocol, history_refresh: refresh, securities, appearances } = value
  if (!record(protocol) || !positive(protocol.top_n) || !Array.isArray(protocol.horizons)
      || !protocol.horizons.length || !protocol.horizons.every(positive)
      || typeof protocol.cost_bps_per_side !== 'number' || !Number.isFinite(protocol.cost_bps_per_side)
      || protocol.cost_bps_per_side < 0) return false
  if (!record(refresh) || !count(refresh.needed) || !count(refresh.fetched) || !count(refresh.budget_excluded)
      || (refresh.entry_conflicts!==undefined && !count(refresh.entry_conflicts))
      || !list(refresh.failed, code => typeof code === 'string')) return false
  if (!record(securities) || !record(appearances)
      || !Object.values(securities).every(s => record(s) && strings(s, 'code', 'name', 'reason')
        && nullable(s.last_price) && nullable(s.prev_close_price)
        && (s.history === undefined || list(s.history, point => Array.isArray(point) && point.length === 2 && point.every(Number.isFinite))))
      || !Object.values(appearances).every(rows => list(rows, r => record(r)
        && strings(r, 'snapshot_id', 'generated_at', 'strategy_name', 'provenance')
        && [r.original_market_rank, r.selection_market_rank, r.factor_score].every(n => n === null || optional(n))))) return false
  return list(value.archives, a => record(a) && strings(a, 'id', 'generated_at', 'frozen_at', 'strategy_version')
      && (a.provenance === 'prospective' || a.provenance === 'historical_import')
      && typeof a.complete_candidates === 'boolean' && count(a.candidate_count))
    && list(value.evaluations, e => record(e) && strings(e, 'snapshot_id', 'strategy_id', 'strategy_name', 'market', 'strategy_version')
      && positive(e.horizon) && typeof e.prospective === 'boolean' && typeof e.original_rank_known === 'boolean'
      && nullable(e.entry_date) && nullable(e.exit_date) && nullable(e.benchmark_pct)
      && optional(e.scheduled_entry_date) && optional(e.scheduled_exit_date)
      && record(e.baskets) && basket(e.baskets.selected,e,protocol.cost_bps_per_side) && (e.baskets.original === undefined || basket(e.baskets.original,e,protocol.cost_bps_per_side)))
    && list(value.summary, s => record(s) && strings(s, 'strategy_id', 'market', 'strategy_version')
      && positive(s.horizon) && count(s.cohorts) && count(s.matured_pairs)
      && [s.mean_selected_pct, s.mean_original_pct, s.mean_benchmark_pct, s.mean_delta_pp].every(nullable))
}

export function formatFetchError(reason: unknown, { timedOut, fallback }: { timedOut: boolean; fallback: string }): string {
  if (timedOut || (reason && typeof reason === 'object' && 'name' in reason && reason.name === 'AbortError')) {
    return '读取超时，请重试'
  }
  return reason instanceof Error && reason.message.trim() ? reason.message : fallback
}
