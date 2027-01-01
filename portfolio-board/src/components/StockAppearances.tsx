import { useEffect, useMemo, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { appearanceSummary, earlierRows, pageOf } from '@/lib/appearanceHistory'
import { validCode } from '@/lib/candles'
import { dataUrl } from '@/lib/dataSource'
import { formatNumber, scanTimeInfo } from '@/lib/screener'
import type { Appearance, TrackingData } from '@/types/tracking'

export default function StockAppearances({ code, data }: { code: string; data: TrackingData }) {
  const summary = useMemo(() => appearanceSummary(data,code), [data,code])
  const { total, scans, imported, recent, earlier, limited, invalid } = summary
  const [page, setPage] = useState(1)
  const [oldRows, setOldRows] = useState<Appearance[] | null>(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const heading = useRef<HTMLHeadingElement>(null)
  const table = useRef<HTMLDivElement>(null)
  const { rows, older, pages, current, start, end } = pageOf(recent,oldRows,total,page)
  const loading = older && !oldRows
  const change = (value: number) => {
    setPage(value)
    if (table.current) table.current.scrollLeft = 0
    heading.current?.focus({preventScroll:true})
    heading.current?.scrollIntoView({block:'start'})
  }
  useEffect(() => {
    if (!loading || !earlier) return
    const controller = new AbortController()
    const timer = window.setTimeout(() => controller.abort(),20_000)
    let disposed = false
    const fetchRows = async () => {
      if (!validCode(code)) throw new Error('股票代码格式不正确')
      if (!globalThis.crypto?.subtle) throw new Error('请通过 HTTPS 打开网站核对早期记录')
      const response = await fetch(dataUrl('appearances/' + encodeURIComponent(code) + '.json'),
        { signal: controller.signal, cache: 'no-cache' })
      if (!response.ok) throw new Error('暂时无法读取早期记录')
      const rows = await earlierRows(await response.arrayBuffer(),code,earlier,recent,data.archives)
      if (!disposed) setOldRows(rows)
    }
    setError('')
    fetchRows().catch(reason => {
      if (!disposed) setError(controller.signal.aborted ? '读取超时' :
        reason instanceof Error && reason.message.match(/^(请|早期|暂时|股票|入选)/) ? reason.message : '未能核对早期记录')
    }).finally(() => window.clearTimeout(timer))
    return () => { disposed = true; window.clearTimeout(timer); controller.abort() }
  }, [loading, earlier, code, recent, data.archives, attempt])
  const controls = (where: string) => pages > 1 && <nav className="flex flex-wrap items-center gap-2 text-xs" aria-label={'候选记录'+where+'分页'}>
    <Button type="button" size="sm" variant="outline" disabled={current === 1} onClick={() => change(current-1)}>上一页</Button>
    <select aria-label={'候选记录'+where+'页码'} value={current} className="h-9 rounded-md border bg-background px-2 tnum"
      onChange={event => change(Number(event.target.value))}>
      {Array.from({length:pages},(_,i) => <option key={i+1} value={i+1}>第 {i+1} / {pages} 页</option>)}
    </select>
    <Button type="button" size="sm" variant="outline" disabled={current === pages} onClick={() => change(current+1)}>下一页</Button>
  </nav>
  return <section aria-labelledby="stock-appearances" className="space-y-3">
    <h2 ref={heading} tabIndex={-1} id="stock-appearances" className="scroll-mt-32 text-sm font-semibold">进入候选名单的记录</h2>
    <p className="text-sm tnum">{limited?'最近可查':'累计入选'} {total} 条 · 来自 {scans} 次扫描{imported>0 && ' · 含历史导入 '+imported+' 条'}</p>
    <p className="text-xs leading-5 text-muted-foreground">一次扫描中被两套策略选中，算两条候选记录。上方模拟跟踪只看各策略在该市场前 {data.protocol.top_n} 名，排除历史导入，再按买入日去重。</p>
    {limited && <p className="text-xs text-amber-800">{invalid?'早期记录索引有误':'这份旧档仅提供最近的记录'}，累计次数待核对。</p>}
    {total > 0 && <>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p aria-live="polite" className="text-xs tnum text-muted-foreground">第 {start+1}–{end} 条，共 {total} 条 · 最近在前</p>
        {controls('上方')}
      </div>
      {loading ? error ? <p role="alert" className="space-x-2 text-sm text-amber-800">
        <span>{error}。最近 {recent.length} 条仍可查看。</span>
        <Button size="sm" variant="outline" onClick={() => setAttempt(v => v+1)}>重试早期记录</Button>
        <Button size="sm" variant="outline" onClick={() => change(1)}>回到最新</Button>
      </p> : <p role="status" className="text-sm">正在核对早期名单…</p> : <>
        <div ref={table} className="max-w-full overflow-x-auto focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring" role="region" aria-label="本页候选记录" tabIndex={0}>
          <table className="w-full text-left text-xs"><thead className="border-b text-muted-foreground">
            <tr>{['扫描时间', '策略', '原排序', '最终排序', '因子分', '来源'].map(label => <th scope="col" key={label} className="whitespace-nowrap p-2 font-normal">{label}</th>)}</tr>
          </thead><tbody>{rows.map((row, i) => <tr key={row.snapshot_id+'-'+(start+i)} className="border-b">
            <td className="whitespace-nowrap p-2">{scanTimeInfo(row.generated_at).display}</td><td className="min-w-28 p-2">{row.strategy_name}</td>
            <td className="p-2 tnum">{row.original_market_rank ?? '-'}</td><td className="p-2 tnum">{row.selection_market_rank ?? '-'}</td>
            <td className="p-2 tnum">{formatNumber(row.factor_score)}</td><td className="whitespace-nowrap p-2">{row.provenance === 'prospective' ? '前瞻冻结' : '历史导入'}</td>
          </tr>)}</tbody></table>
        </div>
        {controls('下方')}
      </>}
    </>}
  </section>
}
