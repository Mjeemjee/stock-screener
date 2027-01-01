import type { Appearance, ArchiveInfo, EarlierAppearances, TrackingData } from '../types/tracking'

export const PAGE = 25
const digest = /^[a-f0-9]{64}$/
type Archive = Pick<ArchiveInfo, 'id' | 'provenance' | 'generated_at'>
type Records = Pick<TrackingData, 'appearances' | 'history_refresh' | 'archives'>
const keys = 'factor_score,generated_at,original_market_rank,provenance,selection_market_rank,snapshot_id,strategy_name'

export function appearanceSummary(data: Records, code: string) {
  const recent = data.appearances[code] ?? []
  const index = data.history_refresh.appearance_index
  const earlier = index?.version === 1 && index.limit === 100 ? index.older?.[code] : undefined
  const scans = new Set(recent.map(a => a.snapshot_id)).size
  const imported = recent.filter(a => a.provenance === 'historical_import').length
  const available = { total: recent.length, scans, imported, recent, earlier: null }
  if (index === undefined) return { ...available, limited: recent.length >= 100, invalid: false }
  if (index?.version !== 1 || index.limit !== 100 || !index.older || typeof index.older !== 'object' || Array.isArray(index.older))
    return { ...available, limited: true, invalid: true }
  if (!Object.hasOwn(index.older,code)) return { ...available, limited: false, invalid: false }
  if (!earlier || recent.length !== 100 || typeof earlier.sha256 !== 'string' || !digest.test(earlier.sha256)
      || ![earlier.total, earlier.scans, earlier.imported].every(Number.isSafeInteger)
      || earlier.total <= 100 || earlier.scans < scans || earlier.scans > data.archives.length
      || earlier.scans > scans + earlier.total - 100
      || earlier.imported < imported || earlier.imported > earlier.total - 100 + imported)
    return { ...available, limited: true, invalid: true }
  return { total: earlier.total, scans: earlier.scans, imported: earlier.imported, recent, earlier, limited: false, invalid: false }
}

/** Do not let a stale response or another stock's records contaminate the current list. */
export async function earlierRows(bytes: ArrayBuffer, code: string, index: EarlierAppearances,
    recent: Appearance[], archives: Archive[]): Promise<Appearance[]> {
  const hash = await globalThis.crypto.subtle.digest('SHA-256', bytes)
  if (Array.from(new Uint8Array(hash), n => n.toString(16).padStart(2, '0')).join('') !== index.sha256)
    throw new Error('早期记录与本次名单不一致，请刷新个股数据')
  const body = JSON.parse(new TextDecoder('utf-8', {fatal: true}).decode(bytes))
  if (body?.version !== 1 || body.code !== code || !Array.isArray(body.rows) ||
      recent.length !== 100 || body.rows.length !== index.total - recent.length)
    throw new Error('早期记录与当前股票不一致')
  const seen = new Set<string>()
  const snaps = new Map(archives.map((a,i) => [a.id,{...a,i}]))
  let last = -1, imported = 0
  for (const row of [...body.rows, ...recent]) {
    const a = snaps.get(row?.snapshot_id)
    if (!a || last > a.i || a.generated_at !== row.generated_at || row.provenance !== a.provenance ||
        Object.keys(row).sort().join(',') !== keys || typeof row.strategy_name !== 'string' ||
        ![row.original_market_rank, row.selection_market_rank, row.factor_score].every(x => x === null || Number.isFinite(x)))
      throw new Error('早期记录未通过名单核对')
    last = a.i
    seen.add(a.id)
    if (a.provenance === 'historical_import') imported++
  }
  if (index.scans !== seen.size || imported !== index.imported) throw new Error('入选次数有差异，请刷新个股数据')
  return body.rows
}

export function pageOf(recent: Appearance[], earlier: Appearance[] | null, total: number, page: number) {
  const pages = Math.max(1, Math.ceil(total / PAGE))
  const current = Math.min(Math.max(page, 1), pages)
  const start = (current - 1) * PAGE
  const end = Math.min(total, start + PAGE)
  const older = end > recent.length
  const rows = recent.slice(Math.max(0,recent.length - end), Math.max(0,recent.length - start)).reverse()
  if (older && earlier) rows.push(...earlier.slice(Math.max(0, total - end), Math.min(earlier.length,total - start)).reverse())
  return { pages, current, start, end, rows, older }
}
