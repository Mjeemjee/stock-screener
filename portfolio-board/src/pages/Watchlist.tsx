import { useMemo, useState } from 'react'
import { Link } from 'react-router'
import { Download, Plus, Search } from 'lucide-react'
import AppShell from '@/components/AppShell'
import WatchButton from '@/components/WatchButton'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useScreenerResults } from '@/hooks/useScreenerResults'
import { useWatchlist } from '@/hooks/useWatchlist'
import { useTracking } from '@/hooks/useTracking'
import { formatNumber, scanTimeInfo, type MarketFilter } from '@/lib/screener'
import { buildWatchlistRows, watchlistToCsv, type WatchlistRow, type WatchlistSort } from '@/lib/stockInsights'

const linkClass = 'rounded-sm hover:text-primary focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring'

function StockLink({ row }: { row: WatchlistRow }) {
  return <Link to={`/stock/${encodeURIComponent(row.code)}`} className={`block min-w-0 ${linkClass}`}>
    <span className="block break-words text-sm font-semibold">{row.name}</span>
    <span className="mt-1 block break-all text-xs text-muted-foreground">{row.code}</span>
  </Link>
}

const percentage = (value: number | null) => value === null ? '暂无' : `${formatNumber(value)}%`
const riskLabels = ['20 日年化波动', '120 日最大回撤', '20 日成交额中位数', 'TTM 股息率']

function Quote({ row }: { row: WatchlistRow }) {
  const change = row.change_rate
  const changeStyle = change && change > 0 ? 'text-red-700' : change && change < 0 ? 'text-emerald-700' : 'text-muted-foreground'
  return <div className="min-w-0 text-right tnum">
    <p className="break-words text-sm font-semibold">{row.last_price === null ? '暂无' : `${formatNumber(row.last_price)} ${row.currency}`}</p>
    <p className={`mt-0.5 text-xs ${changeStyle}`}>{change !== null && change > 0 ? '+' : ''}{percentage(change)}</p>
    {row.quote_time && <p className="mt-1 break-words text-[11px] text-muted-foreground">{row.quote_time}</p>}
  </div>
}

function StrategyBadges({ row, hasScan }: { row: WatchlistRow; hasScan: boolean }) {
  if (!row.strategies.length) return <span className="text-xs text-muted-foreground">{hasScan ? '无公开命中' : '暂无扫描数据'}</span>
  return <ul className="flex flex-wrap gap-1.5" aria-label="当前命中策略">
    {row.strategies.map(strategy => <li className="min-w-0 max-w-full" key={strategy.id}>
      <Badge asChild variant="outline" className="max-w-full whitespace-normal break-words text-left leading-relaxed text-primary">
        <Link to={`/?strategy=${encodeURIComponent(strategy.id)}`}>{strategy.name}</Link>
      </Badge>
    </li>)}
  </ul>
}

function riskMetrics(row: WatchlistRow) {
  const turnover = row.median_turnover_20d
  const drawdown = row.risk_window_sessions && row.risk_window_sessions < 120
    ? `${percentage(row.drawdown_120d_pct)}（${row.risk_window_sessions} 日）` : percentage(row.drawdown_120d_pct)
  return [
    percentage(row.volatility_20d_pct), drawdown,
    turnover === null ? '暂无' : `${formatNumber(turnover / 1e6)}M ${row.currency}`, percentage(row.dividend_ratio_ttm),
  ].map((value, index) => [riskLabels[index], value])
}

function RiskComparison({ rows, hasScan }: { rows: WatchlistRow[]; hasScan: boolean }) {
  return <>
    <div className="hidden overflow-hidden rounded-lg border bg-card lg:block">
      <table className="w-full table-fixed text-left text-sm">
        <caption className="sr-only">观察名单风险对比</caption>
        <thead className="border-b bg-muted/40 text-xs text-muted-foreground"><tr>
          <th scope="col" className="w-[14%] px-3 py-3 font-medium">标的</th>
          <th scope="col" className="w-[16%] px-3 py-3 text-right font-medium">最新价 / 涨跌</th>
          {riskLabels.map(label => <th scope="col" className="w-[11%] px-3 py-3 text-right font-medium" key={label}>{label}</th>)}
          <th scope="col" className="px-3 py-3 font-medium">当前命中策略</th>
          <th scope="col" className="w-14"><span className="sr-only">自选操作</span></th>
        </tr></thead>
        <tbody className="divide-y">{rows.map(row => <tr className="align-top hover:bg-muted/25" key={row.code}>
          <th scope="row" className="px-3 py-3 font-normal"><StockLink row={row} /></th>
          <td className="px-3 py-3"><Quote row={row} /></td>
          {riskMetrics(row).map(([label, value]) => <td className="break-words px-3 py-3 text-right text-sm tnum" key={label}>{value}</td>)}
          <td className="px-3 py-3"><StrategyBadges row={row} hasScan={hasScan} /></td>
          <td className="px-2 py-2.5 text-center"><WatchButton code={row.code} name={row.name} /></td>
        </tr>)}</tbody>
      </table>
    </div>
    <ul className="grid gap-3 sm:grid-cols-2 lg:hidden" aria-label="观察名单风险对比">
      {rows.map(row => <li className="min-w-0 space-y-3 rounded-lg border bg-card p-4" key={row.code}>
        <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,0.85fr)_auto] items-start gap-2">
          <StockLink row={row} /><Quote row={row} /><WatchButton code={row.code} name={row.name} />
        </div>
        <dl className="grid grid-cols-2 gap-3 rounded-md border bg-muted/30 p-3">
          {riskMetrics(row).map(([label, value]) => <div className="min-w-0" key={label}>
            <dt className="text-xs text-muted-foreground">{label}</dt>
            <dd className="mt-1 break-words text-sm font-medium tnum">{value}</dd>
          </div>)}
        </dl>
        <div className="space-y-1.5"><p className="text-xs text-muted-foreground">当前命中策略</p><StrategyBadges row={row} hasScan={hasScan} /></div>
      </li>)}
    </ul>
  </>
}

export default function Watchlist() {
  const { items, toggle, error } = useWatchlist()
  const tracking = useTracking()
  const scan = useScreenerResults()
  const [query, setQuery] = useState('')
  const [market, setMarket] = useState<MarketFilter>('ALL')
  const [sort, setSort] = useState<WatchlistSort>('added')
  const rows = useMemo(() => buildWatchlistRows(items, tracking.data, scan.data, { market, sort }),
    [items, tracking.data, scan.data, market, sort])
  const needle = query.trim().toUpperCase()
  const valid = /^(US|HK)\.[A-Z0-9.-]+$/.test(needle) && !items.some(item => item.code === needle)
  const universe = useMemo(() => {
    const known = new Map(Object.values(tracking.data?.securities ?? {}).map(security => [security.code, security]))
    for (const strategy of scan.data?.strategies ?? []) {
      for (const hit of strategy.hits) if (!known.has(hit.code)) known.set(hit.code, hit)
    }
    return known
  }, [tracking.data, scan.data])
  const candidates = needle ? Array.from(universe.values()).filter(security =>
    security.code.toUpperCase().includes(needle) || security.name.toUpperCase().includes(needle)).slice(0, 8) : []

  function add() {
    if (!valid) return
    toggle({ code: needle, name: universe.get(needle)?.name ?? needle })
    setQuery('')
  }

  function exportCsv() {
    const url = URL.createObjectURL(new Blob([watchlistToCsv(rows)], { type: 'text/csv;charset=utf-8;' }))
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = `watchlist-${market.toLowerCase()}.csv`
    document.body.appendChild(anchor)
    anchor.click()
    anchor.remove()
    window.setTimeout(() => URL.revokeObjectURL(url), 1_000)
  }

  return <AppShell title="观察名单" subtitle={`${items.length} 只标的 · 保存在当前浏览器`}>
    <div className="space-y-4">
      <form className="flex items-center gap-2" onSubmit={event => { event.preventDefault(); add() }}>
        <div className="relative min-w-0 flex-1 sm:max-w-md">
          <Search aria-hidden="true" className="pointer-events-none absolute left-3 top-2.5 size-4 text-muted-foreground" />
          <Input aria-label="添加观察标的" placeholder="名称、US.AAPL 或 HK.00700" value={query} onChange={event => setQuery(event.target.value)} className="pl-9" />
        </div>
        <Button type="submit" size="icon" variant="outline" aria-label="添加代码到观察名单" title="添加代码到观察名单" disabled={!valid}><Plus /></Button>
      </form>
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      {candidates.length > 0 && <ul className="divide-y rounded-lg border bg-card px-3" aria-label="搜索结果">
        {candidates.map(security => <li key={security.code} className="flex items-center justify-between gap-3 py-2">
          <Link className={`min-w-0 break-words text-sm ${linkClass}`} to={`/stock/${encodeURIComponent(security.code)}`}>{security.name}<span className="ml-2 text-xs text-muted-foreground">{security.code}</span></Link>
          <WatchButton code={security.code} name={security.name} />
        </li>)}
      </ul>}
      <div className="flex flex-wrap items-end gap-2 border-y py-3 sm:gap-3">
        <label className="grid min-w-0 flex-1 gap-1.5 text-xs text-muted-foreground sm:flex-none">市场筛选
          <select className="h-9 rounded-md border bg-card px-2 text-sm text-foreground focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring" value={market} onChange={event => setMarket(event.target.value as MarketFilter)}>
            <option value="ALL">全部</option><option value="US">美股</option><option value="HK">港股</option>
          </select>
        </label>
        <label className="grid min-w-0 flex-[1.75] gap-1.5 text-xs text-muted-foreground sm:flex-none">排序
          <select className="h-9 rounded-md border bg-card px-2 text-sm text-foreground focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring" value={sort} onChange={event => setSort(event.target.value as WatchlistSort)}>
            <option value="added">添加顺序</option><option value="volatility_asc">波动率低到高</option>
            <option value="drawdown_desc">回撤浅到深</option><option value="dividend_desc">股息高到低</option>
          </select>
        </label>
        <Button className="ml-auto" variant="outline" disabled={!rows.length} onClick={exportCsv}><Download />导出 CSV</Button>
      </div>
      <div className="flex flex-wrap justify-between gap-2 text-xs text-muted-foreground">
        <span role="status">当前显示 {rows.length} / {items.length} 只</span>
        {scan.data && <span>最近扫描（香港时间）{scanTimeInfo(scan.data.generated_at).display}</span>}
      </div>
      {(tracking.loading || scan.loading) && <p role="status" className="text-xs text-muted-foreground">正在读取行情与扫描快照…</p>}
      {tracking.error && <p role="alert" className="text-xs text-destructive">追踪档案加载失败（{tracking.error}）</p>}
      {scan.error && <p role="alert" className="text-xs text-destructive">扫描结果加载失败（{scan.error}）</p>}
      {rows.length > 0 ? <RiskComparison rows={rows} hasScan={!!scan.data} />
        : <p className="py-12 text-center text-sm text-muted-foreground">{items.length ? '此市场暂无观察标的。' : '观察名单为空，可搜索名称或输入股票代码添加。'}</p>}
    </div>
  </AppShell>
}
