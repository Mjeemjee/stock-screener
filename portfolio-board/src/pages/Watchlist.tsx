import { useMemo, useRef, useState } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router'
import { ArrowDown, ArrowUp, ArrowUpDown, ArrowUpRight, Check, Columns2, Download, Plus, Search, Star, X } from 'lucide-react'
import AppShell from '@/components/AppShell'
import WatchButton from '@/components/WatchButton'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useScreenerResults } from '@/hooks/useScreenerResults'
import { useWatchlist } from '@/hooks/useWatchlist'
import { useTracking } from '@/hooks/useTracking'
import { dayLabel, validCode } from '@/lib/candles'
import { validDate } from '@/lib/validation'
import { formatNumber, isFiniteNumber, scanTimeInfo, type MarketFilter } from '@/lib/screener'
import { buildWatchlistRows, watchlistToCsv, type WatchlistRow } from '@/lib/stockInsights'
import './Security.css'

const pct = (value: number | null) => value === null ? '暂无' : `${formatNumber(value)}%`
const changeLabel = (value: number | null) => value !== null && value > 0 ? '+' + pct(value) : pct(value)
const priceLabel = (row: WatchlistRow) => row.last_price === null ? '暂无' : `${formatNumber(row.last_price)} ${row.currency}`
const minutes = (value: string) => value.replaceAll('/', '-').replace(/\s(\d{2}:\d{2}):\d{2}$/, ' $1')
const metrics = [
  { label: '20 日年化波动', key: 'volatility_20d_pct', display: (row: WatchlistRow) => pct(row.volatility_20d_pct) },
  { label: '120 日最大回撤', key: 'drawdown_120d_pct', display: (row: WatchlistRow) =>
    pct(row.drawdown_120d_pct) + (row.risk_window_sessions && row.risk_window_sessions < 120 ? `（${row.risk_window_sessions} 日）` : '') },
  { label: '20 日成交额中位数', key: 'median_turnover_20d', display: (row: WatchlistRow) =>
    row.median_turnover_20d === null ? '暂无' : `${formatNumber(row.median_turnover_20d / 1e6)}M ${row.currency}` },
  { label: '股息率 TTM', key: 'dividend_ratio_ttm', display: (row: WatchlistRow) => pct(row.dividend_ratio_ttm) },
] as const
const comparisonMetrics = [
  { label: '报价快照', display: priceLabel },
  { label: '当日涨跌', display: (row: WatchlistRow) => changeLabel(row.change_rate) },
  { label: '行情时间', display: (row: WatchlistRow) => row.quote_time?.replaceAll('/', '-') || '暂无' },
  ...metrics,
  { label: '市盈率 TTM', display: (row: WatchlistRow) => row.pe_ttm_ratio === null ? '暂无' : formatNumber(row.pe_ttm_ratio) },
  { label: '市净率 PB', display: (row: WatchlistRow) => row.pb_ratio === null ? '暂无' : formatNumber(row.pb_ratio) },
]
const orderOptions = [
  ['added', '添加顺序'], ['change_desc', '涨幅高到低'], ['change_asc', '涨幅低到高'],
  ['volatility_asc', '波动率低到高'], ['volatility_desc', '波动率高到低'],
  ['drawdown_desc', '回撤浅到深'], ['drawdown_asc', '回撤深到浅'],
  ['dividend_desc', '股息高到低'], ['dividend_asc', '股息低到高'],
]
const sortKeys = { change: 'change_rate', volatility: 'volatility_20d_pct', drawdown: 'drawdown_120d_pct', dividend: 'dividend_ratio_ttm' } as const

function orderRows(rows: WatchlistRow[], sort: string) {
  if (sort === 'added') return rows
  const [field, direction] = sort.split('_')
  const key = sortKeys[field as keyof typeof sortKeys]
  if (!key) return rows
  return rows.sort((a, b) => {
    const x = a[key], y = b[key]
    if (x === null) return y === null ? 0 : 1
    if (y === null) return -1
    return direction === 'asc' ? x - y : y - x
  })
}

type HistoryPoint = [number, number]
function validHistory(rows?: HistoryPoint[]): rows is HistoryPoint[] {
  return Array.isArray(rows) && rows.length >= 2 && rows.every((row, i) =>
    Array.isArray(row) && validDate(row[0]) && isFiniteNumber(row[1]) &&
    row[1] > 0 && (i === 0 || row[0] > rows[i-1][0]))
}

// Use the intersection before taking the last 20 observations. Never fill one market's holidays.
function sharedCloses(left?: HistoryPoint[], right?: HistoryPoint[]) {
  if (!validHistory(left) || !validHistory(right)) return []
  const matches = new Map(right)
  const pairs = left.flatMap(([day, a]) => {
    const b = matches.get(day)
    return b === undefined ? [] : [{ day, a, b }]
  }).slice(-20)
  if (pairs.length < 2) return []
  const points = pairs.map(({ day, a, b }) => ({ day, a: 100 * (a / pairs[0].a), b: 100 * (b / pairs[0].b) }))
  return points.every(({ a, b }) => isFiniteNumber(a) && isFiniteNumber(b)) ? points : []
}

type Closes = ReturnType<typeof sharedCloses>
function CompareChart({ points, pair }: { points: Closes; pair: string[] }) {
  const [cursor, setCursor] = useState<number | null>(null)
  if (points.length < 2) return <p className="sc-muted">两股共同的收盘记录不足 2 次或价格无效，暂不绘制对比走势。</p>
  const last = points.length - 1
  const index = Math.min(cursor ?? last, last)
  const active = points[index]
  const extent = Math.max(1, Math.ceil(Math.max(...points.flatMap(p => [Math.abs(p.a-100), Math.abs(p.b-100)]))))
  const x = (i: number) => 100 * i / last
  const y = (v: number) => 50 - (v - 100) * 46 / extent
  const trace = (key: 'a' | 'b') => points.map((p, i) => `${x(i)},${y(p[key])}`).join(' ')
  const day = dayLabel(active.day)
  const description = `${day}，${pair[0]} ${formatNumber(active.a)}，${pair[1]} ${formatNumber(active.b)}`
  return <section className="wl-plot" aria-label="原币收盘价走势对比">
    <div className="wl-legend">
      <time dateTime={day}>{day}</time>
      <span>{pair[0]} <strong>{formatNumber(active.a)}</strong></span>
      <span>{pair[1]} <strong>{formatNumber(active.b)}</strong></span>
    </div>
    <div className="wl-chart">
      <div aria-hidden className="wl-axis"><span>{100+extent}</span><span>100</span><span>{100-extent}</span></div>
      <div className="wl-traces">
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden>
          {[4,50,96].map(line => <line key={line} x1="0" x2="100" y1={line} y2={line} stroke="#dfe5eb" />)}
          <polyline points={trace('a')} stroke="#096b75" fill="none" />
          <polyline points={trace('b')} stroke="#ad5912" strokeDasharray="6 2" fill="none" />
          <line x1={x(index)} x2={x(index)} y1="0" y2="100" stroke="#687e8a" />
        </svg>
        {(['a','b'] as const).map(key => <i key={key} aria-hidden style={{ left: x(index)+'%', top: y(active[key])+'%' }} />)}
        <input aria-label="查看共同收盘日" aria-valuetext={description} type="range" min={0} max={last} value={index}
          onChange={event => setCursor(Number(event.currentTarget.value))}
          onPointerMove={event => {
            if (event.pointerType !== 'mouse' || event.buttons) return
            const bounds = event.currentTarget.getBoundingClientRect()
            setCursor(Math.round(last * Math.min(1, Math.max(0, (event.clientX-bounds.left)/bounds.width))))
          }} />
      </div>
      <div aria-hidden className="wl-days"><span>{dayLabel(points[0].day)}</span><span>{dayLabel(points[last].day)}</span></div>
    </div>
    <p>最近 {points.length} 个共同交易日，各自首日收盘价设为 100。按当地日期对齐，未换汇。滑动或按左右键查看。</p>
  </section>
}

function Sparkline({ history }: { history?: [number,number][] }) {
  const rows = history?.slice(-20)
  if (!validHistory(rows)) return <span className="sc-muted">暂无</span>
  const values = rows.map(([, close]) => close)
  const low = Math.min(...values), high = Math.max(...values)
  const points = values.map((v, i) => `${2 + 94*i/(values.length-1)},${high === low ? 13 : 23-20*(v-low)/(high-low)}`).join(' ')
  const last = rows[rows.length-1]
  const label = `${dayLabel(rows[0][0])} 至 ${dayLabel(last[0])}，${rows.length} 个收盘价，末值 ${formatNumber(last[1])}`
  return <div className="wl-spark" title={label}>
    <svg viewBox="0 0 98 26" aria-label={label} role="img">
      <polyline points={points} fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
    <span>{dayLabel(last[0]).slice(5)} 收盘</span>
  </div>
}

function StockLink({ row, pair }: { row: WatchlistRow; pair: string[] }) {
  const { pathname, search } = useLocation()
  return <Link to={`/stock/${encodeURIComponent(row.code)}`} state={{ from: pathname + search, fromLabel: '自选列表', watchPair: pair }} className="wl-stock">
    <strong>{row.name}</strong>{row.name !== row.code && <span>{row.code}</span>}
  </Link>
}

function Strategies({ row, hasScan }: { row: WatchlistRow; hasScan: boolean }) {
  if (!row.strategies.length) return <span className="sc-muted">{hasScan ? '无公开命中' : '暂无扫描数据'}</span>
  return <ul className="wl-strategies" aria-label="当前命中策略">
    {row.strategies.map(strategy => <li key={strategy.id}>
      <Link title={strategy.name} to={`/?strategy=${encodeURIComponent(strategy.id)}`}>
        {strategy.name.split(' · ')[0]}<ArrowUpRight size={12} aria-hidden />
      </Link>
    </li>)}
  </ul>
}

function CompareDialog({ rows, pair, hasScan, points }: {
  rows: WatchlistRow[]; pair: string[]; hasScan: boolean; points: Closes
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  return <>
    <button type="button" disabled={rows.length !== 2} className="wl-open" onClick={() => dialog.current?.showModal()}>
      <Columns2 size={15} aria-hidden />并排对比
    </button>
    <dialog className="wl-dialog" ref={dialog} aria-labelledby="compare-title"
      onClick={e => { if (e.target === e.currentTarget) dialog.current?.close() }}>
      <div>
        <div className="wl-dialog-head">
          <h2 id="compare-title">自选对比</h2>
          <button type="button" aria-label="关闭对比" onClick={() => dialog.current?.close()}><X size={18} /></button>
        </div>
        {rows.length === 2 && <CompareChart key={pair.join(',')} points={points} pair={pair} />}
        {rows.length === 2 ? <table>
          <thead><tr><th scope="col">指标</th>{rows.map(row => <th scope="col" key={row.code}><StockLink row={row} pair={pair} /></th>)}</tr></thead>
          <tbody>
            {comparisonMetrics.map(metric => <tr key={metric.label}>
              <th scope="row">{metric.label}</th>
              {rows.map(row => <td key={row.code}>{metric.display(row)}</td>)}
            </tr>)}
            <tr><th scope="row">公开命中</th>{rows.map(row => <td key={row.code}><Strategies row={row} hasScan={hasScan} /></td>)}</tr>
          </tbody>
        </table> : <p>自选名单已经更新，请重新选择两只标的。</p>}
        <p className="sc-muted">报价和成交额按各自币种展示，M 代表百万。两只标的的报价时间可能不同。</p>
      </div>
    </dialog>
  </>
}

export default function Watchlist() {
  const { items, toggle, error } = useWatchlist()
  const tracking = useTracking()
  const scan = useScreenerResults()
  const location = useLocation()
  const [params, setParams] = useSearchParams()
  const [query, setQuery] = useState('')
  const [notice, setNotice] = useState('')
  const [showSuggestions, setShowSuggestions] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const marketParam = params.get('market')
  const market: MarketFilter = marketParam === 'US' || marketParam === 'HK' ? marketParam : 'ALL'
  const sort = orderOptions.find(([key]) => params.get('sort') === key)?.[0] ?? 'added'
  const filter = params.get('q') ?? ''
  const matched = params.get('hits') === '1'
  const all = useMemo(() => buildWatchlistRows(items, tracking.data, scan.data), [items, tracking.data, scan.data])
  const saved = new Set(items.map(item => item.code))
  // HashRouter updates in a transition. Reflect checkbox changes synchronously for keyboard and touch.
  const [chosenPair, setChosenPair] = useState<string[]>(() => {
    const stored: unknown = location.state?.watchPair
    return Array.isArray(stored) ? [...new Set(stored.filter(code => saved.has(code)))].slice(0, 2) : []
  })
  const pair = chosenPair.filter(code => saved.has(code))
  const compared = pair.flatMap(code => all.filter(row => row.code === code))
  const left = tracking.data?.securities[pair[0]]?.history
  const right = tracking.data?.securities[pair[1]]?.history
  const points = useMemo(() => sharedCloses(left, right), [left, right])
  const rows = useMemo(() => {
    const key = filter.trim().toUpperCase()
    return orderRows(all.filter(row => (market === 'ALL' || row.market === market) && (!matched || row.strategies.length) &&
      (!key || row.code.toUpperCase().includes(key) || row.name.toUpperCase().includes(key))), sort)
  }, [all, filter, market, matched, sort])
  const hasFilters = filter !== '' || matched || market !== 'ALL' || sort !== 'added'
  const update = (changes: Record<string, string>, watchPair = pair) => {
    const next = new URLSearchParams(params)
    for (const [key, value] of Object.entries(changes)) {
      if (value) next.set(key, value)
      else next.delete(key)
    }
    setChosenPair(watchPair)
    setParams(next, { replace: true, state: { watchPair } })
  }
  const reset = () => update({ q: '', market: '', sort: '', hits: '' })
  const needle = query.trim().toUpperCase()
  const universe = useMemo(() => {
    const known = new Map(Object.values(tracking.data?.securities ?? {}).map(security => [security.code, security]))
    for (const strategy of scan.data?.strategies ?? []) {
      for (const hit of strategy.hits) if (!known.has(hit.code)) known.set(hit.code, hit)
    }
    return known
  }, [tracking.data, scan.data])
  const candidates = needle ? Array.from(universe.values()).filter(security =>
    security.code.toUpperCase().includes(needle) || security.name.toUpperCase().includes(needle)).slice(0, 8) : []
  const chosen = validCode(needle) ? needle : candidates.length === 1 ? candidates[0].code : null
  const canAdd = !!chosen && !saved.has(chosen)

  function add(code: string) {
    if (!code || saved.has(code)) return
    toggle({ code, name: universe.get(code)?.name ?? code })
    setQuery('')
    setShowSuggestions(false)
    setNotice(code)
    input.current?.focus()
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

  function sortable(label: string, key: keyof typeof sortKeys) {
    const active = sort.startsWith(key + '_')
    const ascending = active && sort.endsWith('_asc')
    const next = active ? ascending ? 'desc' : 'asc' : key === 'volatility' ? 'asc' : 'desc'
    const Icon = active ? ascending ? ArrowUp : ArrowDown : ArrowUpDown
    return <th scope="col" aria-sort={active ? ascending ? 'ascending' : 'descending' : 'none'}>
      <button type="button" onClick={() => update({ sort: key + '_' + next })}>{label}<Icon size={12} aria-hidden /></button>
    </th>
  }

  function pick(row: WatchlistRow) {
    const selected = pair.includes(row.code)
    return <label className="wl-pick">
      <input type="checkbox" aria-label={`对比 ${row.code}`} checked={selected} disabled={!selected && pair.length >= 2}
        onChange={() => update({}, selected ? pair.filter(code => code !== row.code) : [...pair, row.code])} />
    </label>
  }
  function quote(row: WatchlistRow) {
    if (row.last_price === null) return <span className="sc-muted">暂无报价</span>
    const lastDay = tracking.data?.securities[row.code]?.history?.at(-1)?.[0]
    const quoteDay = Number(row.quote_time?.slice(0, 10).replaceAll(/[-/]/g, ''))
    const older = validDate(quoteDay) && validDate(lastDay) && quoteDay < lastDay
    return <div className="wl-quote">
      <p><strong>{priceLabel(row)}</strong>
        <span className={row.change_rate && row.change_rate > 0 ? 'sc-up' : row.change_rate && row.change_rate < 0 ? 'sc-down' : 'sc-muted'}>
          {changeLabel(row.change_rate)}
        </span>
      </p>
      <span className={older ? 'sc-dated' : undefined} title={row.quote_time || undefined}>
        {older && '旧报价 · '}{row.quote_time ? minutes(row.quote_time) : '无报价时间'}
      </span>
    </div>
  }
  const scanTime = scan.data && scanTimeInfo(scan.data.generated_at)
  return <AppShell title="观察名单" subtitle={`${items.length} 只标的 · 保存在当前浏览器`}>
    <div className="watch-page">
      <div className="wl-toolbar">
        <form className="wl-add" onSubmit={event => { event.preventDefault(); if (chosen) add(chosen) }}
          onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) setShowSuggestions(false) }}
          onKeyDown={event => { if (event.key === 'Escape') { setShowSuggestions(false); input.current?.focus() } }}>
          <div className="wl-input">
            <Search size={15} aria-hidden />
            <Input ref={input} aria-label="添加观察标的" autoComplete="off" placeholder="名称或代码，如 HK.00700" value={query}
              onFocus={() => setShowSuggestions(true)}
              onChange={event => { setQuery(event.target.value); setNotice(''); setShowSuggestions(true) }} />
          </div>
          <Button type="submit" aria-label="添加代码到观察名单" disabled={!canAdd}><Plus size={15} />添加</Button>
          {showSuggestions && needle && <div className="wl-suggestions">
            {candidates.length > 0 ? <ul aria-label="搜索结果">
              {candidates.map(security => <li key={security.code}>
                <Link to={`/stock/${encodeURIComponent(security.code)}`}
                  state={{ from: location.pathname + location.search, fromLabel: '自选列表', watchPair: pair }}>
                  {security.name}<span>{security.code}</span>
                </Link>
                {saved.has(security.code) ? <span><Check size={14} />已添加</span> : <button type="button"
                  aria-label={`添加 ${security.code}`} onClick={() => add(security.code)}><Plus size={15} />添加</button>}
              </li>)}
            </ul> : <p role="status">{chosen && saved.has(chosen) ? '这只股票已在自选中。'
              : chosen ? '档案中暂未找到该股，可以先保存代码。' : '没有匹配项。请输入完整代码，如 HK.00700 或 US.AAPL。'}</p>}
          </div>}
        </form>
        {!error && notice && saved.has(notice) && <span role="status" className="sc-muted">已添加 {notice}</span>}
        {scanTime && <span className={scanTime.stale || scanTime.future ? 'text-xs text-amber-800' : 'sc-muted'}>
          {scanTime.stale ? '历史快照' : scanTime.future ? '扫描时间待核对' : '扫描快照'} · {scanTime.display}{scanTime.ageHours === null ? '（时区待核）' : ' HKT'}
        </span>}
      </div>
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      {(tracking.loading || scan.loading) && <p role="status" className="sc-muted">正在读取行情与扫描快照…</p>}
      {tracking.error && <p role="alert" className="text-xs text-destructive">追踪档案加载失败（{tracking.error}）<button type="button" className="underline" onClick={tracking.retry}>重试</button></p>}
      {scan.error && <p role="alert" className="text-xs text-destructive">扫描结果加载失败（{scan.error}）<button type="button" className="underline" onClick={scan.retry}>重试</button></p>}

      {!items.length ? <section className="sc-panel wl-empty">
        <Star size={26} strokeWidth={1.6} aria-hidden />
        <h2>观察名单为空。</h2>
        <p>搜索股票后点“添加”，或在选股结果里点星标。</p>
        <Link to="/">去选股台 <ArrowUpRight size={15} /></Link>
      </section> : <section className="sc-panel wl-sheet" aria-label="自选与风险比较">
        <div className="wl-filters">
          <div className="wl-input">
            <Search size={15} aria-hidden />
            <Input type="search" aria-label="筛选自选" placeholder="在自选中查找" value={filter}
              onChange={event => update({ q: event.target.value })} />
          </div>
          <select aria-label="市场筛选" value={market} onChange={event => update({ market: event.target.value === 'ALL' ? '' : event.target.value })}>
            <option value="ALL">全部市场</option><option value="HK">港股</option><option value="US">美股</option>
          </select>
          <select aria-label="排序" value={sort} onChange={event => update({ sort: event.target.value === 'added' ? '' : event.target.value })}>
            {orderOptions.map(([value,label]) => <option value={value} key={value}>{label}</option>)}
          </select>
          <label className="wl-matched"><input type="checkbox" checked={matched} onChange={() => update({ hits: matched ? '' : '1' })} />仅看公开命中</label>
          <Button type="button" variant="outline" disabled={!rows.length} onClick={exportCsv}><Download />导出 CSV</Button>
        </div>
        <div className="wl-count">
          <span role="status">当前显示 {rows.length} / {items.length} 只</span>
          {hasFilters && <button className="wl-clear" type="button" onClick={reset}>清除筛选</button>}
          {pair.length ? <div className="wl-pair">
            {pair.map(code => <button key={code} type="button" aria-label={`取消对比 ${code}`}
              onClick={() => update({}, pair.filter(item => item !== code))}>{code} <X size={13} aria-hidden /></button>)}
            {pair.length === 1 && <span className="sc-muted">再选 1 只</span>}
            <CompareDialog rows={compared} pair={pair} points={points} hasScan={!!scan.data} />
          </div> : <span className="wl-hint">勾选两只即可并排对比</span>}
        </div>

        {rows.length > 0 ? <>
          <table className="wl-table">
            <caption className="sr-only">观察名单风险对比</caption>
            <colgroup>{[38,'13%','16.5%','10.5%','10%','11%','12%','9%',undefined,40].map((width, i) => <col key={i} style={{ width }} />)}</colgroup>
            <thead><tr>
              <th scope="col"><span className="sr-only">对比</span></th><th scope="col">标的</th>
              {sortable('快照价 / 涨跌', 'change')}
              <th scope="col">近 20 次收盘</th>
              {sortable('20 日波动', 'volatility')}{sortable('120 日回撤', 'drawdown')}
              <th scope="col">成交额中位数</th>
              {sortable('股息率', 'dividend')}
              <th scope="col">公开命中</th>
              <th scope="col"><span className="sr-only">自选操作</span></th>
            </tr></thead>
            <tbody>{rows.map(row => <tr key={row.code} data-picked={pair.includes(row.code)}>
              <td>{pick(row)}</td>
              <th scope="row"><StockLink row={row} pair={pair} /></th>
              <td>{quote(row)}</td>
              <td><Sparkline history={tracking.data?.securities[row.code]?.history} /></td>
              {metrics.map(metric => <td key={metric.key} title={metric.label}>{metric.display(row)}</td>)}
              <td><Strategies row={row} hasScan={!!scan.data} /></td>
              <td><WatchButton code={row.code} name={row.name} /></td>
            </tr>)}</tbody>
          </table>
          <ul className="wl-mobile" aria-label="观察名单风险对比">
            {rows.map(row => <li key={row.code} data-picked={pair.includes(row.code)}>
              <div className="wl-mobile-top">{pick(row)}<StockLink row={row} pair={pair} />{quote(row)}<WatchButton code={row.code} name={row.name} /></div>
              <dl>{metrics.map(metric => <div key={metric.key}><dt>{metric.label}</dt><dd>{metric.display(row)}</dd></div>)}</dl>
              <div className="wl-mobile-foot"><Strategies row={row} hasScan={!!scan.data} />
                <Sparkline history={tracking.data?.securities[row.code]?.history} />
              </div>
            </li>)}
          </ul>
        </> : <div className="wl-empty">
          <p>{matched && !scan.data ? '暂时没有可核对的扫描数据。' : '当前筛选下没有自选股。'}</p>
          <button type="button" onClick={reset}>显示全部自选</button>
        </div>}
      </section>}
      {items.length > 0 && <p className="sc-muted wl-note">快照价、涨跌取自各股最近一次可用报价。折线显示档案中最近最多 20 次收盘，日期可能与快照不同。波动为 20 日年化值，回撤为区间最大值，成交额为 20 日中位数（M 代表百万原币），股息率为过去 12 个月。部分策略只公开前列名单。</p>}
    </div>
  </AppShell>
}