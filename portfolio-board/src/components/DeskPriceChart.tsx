import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { useCandles } from '@/hooks/useCandles'
import { dayLabel, type Bar } from '@/lib/candles'
import { currencyOf } from '@/lib/screener'
import { Loader2 } from 'lucide-react'

const H = 180
const PRICE_TOP = 10
const PRICE_BOTTOM = 119
const VOLUME_BASE = 155
const PERIODS = [20, 60, 120, 250]
const fmt = (n: number) => n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 3 })
const stamp = (day: number, crossYear: boolean) => dayLabel(day).slice(crossYear ? 2 : 5).replaceAll('-', '/')

function chartLayout(bars: Bar[], width: number) {
  const high = Math.max(...bars.map(bar => bar[4]))
  const low = Math.min(...bars.map(bar => bar[4]))
  const ceiling = Math.max(1, ...bars.map(bar => bar[5]))
  const range = high - low
  const right = width - Math.max(45, fmt(high).length * 6.6 + 8)
  const step = (right - 3) / (bars.length - 1)
  const points = bars.map((bar, index) => ({
    x: 3 + index * step,
    y: PRICE_TOP + (range === 0 ? 0.5 : (high - bar[4]) / range) * (PRICE_BOTTOM - PRICE_TOP),
    height: bar[5] / ceiling * 24,
    up: bar[4] > bar[1],
  }))
  const line = points.map(({ x, y }, i) => (i ? 'L' : 'M') + x.toFixed(2) + ' ' + y.toFixed(2)).join(' ')
  return { high, low, range, step, right, points, line }
}

function Plot({ bars, code }: { bars: Bar[]; code: string }) {
  const graph = useRef<SVGSVGElement>(null)
  const [width, setWidth] = useState(310)
  const [cursor, setCursor] = useState<number | null>(null)
  const fillId = useId()
  const last = bars.length - 1
  const crossYear = Math.trunc(bars[0][0] / 10000) !== Math.trunc(bars[last][0] / 10000)
  const i = Math.min(last, cursor ?? last)
  const bar = bars[i]
  const { high, range, step, right, points, line } = useMemo(() => chartLayout(bars, width), [bars, width])
  const at = points[i]
  const change = (bar[4] / bars[0][4] - 1) * 100
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(210, Math.round(entry.contentRect.width))))
    observer.observe(graph.current!)
    return () => observer.disconnect()
  }, [])
  return <>
    <div className="price-chart-caption">
      <span>{dayLabel(bar[0])}　收 <b>{fmt(bar[4])}</b></span>
      <span title="自区间首日收盘至光标处的复权涨跌，未扣费" className={change > 0 ? 'rise' : change < 0 ? 'fall' : ''}>
        {cursor === null ? '区间' : '截至光标'} {change > 0 ? '+' : ''}{change.toFixed(2)}%
      </span>
    </div>
    <svg viewBox={`0 0 ${width} ${H}`} ref={graph} className="price-chart-plot"
      aria-label={`${code} 复权收盘价，左右键逐日查看`} tabIndex={0} role="slider"
      aria-valuemin={1} aria-valuemax={bars.length} aria-valuenow={i + 1}
      aria-valuetext={`${dayLabel(bar[0])} 收盘 ${fmt(bar[4])} ${currencyOf(code)}`}
      onPointerMove={event => {
        const rect = event.currentTarget.getBoundingClientRect()
        setCursor(Math.max(0, Math.min(last, Math.round(((event.clientX - rect.left) * width / rect.width - 3) / step))))
      }}
      onPointerDown={event => {
        const rect = event.currentTarget.getBoundingClientRect()
        setCursor(Math.max(0, Math.min(last, Math.round(((event.clientX - rect.left) * width / rect.width - 3) / step))))
      }}
      onPointerLeave={event => { if (event.pointerType === 'mouse') setCursor(null) }}
      onBlur={() => setCursor(null)}
      onKeyDown={event => {
        if (event.key === 'ArrowLeft' || event.key === 'ArrowDown') setCursor(Math.max(i - 1, 0))
        else if (event.key === 'ArrowRight' || event.key === 'ArrowUp') setCursor(Math.min(last, i + 1))
        else if (event.key === 'Home') setCursor(0)
        else if (event.key === 'End') setCursor(last)
        else return
        event.preventDefault()
      }}>
      <defs><linearGradient id={fillId} x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stopColor="#0a9297" stopOpacity=".19" />
        <stop offset="100%" stopColor="#0a9297" stopOpacity=".012" />
      </linearGradient></defs>
      {(range ? [0, 1, 2, 3] : [1.5]).map(n => {
        const y = PRICE_TOP + (PRICE_BOTTOM - PRICE_TOP) * n / 3
        return <g key={n}><line x1={3} y1={y} x2={right} y2={y} stroke="#dce5e9" strokeDasharray="2 3" />
          <text x={width - 1} y={y + 3} textAnchor="end">{fmt(high - range * n / 3)}</text></g>
      })}
      <path d={`${line} V${PRICE_BOTTOM + 5} H3 Z`} fill={`url(#${fillId})`} />
      <path d={line} stroke="#087980" strokeWidth="1.7" strokeLinejoin="round" fill="none" />
      <path d={`M3 ${VOLUME_BASE} H${right}`} stroke="#dfe5eb" />
      {points.map(({ x, height, up }, n) =>
        <line x1={x} x2={x} y1={VOLUME_BASE - height} y2={VOLUME_BASE} key={bars[n][0]}
          stroke={up ? '#e6a0a4' : '#80c9bc'} strokeWidth={Math.max(.7, Math.min(8, step * .73))} />)}
      <text x={width-1} y={151} textAnchor="end">成交量</text>
      {[0, Math.floor(last / 2), last].map((index, n) =>
        <text key={index} x={points[index].x} y={174} textAnchor={n === 0 ? 'start' : n === 1 ? 'middle' : 'end'}>{stamp(bars[index][0], crossYear)}</text>)}
      {cursor !== null && <g stroke="#527681" strokeDasharray="3 3">
        <line x1={at.x} x2={at.x} y1="3" y2={VOLUME_BASE} /><line x1="3" x2={right} y1={at.y} y2={at.y}/></g>}
      <circle cx={at.x} cy={at.y} r="3.8" fill="#087980" stroke="white" strokeWidth="1.5" />
    </svg>
  </>
}

export default function DeskPriceChart({ code }: { code: string }) {
  const { data, error, loading, retry } = useCandles(code)
  const [period, setPeriod] = useState(60)
  const bars = useMemo(() => data?.bars.slice(-period) ?? [], [data, period])
  return <section className="price-chart" aria-label="复权日线走势">
    <div className="price-chart-head">
      <span title="日线来自历史档案，复权收盘价可能与扫描价格不同。">复权收盘</span>
      <div role="group" aria-label="日线区间">
        {PERIODS.map(n => <button type="button" key={n} onClick={() => setPeriod(n)} aria-pressed={period === n}>{n}日</button>)}
      </div>
    </div>
    {loading ? <div className="price-chart-empty" role="status"><Loader2 className="animate-spin" size={17} /> 读取日线</div>
      : error ? <div className="price-chart-empty" role="status">{error}<button onClick={retry} type="button">重试</button></div>
      : bars.length < 3 ? <div className="price-chart-empty">可用日线不足，暂不绘图。</div>
      : <Plot key={code + period} bars={bars} code={code} />}
    {bars.length >= 3 && bars.length < period && <p>可用日线仅 {bars.length} 条，按实际区间绘制。</p>}
  </section>
}
