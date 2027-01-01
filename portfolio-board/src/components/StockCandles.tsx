import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router'
import { CandlestickSeries, ColorType, createChart, createSeriesMarkers, HistogramSeries } from 'lightweight-charts'
import type { IChartApi, ISeriesMarkersPluginApi, Time } from 'lightweight-charts'
import { useCandles } from '@/hooks/useCandles'
import { chartPeriods, dayLabel, tradeMarkers } from '@/lib/candles'
import type { Bar, TradeMarker } from '@/lib/candles'
import { currencyOf, formatNumber } from '@/lib/screener'
import type { Evaluation } from '@/types/tracking'
import { Button } from '@/components/ui/button'

const UP = '#b82c3a'
const DOWN = '#138064'
const price = (v: number | undefined) => v == null ? '暂无' : formatNumber(v, 3)
const statusLabel: Record<string, string> = { pending: '持有中或等待开盘', matured: '已到期', missing_entry: '缺买入价格', missing_exit: '缺卖出价格', no_trade: '当日无成交，保留现金' }

function CandleCanvas({ code, bars, markers, sessions }: { code: string; bars: Bar[]; markers: TradeMarker[]; sessions: number }) {
  const container = useRef<HTMLDivElement>(null)
  const chartRef = useRef<IChartApi | null>(null)
  const markersRef = useRef<ISeriesMarkersPluginApi<Time> | null>(null)
  const [hovered, setHovered] = useState<Bar | null>(null)
  const [chartError, setChartError] = useState(false)
  const active = hovered ?? bars.at(-1)
  const change = active && active[1] > 0 && Number.isFinite(active[1]) && Number.isFinite(active[4])
    ? (active[4] / active[1] - 1) * 100 : NaN
  const changeLabel = Number.isFinite(change) ? `${change.toFixed(2)}%` : '暂无'
  useEffect(() => {
    if (!container.current || bars.length === 0) return
    setChartError(false)
    setHovered(null)
    let chart: IChartApi | undefined
    try {
      chart = createChart(container.current, {
        autoSize: true, height: 360,
        layout: { background: { type: ColorType.Solid, color: '#ffffff' }, textColor: '#626c7e', fontSize: 11, attributionLogo: true },
        grid: { vertLines: { color: '#f0f2f5' }, horzLines: { color: '#edf0f4' } },
        rightPriceScale: { borderColor: '#dfe3e8', scaleMargins: { top: 0.14, bottom: 0.08 } },
        timeScale: { borderColor: '#dfe3e8', rightOffset: 4, timeVisible: false },
        localization: { locale: 'zh-CN', dateFormat: 'yyyy-MM-dd' },
        handleScroll: { vertTouchDrag: false },
      })
      chartRef.current = chart
      const candle = chart.addSeries(CandlestickSeries, { upColor: UP, downColor: DOWN, borderUpColor: UP, borderDownColor: DOWN, wickUpColor: UP, wickDownColor: DOWN,
        priceFormat: { type: 'price', precision: 3, minMove: 0.001 } })
      const volume = chart.addSeries(HistogramSeries, { priceFormat: { type: 'volume' }, lastValueVisible: false, priceLineVisible: false }, 1)
      volume.priceScale().applyOptions({ scaleMargins: { top: 0.15, bottom: 0 } })
      chart.panes()[1].setHeight(80)
      candle.setData(bars.map(([day, open, high, low, close]) => ({ time: dayLabel(day), open, high, low, close })))
      volume.setData(bars.map(([day, open, , , close, value]) => ({ time: dayLabel(day), value, color: close >= open ? '#b82c3a77' : '#13806477' })))
      markersRef.current = createSeriesMarkers(candle)
      const byDay = new Map(bars.map(b => [dayLabel(b[0]), b]))
      chart.subscribeCrosshairMove(event => {
        const time = event.time
        const key = typeof time === 'string' ? time : time && typeof time === 'object' ? `${time.year}-${String(time.month).padStart(2, '0')}-${String(time.day).padStart(2, '0')}` : ''
        setHovered(byDay.get(key) ?? null)
      })
    } catch {
      chart?.remove()
      chartRef.current = null
      markersRef.current = null
      setChartError(true)
    }
    return () => {
      markersRef.current = null
      chartRef.current?.remove()
      chartRef.current = null
    }
  }, [bars])

  useEffect(() => {
    markersRef.current?.setMarkers(markers.map(m => ({
      time: m.time, position: m.kind === 'buy' ? 'belowBar' : 'aboveBar', color: m.kind === 'buy' ? '#1959a6' : '#a85610',
      shape: m.kind === 'buy' ? 'arrowUp' : 'arrowDown', text: m.kind === 'buy' ? '模拟买入' : '模拟卖出',
    })))
  }, [bars, markers])

  useEffect(() => {
    chartRef.current?.timeScale().setVisibleLogicalRange({ from: Math.max(0, bars.length - sessions), to: bars.length + 3 })
  }, [bars, sessions])
  return <div className="min-w-0 rounded-md border bg-white">
    <div className="flex flex-wrap items-center justify-between gap-2 border-b px-3 py-2 text-xs"><span className="tnum">{active ? dayLabel(active[0]) : '—'} · {currencyOf(code)}</span><span className="text-muted-foreground">收盘对比开盘，红涨绿跌</span></div>
    {active && <dl aria-label="日K价格明细" className="grid grid-cols-3 gap-x-3 gap-y-2 px-3 py-3 text-xs sm:grid-cols-6">{[['开盘', price(active[1])], ['最高', price(active[2])], ['最低', price(active[3])], ['收盘', price(active[4])], ['开盘至收盘涨跌', changeLabel], ['成交量（源单位）', formatNumber(active[5], 0)]].map(([label, value]) => <div key={label}><dt className="text-muted-foreground" title={label}>
        {label === '开盘至收盘涨跌' ? <>开<span className="hidden sm:inline">盘至</span>收<span className="hidden sm:inline">盘</span>涨跌</>
          : label === '成交量（源单位）' ? <>成交量<span className="hidden sm:inline">（源单位）</span></> : label}
      </dt><dd className="mt-1 break-all font-medium tnum">{value}</dd></div>)}</dl>}
    {chartError && <p role="alert" className="px-3 py-8 text-sm text-destructive">图表暂时无法显示，可展开下方日线表格查看价格。</p>}
    <div ref={container} className={`h-[360px] min-w-0 w-full ${chartError ? 'hidden' : ''}`} role="img" aria-label={`${code} 日K线与成交量，蓝色为模拟买入，棕色为模拟卖出`} />
    <div className="flex flex-wrap items-center gap-2 border-t px-3 py-2">
      <Button size="sm" variant="outline" aria-label="放大K线" onClick={() => { const t = chartRef.current?.timeScale(); const r = t?.getVisibleLogicalRange(); if (r) t?.setVisibleLogicalRange({ from: r.to - (r.to - r.from) * 0.75, to: r.to }) }}>放大</Button>
      <Button size="sm" variant="outline" aria-label="缩小K线" onClick={() => { const t = chartRef.current?.timeScale(); const r = t?.getVisibleLogicalRange(); if (r) t?.setVisibleLogicalRange({ from: r.to - (r.to - r.from) * 1.3, to: r.to }) }}>缩小</Button>
      <Button size="sm" variant="ghost" onClick={() => chartRef.current?.timeScale().fitContent()}>显示全部</Button>
      <span className="text-[11px] text-muted-foreground">拖动看历史，滑动或双指缩放；点按查看当天价格。</span>
    </div>
  </div>
}

export default function StockCandles({ code, evaluations, chartOnly, settledThrough }: {
  code: string; evaluations: Evaluation[]; chartOnly?: boolean; settledThrough?: number
}) {
  const { data, error, loading, retry } = useCandles(code)
  const [params, setParams] = useSearchParams()
  const location = useLocation()
  const simulationRef = useRef<HTMLDivElement>(null)
  const [sessions, setSessions] = useState(60)
  const periods = useMemo(() => chartOnly ? [] : chartPeriods(evaluations, code), [chartOnly, evaluations, code])
  const period = periods.find(p => p.id === params.get('period')) ?? periods[0]
  const bars = data?.bars
  const { markers, warnings } = useMemo(() => tradeMarkers(period, code, bars ?? []), [period, code, bars])
  const holding = period?.row.baskets[period.mode]?.holdings.find(h => h.code === code)
  const target = useRef<HTMLElement>(null)
  const requested = params.get('period')
  const anchored = useRef<string | null>(null)
  useEffect(() => {
    if (!requested || period?.id!==requested || anchored.current===requested) return
    const id = requestAnimationFrame(() => {
      if (target.current) {
        target.current.scrollIntoView({ block: 'start' })
        anchored.current=requested
      }
    })
    return () => cancelAnimationFrame(id)
  }, [requested,period?.id])
  const simulation = chartOnly ? <p className="rounded-md bg-muted/40 p-3 text-xs leading-relaxed">
      这里只看股价走势。模拟买卖、费用和到期成绩请看
      <Link to="/tracking/oversold" className="font-medium text-primary underline">超跌账本</Link>。
      <Link to={'/stock/' + encodeURIComponent(code)} className="font-medium text-primary underline">查看常规追踪标记</Link>
    </p> : periods.length > 0 ? <div className="space-y-2 rounded-md border bg-muted/30 p-3">
      <label className="block space-y-2 text-xs"><span className="font-medium">查看哪一期模拟跟踪</span><select aria-label="K线跟踪期" className="h-10 w-full min-w-0 rounded border bg-white px-2" value={period?.id ?? ''} onChange={e => { const next = new URLSearchParams(params); next.set('period', e.target.value); setParams(next, { replace: true, state: location.state }) }}>{periods.map(p => <option key={p.id} value={p.id}>{p.row.scheduled_entry_date ? dayLabel(p.row.scheduled_entry_date) : '未定日期'} · {p.row.strategy_name} · {p.row.horizon}交易日 · {p.mode === 'selected' ? '最终排序' : '原排序'} · {p.row.prospective ? '前瞻' : '历史导入'}</option>)}</select></label>
      {holding?.entry_conflict && <p className="rounded-md bg-amber-50 p-3 text-xs leading-5 text-amber-900">
        模拟买入时记录为 {price(holding.entry_conflict.recorded)}，后来查到的同一天开盘价为 {holding.entry_conflict.observed.map(x=>price(x)).join('、')}。可能与分红调整或行情修订有关。保留原价，核对清楚前不计算收益。
      </p>}
      {holding?.price_evidence?.basis==='cash_adjusted_to_entry' && <p className="text-xs leading-5 text-muted-foreground">
        持有期间有 {holding.price_evidence.dividends.length} 次除息。下面显示原始开盘价。计算收益时按每次分红折算，等值卖价为 {price(holding.exit_price)}，不代表这个价格能成交。
      </p>}
      {holding?.price_evidence?.basis==='raw_open_pair' && holding.price_evidence.source==='tencent_us_daily' && <p className="text-xs leading-5 text-muted-foreground">
        备用行情已核对。买卖价均取自腾讯 {holding.price_evidence.provider_symbol} 同一段日线。原买价未变，持有期内每天的开盘和收盘与另一份报价一致，未发现分红或拆并股。
      </p>}
      {code==='US.BKH' && holding?.status==='matured' && !holding.price_evidence && period?.row.exit_date!=null
        && period.row.exit_date>=20261116 && period.row.entry_date!=null && period.row.entry_date<=20261116 &&
        <p className="rounded-md bg-amber-50 p-3 text-xs leading-5 text-amber-900">
          BKH 在这期更名为 HZN。下面保留早期模拟结果，尚缺能复核整段行情的凭据。
          {period.row.exit_date>=20261117 && <>这期还跨过 11 月 17 日除息日，分红是否计入有待核实。
            <a className="underline" href="https://ir.blackhillscorp.com/news-releases/news-release-details/black-hills-corp-announces-quarterly-dividend-29" target="_blank" rel="noreferrer">核对分红公告</a></>}
        </p>}
      {holding?.price_evidence?.basis==='single_adjusted_series' && <p className="text-xs text-muted-foreground">
        BKH 更名为 HZN。已核对证券身份和分红，两端统一按 HZN 复权价计算，原记录买价 {price(holding.price_evidence.original_entry_price)}。
        <a className="underline" href="https://www.sec.gov/Archives/edgar/data/1130464/000110465926127601/tm2629827d1_8k.htm" target="_blank" rel="noreferrer">核对更名公告</a>
      </p>}
      {holding && period && <div className="flex flex-wrap gap-x-5 gap-y-2 text-xs tnum"><span>状态：{statusLabel[holding.status] ?? holding.status}</span><span>模拟买入：{period.row.entry_date ? dayLabel(period.row.entry_date) : '等待开盘'} · {price(period.row.entry_date ? holding.entry_price : undefined)}</span><span>模拟卖出：{period.row.exit_date ? dayLabel(period.row.exit_date) : `预计 ${period.row.scheduled_exit_date ? dayLabel(period.row.scheduled_exit_date) : '待定'}`} · {price(period.row.exit_date ? holding.price_evidence?.raw_exit_price ?? holding.exit_price : undefined)}</span><span>扣费收益：{holding.return_pct == null || !['matured', 'no_trade'].includes(holding.status) ? '待定' : `${formatNumber(holding.return_pct)}%`}</span></div>}
      <p className="text-[11px] leading-relaxed text-muted-foreground">蓝色箭头为模拟买入日，棕色为模拟卖出日。价格以此处记录为准。预计日期不画成已成交，模拟记录不代表真实下单。</p>
    </div> : <p className="text-xs text-muted-foreground">该股尚未进入跟踪组合，取得日线后可看走势；暂无模拟买卖标记。</p>
  const simulationFirst = chartOnly || !!requested || !!holding?.entry_conflict || warnings.length > 0
  return <section ref={target} className="min-w-0 scroll-mt-32 space-y-3" aria-label="股票日K线">
    <div className="sc-chart-tools">
      <h2 className="text-sm font-semibold">日K线与成交量</h2>
      <div className="flex flex-wrap gap-1" role="group" aria-label="K线显示范围">
        {[[20, '1个月'], [60, '3个月'], [120, '6个月'], [260, '12个月']].map(([n, label]) =>
          <button key={n} type="button" aria-pressed={sessions === n} onClick={() => setSessions(Number(n))}
            title={`约 ${n} 个交易日`}
            className={`rounded border px-3 py-1.5 text-xs ${sessions === n ? 'border-primary bg-primary text-primary-foreground' : 'bg-white'}`}>
            {label}
          </button>)}
      </div>
      <Button variant="ghost" size="sm" disabled={loading} onClick={retry}>刷新K线</Button>
    </div>
    {simulationFirst && simulation}
    {loading && <p role="status" className="py-12 text-center text-sm text-muted-foreground">正在读取日K线…</p>}
    {error && <div role="alert" className="rounded border p-4 text-sm"><p>{error}</p><Button className="mt-3" variant="outline" size="sm" onClick={retry}>重试日K线</Button></div>}
    {data && !data.bars.length && <p className="border-y py-12 text-center text-sm text-muted-foreground">暂无完整的开、高、低、收和成交量数据，暂不绘制K线。</p>}
    {bars && bars.length > 0 && <>
      <div className="sc-chart-facts">
        <p>日线截至 {dayLabel(data!.as_of!)} · {bars.length} 根<span className="sc-currency"> · {currencyOf(code)}</span></p>
        {!chartOnly && <span>{markers.length} 个模拟买卖标记</span>}
        {!simulationFirst && periods.length > 0 && <button type="button" onClick={() => {
          simulationRef.current?.focus({ preventScroll: true })
          simulationRef.current?.scrollIntoView({ block: 'start' })
        }}>查看模拟期</button>}
      </div>
      {settledThrough != null && data!.as_of! < settledThrough && <p className="text-xs leading-relaxed text-amber-800" role="status">
        网站已核对到 {dayLabel(settledThrough)}，本股日线暂时只到 {dayLabel(data!.as_of!)}。图上最后一根可能早于名单日期。
      </p>}
      {data!.rejected_rows > 0 && <p className="text-xs leading-relaxed text-amber-800">原始历史中有 {data!.rejected_rows} 条异常日线已排除，缺失位置不补画K线。</p>}
      {data!.source === 'chart_history' && <p className="text-xs leading-relaxed text-muted-foreground">使用图表专用补充日线；这份补充数据只用于展示。</p>}
      <CandleCanvas code={code} bars={bars} markers={markers} sessions={sessions} />
      {warnings.map(w => <p key={w} className="text-xs leading-relaxed text-amber-800">{w}</p>)}
      <details className="text-xs"><summary className="cursor-pointer py-2 font-medium">日线价格表（支持不用图表查看）</summary><div className="max-h-80 overflow-auto"><table className="w-full text-right text-xs tnum"><thead className="sticky top-0 bg-white"><tr>{['日期', '开盘', '最高', '最低', '收盘', '成交量（源单位）'].map(x => <th key={x} className="whitespace-nowrap border-b p-2 font-normal">{x}</th>)}</tr></thead><tbody>{[...bars].reverse().map(b => <tr key={b[0]} className="border-b">{b.map((v, i) => <td key={i} className="whitespace-nowrap p-2">{i === 0 ? dayLabel(v) : i === 5 ? formatNumber(v, 0) : price(v)}</td>)}</tr>)}</tbody></table></div></details>
    </>}
    {!simulationFirst && <div ref={simulationRef} tabIndex={-1}>{simulation}</div>}
    <p className="text-[11px] leading-relaxed text-muted-foreground">各档约 20、60、120、260 个交易日，以已取得的收盘日线为限。行情非实时。图上开盘、最高、最低、收盘价均按数据源复权。成交量保留原单位，可能用股或手，跨来源比较时请留意。{!chartOnly && '买卖价与图上价格不一致时，隐藏对应标记。'}</p>
    <p className="text-[10px] text-muted-foreground">图表使用 <a href="https://www.tradingview.com/" target="_blank" rel="noreferrer" className="underline">TradingView Lightweight Charts™</a>，Copyright © 2025 TradingView, Inc.</p>
  </section>
}