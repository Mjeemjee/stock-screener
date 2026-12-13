import { useEffect, useState } from 'react'
import { dataUrl } from '@/lib/dataSource'
import { formatFetchError } from '@/lib/tracking'
import type { HoldingRow, PositionsFile, QuotesFile } from '@/types/portfolio'

export const USDHKD = 7.8 // 估算汇率，仅用于跨币种权重折算

interface PortfolioState {
  loading: boolean
  error: string | null
  positions: PositionsFile | null
  quotes: QuotesFile | null
  rows: HoldingRow[]
}

export function usePortfolio() {
  const [attempt, setAttempt] = useState(0)
  const [state, setState] = useState<PortfolioState>({
    loading: true,
    error: null,
    positions: null,
    quotes: null,
    rows: [],
  })

  useEffect(() => {
    let disposed = false
    const controller = new AbortController()
    const options: RequestInit = { signal: controller.signal, cache: 'no-cache' }
    const timer = window.setTimeout(() => controller.abort(), 20_000)
    setState(previous => ({ ...previous, loading: true, error: null }))
    Promise.all([
      fetch(dataUrl('positions.json'), options).then((r) => {
        if (!r.ok) throw new Error('positions.json 加载失败')
        return r.json() as Promise<PositionsFile>
      }),
      fetch(dataUrl('quotes.json'), options).then((r) => {
        if (!r.ok) throw new Error('quotes.json 加载失败')
        return r.json() as Promise<QuotesFile>
      }),
    ])
      .then(([positions, quotes]) => {
        if (disposed) return
        const quoteMap = new Map(quotes.snapshot.map((q) => [q.code, q]))
        const rows: HoldingRow[] = (positions.positions ?? []).map((p) => {
          const q = quoteMap.get(p.code)
          const last = q?.last_price ?? p.nominal_price ?? 0
          const prev = q?.prev_close_price ?? last
          const market = p.code.startsWith('US.') ? 'US' : p.code.startsWith('HK.') ? 'HK' : 'OTHER'
          return {
            ...p,
            last_price: last,
            prev_close_price: prev,
            day_pl: (last - prev) * p.qty,
            market,
          }
        })
        setState({ loading: false, error: null, positions, quotes, rows })
      })
      .catch(reason => {
        if (disposed) return
        const error = formatFetchError(reason, { timedOut: controller.signal.aborted, fallback: '持仓数据读取失败' })
        controller.abort() // 其中一份失败时也停止另一份请求
        setState({ loading: false, error, positions: null, quotes: null, rows: [] })
      })
      .finally(() => window.clearTimeout(timer))
    return () => { disposed = true; window.clearTimeout(timer); controller.abort() }
  }, [attempt])

  return { ...state, retry: () => setAttempt(value => value + 1) }
}

export function toHKD(value: number, currency: string): number {
  if (!Number.isFinite(value)) return 0
  const converted = currency === 'USD' ? value * USDHKD : value
  return Number.isFinite(converted) ? converted : 0
}

export function fmt(n: number, digits = 2): string {
  if (!Number.isFinite(n)) return '-'
  return n.toLocaleString('zh-CN', { minimumFractionDigits: digits, maximumFractionDigits: digits })
}
