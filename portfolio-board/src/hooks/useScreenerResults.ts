import { useEffect, useState } from 'react'
import { dataUrl } from '@/lib/dataSource'
import { isScreenerResults } from '@/lib/screener'
import type { ScreenerResults } from '@/types/screener'

export function useScreenerResults() {
  const [data, setData] = useState<ScreenerResults | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    let timedOut = false
    let disposed = false
    const timeout = window.setTimeout(() => { timedOut = true; controller.abort() }, 20_000)
    setLoading(true)
    setError(null)
    fetch(dataUrl('screener_results.json'), { signal: controller.signal, cache: 'no-cache' })
      .then(async response => {
        if (!response.ok) throw new Error(`数据文件无法读取（HTTP ${response.status}）`)
        const value: unknown = await response.json()
        if (!isScreenerResults(value)) throw new Error('数据格式不完整，请等待下一次扫描后重试')
        if (!disposed) setData(value)
      })
      .catch((reason: unknown) => {
        if (!disposed) setError(timedOut ? '读取超时，请重试' : reason instanceof Error ? reason.message : '网络连接失败，请重试')
      })
      .finally(() => { window.clearTimeout(timeout); if (!disposed) setLoading(false) })
    return () => { disposed = true; window.clearTimeout(timeout); controller.abort() }
  }, [attempt])

  return { data, error, loading, retry: () => setAttempt(value => value + 1) }
}
