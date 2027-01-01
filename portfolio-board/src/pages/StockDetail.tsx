import { lazy, Suspense, useMemo, useState } from 'react'
import { Link, useLocation, useParams, useSearchParams } from 'react-router'
import { ArrowLeft, ArrowUpRight, RefreshCw } from 'lucide-react'
import AppShell from '@/components/AppShell'
import StockAppearances from '@/components/StockAppearances'
import WatchButton from '@/components/WatchButton'
import { Button } from '@/components/ui/button'
import { useScreenerResults } from '@/hooks/useScreenerResults'
import { useTracking } from '@/hooks/useTracking'
import { formatNumber, isFiniteNumber, scanTimeInfo } from '@/lib/screener'
import { summarizeStockHistory } from '@/lib/stockInsights'
import { dayLabel } from '@/lib/candles'
import { validDate } from '@/lib/validation'
import type { ScreenHit } from '@/types/screener'
import './Security.css'

const StockCandles = lazy(() => import('@/components/StockCandles'))
const CAP_LABELS = { us_total: '美股总市值', hk_listed: '港股挂牌市值', circulating: '流通市值' }
const percentage = (value: number | null) => value === null ? '暂无' : `${formatNumber(value)}%`

function SettlementCard({ window }: { window: ReturnType<typeof summarizeStockHistory>['windows'][number] }) {
  const { byOpening: period, byStrategy: hits, conflicts, separated } = window
  const metrics = [
    ['胜率', percentage(period.winRatePct)],
    ['平均单次净收益', percentage(period.meanNetReturnPct)],
    ['最差单次净收益', percentage(period.worstNetReturnPct)],
    ['最佳单次净收益', percentage(period.bestNetReturnPct)],
  ]
  return <article className="min-w-0 space-y-3 rounded-lg border bg-card p-4">
    <div className="flex flex-wrap items-baseline justify-between gap-2">
      <h3 className="font-semibold">{period.horizon} 日持有 · 按买入日去重</h3>
      {period.matured < 5 && <span className="text-xs text-amber-800">小样本 · 成熟少于 5 次</span>}
    </div>
    <p className="text-sm text-muted-foreground tnum">已结算 <strong className="text-foreground">{period.matured}</strong> / {period.appearances} 个计划买入日 · 未到期 {period.pending} 期{period.noTrade>0 && ` · 未成交 ${period.noTrade} 期`}</p>
    {period.missingPrices>0 && <p className="text-xs leading-5 text-amber-800">缺价 {period.missingPrices} 期，已到期 {period.dueMissing} 期。下方主表只统计已结算部分。</p>}
    {conflicts>0 && <p className="text-xs leading-5 text-amber-800">另有 {conflicts} 期日期或成交记录待核对，未计入上方期数与下方收益。</p>}
    <dl className="grid grid-cols-2 gap-3 border-t pt-3">
      {metrics.map(([label, value]) => <div key={label} className="min-w-0"><dt className="text-xs text-muted-foreground">{label}</dt><dd className="mt-1 break-words font-semibold tnum">{value}</dd></div>)}
    </dl>
    <div className="space-y-1 rounded-md bg-muted/55 px-3 py-2 text-xs leading-5 tnum">
      <h4 className="font-medium">只看持有时间不重叠的记录</h4>
      {separated ? <>
        <p>已结算 {separated.matured} / {separated.appearances} 期 · 未到期 {separated.pending} 期{separated.noTrade>0 && ` · 未成交 ${separated.noTrade} 期`}</p>
        {separated.dueMissing ? <p className="text-amber-800">到期缺价 {separated.dueMissing} 期，平均收益和胜率暂留空。</p>
          : separated.matured ? <>
            <p>平均净收益 {percentage(separated.meanNetReturnPct)} · 胜率 {percentage(separated.winRatePct)}</p>
            {separated.matured<5 && <p className="text-amber-800">样本太少，先等更多结果。</p>}
          </> : <p className="text-muted-foreground">{separated.appearances ? '还没有可结算的成交。' : '没有符合条件的记录。'}</p>}
      </> : <p className="text-amber-800">日期或成交有待核对，暂不计算。</p>}
    </div>
    <details className="border-t pt-2 text-xs leading-5 text-muted-foreground">
      <summary className="cursor-pointer text-primary">查看按策略统计的 {hits.appearances} 次入选</summary>
      <p className="pt-1 tnum">已结算 {hits.matured} 次 · 胜率 {percentage(hits.winRatePct)} · 平均净收益 {percentage(hits.meanNetReturnPct)}</p>
      <p>同日被两套策略选中，这里会计两次。上方按买入日只计一次。</p>
    </details>
  </article>
}

// The router can replace the detail query when a different tracking period is chosen.
// Keep the initial origin for this stock. Never follow an external or malformed return path.
function returnTarget(state: unknown, oversold: boolean) {
  if (oversold) return { to: '/tracking/oversold', label: '超跌模拟跟踪' }
  const from = (state as { from?: unknown } | null)?.from
  if (typeof from === 'string' && /^\/(?:watchlist|tracking|validation|lab\/research)?(?:\?[^#\\\s]*)?$/.test(from)) {
    const path = from.split('?')[0]
    const labels: Record<string, string> = {
      '/': '选股台', '/watchlist': '自选列表', '/tracking': '追踪', '/validation': '验证', '/lab/research': '因子研究',
    }
    return { to: from, label: labels[path] }
  }
  return { to: '/', label: '选股结果' }
}

function jumpTo(id: string) {
  const anchor = document.getElementById(id)
  if (!anchor) return
  anchor.focus({ preventScroll: true })
  anchor.scrollIntoView({ block: 'start', behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth' })
}

// Only draw the range for a coherent quote. Quotes from different sessions are never combined.
function PriceRange({ quote }: { quote?: ScreenHit }) {
  if (!quote) return null
  const { lowest52weeks_price: low, highest52weeks_price: high, last_price: price } = quote
  if (!isFiniteNumber(price) || !isFiniteNumber(low) || !isFiniteNumber(high)
    || low <= 0 || high <= low || price < low || price > high) return null
  const position = (price - low) / (high - low) * 100
  return <div className="sc-range">
    <div className="sc-range-caption"><span>52 周区间</span><span>相对高点 {formatNumber((price / high - 1) * 100)}%</span></div>
    <div className="sc-scale" role="meter" aria-label="快照价在 52 周区间的位置"
      aria-valuemin={low} aria-valuemax={high} aria-valuenow={price}>
      <span style={{ width: `${position}%` }} />
    </div>
    <div className="sc-range-values"><span>{formatNumber(low)}</span><span>{formatNumber(high)}</span></div>
  </div>
}

export default function StockDetail() {
  const code = (useParams().code ?? '').toUpperCase()
  return <StockProfile key={code} code={code} />
}

function StockProfile({ code }: { code: string }) {
  const [params] = useSearchParams()
  const fromOversold = params.get('from') === 'oversold'
  const location = useLocation()
  const [origin] = useState(() => location.state)
  const back = returnTarget(origin, fromOversold)
  const tracking = useTracking()
  const scan = useScreenerResults()
  const { data } = tracking
  const loading = tracking.loading || scan.loading
  const security = data?.securities[code]
  const stock = useMemo(() => summarizeStockHistory(code, data, scan.data), [code, data, scan.data])
  const { fundamentals, currency, last_price: price, change_rate: change } = stock
  const cap = fundamentals.marketCap
  const strategies = useMemo(() => (scan.data?.strategies ?? []).flatMap(({ meta, hits }) => {
    if (meta.status === 'paused' || (meta.execution_status && meta.execution_status !== 'ok')) return []
    const hit = hits.find(row => row.code === code)
    return hit ? [{ meta, hit }] : []
  }), [code, scan.data])
  const preferredStrategy = new URLSearchParams(back.to.split('?')[1]).get('strategy')
  const matches = [...strategies].sort((a, b) => Number(b.meta.id === preferredStrategy) - Number(a.meta.id === preferredStrategy))
  const quote = [...matches.map(({ hit }) => hit), security].find(hit => hit && hit.last_price === price && hit.quote_time === stock.quote_time)
  const market = stock.market === 'HK' || stock.market === 'US' ? scan.data?.market_health?.[stock.market] : null
  const asOf = scan.data && scanTimeInfo(market?.last_success ?? scan.data.generated_at)
  const lastDay = security?.history?.at(-1)?.[0]
  const quoteDay = Number(stock.quote_time?.slice(0, 10).replaceAll(/[-/]/g, ''))
  const olderQuote = validDate(quoteDay) && validDate(lastDay) && quoteDay < lastDay
  const riskDate = String(security?.risk_as_of ?? '').replace(/^(\d{4})(\d{2})(\d{2})$/, '$1-$2-$3')
  const baseMetrics = [
    ['20 日年化波动', percentage(stock.volatility_20d_pct)],
    [`${stock.risk_window_sessions ?? 120} 日最大回撤`, percentage(stock.drawdown_120d_pct)],
    ['20 日成交额中位数', stock.median_turnover_20d === null ? '暂无' : `${formatNumber(stock.median_turnover_20d / 1e6)}M ${currency}`],
  ]
  const valuation = [
    { label: '市盈率（PE_TTM）', display: fundamentals.pe_ttm_ratio.value === null ? '暂无' : formatNumber(fundamentals.pe_ttm_ratio.value), metric: fundamentals.pe_ttm_ratio },
    { label: '市净率（PB）', display: fundamentals.pb_ratio.value === null ? '暂无' : formatNumber(fundamentals.pb_ratio.value), metric: fundamentals.pb_ratio },
    { label: '股息率（TTM）', display: percentage(fundamentals.dividend_ratio_ttm.value), metric: fundamentals.dividend_ratio_ttm },
    { label: '市值', display: cap.value === null ? '暂无' : `${formatNumber(cap.value / 1e8)} 亿 ${currency}`, metric: cap },
  ]

  return <AppShell title={stock.name ?? code}>
    <div className="security-page">
      <div className="sc-toolbar">
        <div className="sc-origin"><Link to={back.to} state={back.to.startsWith('/watchlist') ? { watchPair: origin?.watchPair } : null} className="sc-back"><ArrowLeft size={16} aria-hidden />{back.label}</Link><span>{code}</span></div>
        <nav aria-label="个股页内导航" className="sc-nav">
          <button type="button" onClick={() => jumpTo('stock-chart')}>日K线</button>
          <button type="button" onClick={() => jumpTo('stock-reason')}>入选依据</button>
          <button type="button" onClick={() => jumpTo('stock-valuation')}>估值</button>
          <button type="button" onClick={() => jumpTo('stock-settlement')}>结算</button>
          {security && <button type="button" onClick={() => jumpTo('stock-appearances')}>记录</button>}
        </nav>
        <div className="sc-actions">
          <WatchButton code={code} name={stock.name ?? code} />
          <Button variant="ghost" size="icon" aria-label="刷新个股数据" title="刷新个股数据"
            onClick={() => { tracking.retry(); scan.retry() }} disabled={loading}>
            <RefreshCw className={loading ? 'animate-spin motion-reduce:animate-none' : ''} />
          </Button>
        </div>
      </div>
      {tracking.error && <p role="alert" className="text-sm text-destructive">追踪档案加载失败（{tracking.error}）</p>}
      {scan.error && <p role="alert" className="text-sm text-destructive">扫描结果加载失败（{scan.error}）</p>}
      {loading && <p role="status" className="text-sm text-muted-foreground">正在读取个股数据…</p>}
      {!loading && !stock.name && <p role="status" className="text-sm text-muted-foreground">当前数据源暂无该标的的行情快照。</p>}

      <section className="sc-panel sc-quote" aria-label="行情快照与风险">
        <div className="sc-last">
          <div><span className="sr-only">快照价</span><strong>{price === null ? '暂无' : formatNumber(price)}</strong>
            {price !== null && <span>{currency}</span>}
            {change !== null && <span className={change > 0 ? 'sc-up' : change < 0 ? 'sc-down' : ''}>
              <span className="sr-only">当日涨跌</span>{change > 0 ? '+' : ''}{percentage(change)}
            </span>}
          </div>
          <p className={olderQuote ? 'sc-dated' : undefined}>{olderQuote ? '旧报价' : '报价快照'} · {stock.quote_time || '源未提供'}</p>
          {olderQuote && <p className="sc-dated">收盘档案已更新至 {dayLabel(lastDay)}</p>}
        </div>
        <PriceRange quote={quote} />
        <dl className="sc-base">
          {baseMetrics.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
        </dl>
      </section>

      <div className="sc-main">
        <div className="sc-panel sc-candles" id="stock-chart" tabIndex={-1}>
          {data ? <Suspense fallback={<p role="status">载入日K图表…</p>}>
            <StockCandles key={code} code={code} evaluations={data.evaluations} chartOnly={fromOversold}
              settledThrough={data.settled_through?.[code.split('.')[0]]} />
          </Suspense> : <p className="sc-muted">{tracking.loading ? '正在读取追踪档案…' : '无可用追踪档案，暂时无法核对图表标记。'}</p>}
        </div>

        <div className="sc-side">
          <section className="sc-panel" aria-labelledby="stock-reason">
            <h2 id="stock-reason" tabIndex={-1}>入选依据</h2>
            {asOf && <p className={asOf.stale || asOf.future ? 'text-amber-800 text-xs' : 'sc-muted'}>
              {asOf.stale ? '历史快照' : asOf.future ? '扫描时间待核对' : market?.status === 'retained' ? '最近有效名单' : '最近扫描'} · {asOf.display}{asOf.ageHours === null ? '（时区待核）' : ' HKT'}
            </p>}
            {market && !market.included ? <p className="text-xs text-amber-800">本次扫描缺少该市场的数据。</p>
              : matches.length ? <ul className="sc-reasons">
                {matches.map(({ meta, hit }) => <li key={meta.id}>
                  <Link to={`/?strategy=${encodeURIComponent(meta.id)}`}>{meta.name} <ArrowUpRight size={14} aria-hidden /></Link>
                  <p>{hit.reason}</p>
                  {hit.factor_note && <p className="sc-muted">{hit.factor_note}</p>}
                </li>)}
              </ul> : <p className="sc-muted">{scan.loading ? '正在核对策略…' : scan.data ? '本期公开名单没有该股，部分策略只展示前列标的。' : '暂无扫描数据。'}</p>}
            {security && (!matches.length || !matches.some(({ hit }) => hit.reason === security.reason)) && <details className="sc-archive">
              <summary>最近入选 · {security.last_seen ? scanTimeInfo(security.last_seen).display : '暂无'}</summary>
              <p>{security.reason}</p>
              {security.factor_note && <p>{security.factor_note}</p>}
            </details>}
          </section>

          <section className="sc-panel" aria-labelledby="stock-valuation">
            <h2 id="stock-valuation" tabIndex={-1}>估值与基本面快照</h2>
            <dl className="sc-values">
              {valuation.map(({ label, display }) => <div key={label}><dt>{label}</dt><dd>{display}</dd></div>)}
            </dl>
            <dl className="sc-source">
              <div><dt>市值口径</dt><dd>{cap.basis ? CAP_LABELS[cap.basis] : '暂无'}</dd></div>
              <div><dt>行业</dt><dd>{security?.industry || security?.sector || '暂无分类'}</dd></div>
              <div><dt>财报日期</dt><dd>{security?.earnings_date || '暂无可靠数据'}</dd></div>
              <div><dt>档案风险数据截至</dt><dd>{riskDate || '暂无'}</dd></div>
            </dl>
            <details className="sc-archive">
              <summary>数据来源与计算口径</summary>
              {valuation.map(({ label, metric }) => metric.value !== null && <p key={label}>
                {label} · {metric.source ?? '来源未提供'}{metric.reportDate && ` · 报告期 ${metric.reportDate}`}
              </p>)}
              <p>市值以当地货币计。港股挂牌市值按港股挂牌股本口径，流通市值按流通股本口径。</p>
              <p>成交额中位数以日收盘价 × 成交股数估算。风险指标使用已完成日线。</p>
            </details>
          </section>
        </div>
      </div>

      <section className="sc-panel sc-settlement space-y-3" aria-labelledby="stock-settlement">
        <h2 id="stock-settlement" tabIndex={-1} className="font-display text-lg font-semibold">{fromOversold ? '网站常规追踪记录' : '历史前瞻追踪结算表现'}</h2>
        {fromOversold && <p className="text-sm text-muted-foreground">以下是这只股票在常规选股里的历史记录。超跌模拟的成绩在独立账本里计算。</p>}
        {data ? <>
          <p className="text-xs leading-5 text-muted-foreground">连续几天买入，常会经历相同的涨跌。不重叠的算法从最早一期开始，到计划卖出日才能接下一期。缺价也保留排期。不同期仍会受同一市场趋势影响。</p>
          <div className="sc-periods">{stock.windows.map(window => <SettlementCard key={window.byOpening.horizon} window={window} />)}</div>
          <p className="text-xs leading-relaxed text-muted-foreground">同一策略、开仓日和持有期取最早冻结名单。不同策略同一天买入这只股票，主表只计一次。胜率是已结算成交中扣费后赚钱的比例。{isFiniteNumber(data.protocol?.cost_bps_per_side) && `追踪档案按每边 ${data.protocol.cost_bps_per_side} 基点计费。`}</p>
        </> : <p className="text-sm text-muted-foreground">{tracking.loading ? '正在读取追踪档案…' : '暂无可用追踪档案。'}</p>}
      </section>

      {security && data && <div className="sc-panel sc-log">
        <StockAppearances key={code+'-'+data.generated_at+'-'+(data.history_refresh.appearance_index?.older?.[code]?.sha256 ?? 'legacy')} code={code} data={data} />
      </div>}
    </div>
  </AppShell>
}