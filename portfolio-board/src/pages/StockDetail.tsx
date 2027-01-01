import { lazy, Suspense, useMemo } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'
import { ArrowLeft, RefreshCw } from 'lucide-react'
import AppShell from '@/components/AppShell'
import StockAppearances from '@/components/StockAppearances'
import WatchButton from '@/components/WatchButton'
import { Button } from '@/components/ui/button'
import { useScreenerResults } from '@/hooks/useScreenerResults'
import { useTracking } from '@/hooks/useTracking'
import { formatNumber, isFiniteNumber, scanTimeInfo } from '@/lib/screener'
import { summarizeStockHistory } from '@/lib/stockInsights'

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

export default function StockDetail() {
  const code = (useParams().code ?? '').toUpperCase()
  const [params] = useSearchParams()
  const fromOversold = params.get('from') === 'oversold'
  const tracking = useTracking()
  const scan = useScreenerResults()
  const { data } = tracking
  const loading = tracking.loading || scan.loading
  const security = data?.securities[code]
  const stock = useMemo(() => summarizeStockHistory(code, data, scan.data), [code, data, scan.data])
  const { fundamentals, currency } = stock
  const cap = fundamentals.marketCap
  const chart = data && <Suspense fallback={<p role="status" className="py-8 text-sm">载入日K图表…</p>}>
    <StockCandles key={code} code={code} evaluations={data.evaluations} chartOnly={fromOversold}
      settledThrough={data.settled_through?.[code.split('.')[0]]} />
  </Suspense>
  const baseMetrics = [
    ['最新价', stock.last_price === null ? '暂无' : `${formatNumber(stock.last_price)} ${currency}`],
    ['20 日年化波动', percentage(stock.volatility_20d_pct)],
    [`${stock.risk_window_sessions ?? 120} 日最大回撤`, percentage(stock.drawdown_120d_pct)],
    ['20 日成交额中位数估算', stock.median_turnover_20d === null ? '暂无' : `${formatNumber(stock.median_turnover_20d / 1e6)}M ${currency}`],
  ]
  const valuation = [
    { label: '市盈率（PE_TTM）', display: fundamentals.pe_ttm_ratio.value === null ? '暂无' : formatNumber(fundamentals.pe_ttm_ratio.value), metric: fundamentals.pe_ttm_ratio },
    { label: '市净率（PB）', display: fundamentals.pb_ratio.value === null ? '暂无' : formatNumber(fundamentals.pb_ratio.value), metric: fundamentals.pb_ratio },
    { label: '股息率（TTM）', display: percentage(fundamentals.dividend_ratio_ttm.value), metric: fundamentals.dividend_ratio_ttm },
    { label: '市值', display: cap.value === null ? '暂无' : `${formatNumber(cap.value / 1e8)} 亿 ${currency}`, metric: cap },
  ]

  return <AppShell title={stock.name ?? code} subtitle={code}>
    <div className="flex items-center justify-between gap-3 border-b pb-3">
      <Button asChild variant="ghost" size="sm"><Link to={fromOversold ? '/tracking/oversold' : '/'}><ArrowLeft />{fromOversold ? '超跌模拟跟踪' : '选股结果'}</Link></Button>
      <div className="flex items-center gap-2">
        <WatchButton code={code} name={stock.name ?? code} />
        <Button variant="ghost" size="icon" aria-label="刷新个股数据" title="刷新个股数据" onClick={() => { tracking.retry(); scan.retry() }} disabled={loading}><RefreshCw /></Button>
      </div>
    </div>
    {tracking.error && <p role="alert" className="pt-4 text-sm text-destructive">追踪档案加载失败（{tracking.error}）</p>}
    {scan.error && <p role="alert" className="pt-4 text-sm text-destructive">扫描结果加载失败（{scan.error}）</p>}
    {loading && <p role="status" className="pt-4 text-sm text-muted-foreground">正在读取个股数据…</p>}
    {!loading && !stock.name && <p className="pt-5 text-sm text-muted-foreground">当前数据源暂无该标的的行情快照。</p>}

    <div className="space-y-6 pt-5">
      <dl className="grid grid-cols-2 gap-4 md:grid-cols-4">
        {baseMetrics.map(([label, value]) => <div key={label} className="min-w-0 border-b pb-3">
          <dt className="text-xs leading-relaxed text-muted-foreground">{label}</dt>
          <dd className="mt-2 break-words text-base font-semibold tnum">{value}</dd>
        </div>)}
      </dl>
      <div className="space-y-2 text-xs leading-relaxed text-muted-foreground">
        <div className="flex flex-wrap gap-x-6 gap-y-1">
          <span>行业 · {security?.industry || security?.sector || '暂无分类'}</span>
          <span>财报日期 · {security?.earnings_date || '暂无可靠数据'}</span>
          <span>档案风险数据截至 · {security?.risk_as_of || '暂无'}</span>
          <span className="break-all">行情时间 · {stock.quote_time || '源未提供'}</span>
        </div>
        <p>成交额中位数以日收盘价 × 成交股数估算。风险指标使用已完成日线。</p>
      </div>

      {fromOversold && chart}
      <section className="space-y-3" aria-labelledby="stock-valuation">
        <h2 id="stock-valuation" className="font-display text-lg font-semibold">估值与基本面快照</h2>
        <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border bg-border md:grid-cols-4">
          {valuation.map(({ label, display, metric }) => <div key={label} className="min-w-0 bg-card p-3 sm:p-4">
            <dt className="text-xs text-muted-foreground">{label}</dt>
            <dd className="mt-2 break-words font-semibold tnum">{display}</dd>
            {label === '市值' && <dd className="mt-1 text-xs text-muted-foreground">口径 · {cap.basis ? CAP_LABELS[cap.basis] : '暂无'}</dd>}
            {metric.value !== null && <dd className="mt-1 break-words text-xs leading-relaxed text-muted-foreground">
              来源 · {metric.source ?? '暂无'}{metric.reportDate && <><br />报告期 · {metric.reportDate}</>}
            </dd>}
          </div>)}
        </dl>
        <p className="text-xs leading-relaxed text-muted-foreground">市值以当地货币计。港股挂牌市值按港股挂牌股本口径，流通市值按流通股本口径。</p>
      </section>

      <section className="space-y-3" aria-labelledby="stock-settlement">
        <h2 id="stock-settlement" className="font-display text-lg font-semibold">{fromOversold ? '网站常规追踪记录' : '历史前瞻追踪结算表现'}</h2>
        {fromOversold && <p className="text-sm text-muted-foreground">以下是这只股票在常规选股里的历史记录。超跌模拟的成绩在独立账本里计算。</p>}
        {data ? <>
          <p className="text-xs leading-5 text-muted-foreground">连续几天买入，常会经历相同的涨跌。不重叠的算法从最早一期开始，到计划卖出日才能接下一期。缺价也保留排期。不同期仍会受同一市场趋势影响。</p>
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">{stock.windows.map(window => <SettlementCard key={window.byOpening.horizon} window={window} />)}</div>
          <p className="text-xs leading-relaxed text-muted-foreground">同一策略、开仓日和持有期取最早冻结名单。不同策略同一天买入这只股票，主表只计一次。胜率是已结算成交中扣费后赚钱的比例。{isFiniteNumber(data.protocol?.cost_bps_per_side) && `追踪档案按每边 ${data.protocol.cost_bps_per_side} 基点计费。`}</p>
        </> : <p className="text-sm text-muted-foreground">{tracking.loading ? '正在读取追踪档案…' : '暂无可用追踪档案。'}</p>}
      </section>

      {!fromOversold && chart}
      {security && <>
        <section className="space-y-3">
          <h2 className="text-sm font-semibold">入选原因</h2>
          <p className="break-words text-sm leading-relaxed">{security.reason}</p>
          {security.factor_note && <p className="break-words text-xs leading-relaxed text-muted-foreground">{security.factor_note}</p>}
          <p className="text-xs text-muted-foreground">最近入选 · {security.last_seen ? scanTimeInfo(security.last_seen).display : '暂无'}</p>
        </section>
        {data && <StockAppearances key={code+'-'+data.generated_at+'-'+(data.history_refresh.appearance_index?.older?.[code]?.sha256 ?? 'legacy')} code={code} data={data} />}
      </>}
    </div>
  </AppShell>
}
