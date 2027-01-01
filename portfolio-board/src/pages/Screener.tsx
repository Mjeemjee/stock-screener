import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Link, useLocation, useNavigationType, useSearchParams } from 'react-router'
import {
  AlertTriangle, ArrowDownWideNarrow, ArrowUpNarrowWide, ArrowUpRight, Bookmark, Check,
  ChevronDown, CircleHelp, Download, Info, Loader2, PanelRightOpen, RefreshCw, Search, SlidersHorizontal, X,
} from 'lucide-react'
import AppShell from '@/components/AppShell'
import DeskDialog from '@/components/DeskDialog'
import FundamentalsHealth from '@/components/FundamentalsHealth'
import { FilterSheet, SavedViews } from '@/components/ScreenTools'
import { fmtMv, Preview, ResultRows } from '@/components/ScreenList'
import { Badge } from '@/components/ui/badge'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useScreenerResults } from '@/hooks/useScreenerResults'
import { useWatchlist } from '@/hooks/useWatchlist'
import { filterAndSortHits, hitsToCsv, isFiniteNumber, scanTimeInfo, fundamentalsHealth, marketFundamentals, type SortKey } from '@/lib/screener'
import { decodeView, DEFAULT_VIEW, encodeView, formatRange, matchesRanges, moveOf, MOVES, SORT_LABELS, VIEWS, type ColumnView, type ScreenView } from '@/lib/screenView'
import type { ScreenHit, ScreenerResults, StrategyResult } from '@/types/screener'
import './Screener.css'

const STATUS_STYLE: Record<string, { label: string; variant: 'default' | 'secondary' | 'outline' }> = {
  active: { label: '启用中', variant: 'default' },
  watch: { label: '观察中', variant: 'secondary' },
  paused: { label: '已暂停', variant: 'outline' },
}

function dataNote(result: StrategyResult) {
  const note = result.meta.cloud_note
  if (!note) return ''
  return note.replace('仅覆盖 risk.py 历史池中 risk_status 为 available 的股票。风险指标缺失时排除该股，缺值保持原样。PE 优先用快照 TTM，缺失时用快照 PE。',
    '只筛选历史日线足够、可计算波动和回撤的股票。市盈率优先取过去 12 个月的数值，缺失时使用行情快照中的普通市盈率。')
    .replace('免费云端港股数据，观察中。采用港股上市股份市值，非流通市值；与本机版分开追踪。美股暂未覆盖。',
      '免费云端港股数据，观察中。港股版按在港上市股份市值筛选，和按流通市值筛选的本机版分开追踪。美股有独立的高息策略。')
}

function StrategyDetails({ result, data }: { result: StrategyResult; data: ScreenerResults }) {
  const status = STATUS_STYLE[result.meta.status] ?? STATUS_STYLE.watch
  const valueMarket = result.meta.id === 'value_dividend_us' ? 'US' : result.meta.id === 'value_dividend_hk' ? 'HK' : null
  const market = valueMarket ?? (result.meta.markets.length === 1 ? result.meta.markets[0] : null)
  return <details className="border-b py-4">
    <summary className="cursor-pointer text-sm font-medium focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring">
      {result.meta.name}
      <Badge variant={status.variant} className="ml-2">{status.label}</Badge>
      <span className="ml-2 text-xs font-normal text-muted-foreground">{result.meta.markets.join(' / ')}</span>
    </summary>
    <div className="mt-3 space-y-2 text-sm leading-relaxed">
      <p>{result.meta.principle}</p>
      <p className="text-xs text-muted-foreground break-words">来源：{result.meta.source}</p>
      {result.meta.cloud_note && <p className="text-xs text-sky-700">{dataNote(result)}</p>}
      {(market === 'HK' || market === 'US') && (valueMarket || result.meta.fundamentals) &&
        <FundamentalsHealth health={fundamentalsHealth(result.meta.fundamentals ?? marketFundamentals(data, market), market)} />}
      {result.meta.market_params && <div className="overflow-x-auto"><table className="w-full text-left text-xs"><thead><tr className="border-b text-muted-foreground"><th className="p-2">市场</th><th className="p-2">市值下限</th><th className="p-2">成交额下限</th><th className="p-2">20 日中位数过滤</th></tr></thead><tbody>{Object.entries(result.meta.market_params).map(([market, params]) => <tr key={market} className="border-b"><td className="p-2">{market}</td><td className="whitespace-nowrap p-2">{fmtMv(params.min_market_val)} {market === 'US' ? 'USD' : 'HKD'}</td><td className="whitespace-nowrap p-2">{fmtMv(params.min_turnover)} {market === 'US' ? 'USD' : 'HKD'}</td><td className="p-2">{params.use_median_liquidity ? fmtMv(params.min_median_turnover_20d) : '未启用'}</td></tr>)}</tbody></table><p className="mt-2 text-xs text-muted-foreground">市场配置 {result.meta.policy_version}；港币门槛以固定 7.8 比例作规模对齐，属于初始参数，未声称已优化收益。</p></div>}
      <pre className="max-w-full overflow-x-auto rounded-md bg-muted p-3 text-xs">{JSON.stringify(result.meta.params, null, 2)}</pre>
      <p className="text-xs text-amber-700">{result.meta.risk}</p>
    </div>
  </details>
}

function FactorSummary({ data }: { data: ScreenerResults }) {
  const factor = data.factor_rank
  if (!factor) return <p className="text-xs text-muted-foreground">本期未提供因子计算记录。</p>
  if (!factor.scope && factor.reason) return <p className="text-xs text-amber-700">本期未执行因子排名：{factor.reason}</p>
  if (!factor.scope) return <p className="text-xs text-amber-700">本期为旧版因子结果，未记录评分范围与样本覆盖；历史评分仅供参考。</p>
  return <div className="space-y-1 text-xs leading-relaxed text-muted-foreground">
    <details>
    <summary className="cursor-pointer">
      因子范围：{factor.scope === 'US momentum_breakout' ? '美股动量突破' : factor.scope}
      {' · '}已评分 {factor.ranked} / {factor.candidates ?? '-'} 只
      {isFiniteNumber(factor.coverage) && `（${(factor.coverage * 100).toFixed(0)}%）`}
    </summary>
    <p className="mt-1">历史数据失败 {factor.failures} 只。评分是本轮候选中的相对排序，未评分不等于低分；历史相关性不代表未来收益。</p>
    </details>
    {factor.reason && <p className="text-amber-700">{factor.reason}</p>}
  </div>
}


const STRATEGY_NAMES: Record<string, string> = {
  low_vol_quality_trend: '低波趋势',
  momentum_breakout: '动量突破',
  oversold_watch: '超跌观察',
  value_dividend_hk: '港股高息',
  value_dividend_us: '美股高息',
}
const shortName = (s: StrategyResult) => STRATEGY_NAMES[s.meta.id] ?? s.meta.name
const countText = (s: StrategyResult) => s.meta.error ? '异常' : s.meta.execution_status === 'unavailable' ? '缺数据' : s.meta.hit_count
const panes = window.matchMedia('(min-width: 1150px)')
function usePanes() {
  const [wide, setWide] = useState(panes.matches)
  useEffect(() => {
    const update = () => setWide(panes.matches)
    panes.addEventListener('change', update)
    return () => panes.removeEventListener('change', update)
  }, [])
  return wide
}

function Coverage({ data, factor = true }: { data: ScreenerResults; factor?: boolean }) {
  return <section className="s-footer-notes" aria-label="数据来源">
    <h2>数据与口径</h2>
    <p>数据源　{data.data_source ?? '富途 OpenAPI 全市场快照'}。扫描时间与各股票的最近成交时间可能不同。</p>
    {factor && <FactorSummary data={data}/>}
    <p>价格、市值和成交额按原币展示，HKD 与 USD 不作换算。B 为十亿，M 为百万，T 为万亿。红涨绿跌，缺失值排序时放在最后。</p>
    <p>52 周位置从左到右表示区间低点到高点。20 日波动为年化值，120 日回撤为窗口内最大回撤。复权图价格可能与原始报价不同。</p>
  </section>
}

function ScanWarnings({ data }: { data: ScreenerResults }) {
  const scan = scanTimeInfo(data.generated_at)
  return <>
    {scan.stale && <p role="status" className="s-warning"><AlertTriangle/>扫描已超过 72 小时，当前展示为历史快照。</p>}
    {scan.future && <p role="status" className="s-warning"><AlertTriangle/>扫描时间晚于当前时间，请核对数据时间。</p>}
    {isFiniteNumber(data.data_quality?.coverage_pct) && data.data_quality.coverage_pct < 99.9 &&
      <p role="status" className="s-warning"><AlertTriangle/>行情覆盖 {data.data_quality.coverage_pct.toFixed(1)}%，部分请求未返回快照，本期命中范围受限。</p>}
    {(['HK','US'] as const).map(m => {
      const h = data.market_health?.[m]
      if (!h || h.status === 'current' || (h.status === 'retained' && h.included)) return null
      return <p key={m} role="status" className="s-warning">
        <strong>{m === 'HK' ? '港股' : '美股'}最近一次未能完成扫描。</strong>
        {h.included ? '当前展示上一次成功的名单。' : '本页不含该市场，空白不代表没有股票符合条件。'}
        {h.last_success && <>上次成功于 {scanTimeInfo(h.last_success).display}（香港时间）。</>}
        <Link to="/tracking">查看旧名单跟踪</Link>
      </p>
    })}
  </>
}

function fromLibrary() {
  try {
    if (!document.referrer) return null
    const previous = new URL(document.referrer)
    const here = new URL('./research-progress/', location.href)
    if (previous.origin !== here.origin || ![here.pathname, here.pathname + 'index.html'].includes(previous.pathname)) return null
    const saved = sessionStorage.getItem('desk.lastScreener.v1')
    return saved?.startsWith('/?') ? encodeView(decodeView(new URLSearchParams(saved.slice(2)))) : null
  } catch { return null }
}

export default function Screener() {
  const { data, error, loading, retry } = useScreenerResults()
  const { items } = useWatchlist()
  const [params, setParams] = useSearchParams()
  const location = useLocation()
  const navType = useNavigationType()
  const positions = useRef(new Map<string, { top: number; list: number }>())
  const [libraryState] = useState(() => params.size ? null : fromLibrary())
  // Immediate updates keep typing, export and the visible rows in sync. The URL restores deep links and history.
  const [view, setView] = useState(() => decodeView(libraryState ?? params))
  useLayoutEffect(() => {
    const restored = decodeView(params)
    setView(previous => encodeView(previous).toString() === encodeView(restored).toString() ? previous : restored)
  }, [params])
  const { q, market, strategy: strategyId, sort, dir, watch, scored, move, focus } = view
  const [sheet, setSheet] = useState<'filters' | 'saved' | 'rules' | 'preview' | null>(null)
  const wide = usePanes()
  const [preview, setPreview] = useState(true)
  const input = useRef<HTMLInputElement>(null)
  const list = useRef<HTMLDivElement>(null)
  const [resumed, setResumed] = useState('')
  // Switching via quick search pushes a new URL without unmounting the screener.
  // Restore prior history entries independently of updates to the current filters.
  useLayoutEffect(() => {
    const key = location.key
    let frame = 0
    const previous = positions.current.get(key)
    if (navType === 'PUSH' || (navType === 'POP' && previous)) {
      setResumed('')
      frame = requestAnimationFrame(() => {
        list.current?.querySelector('.s-scroll')?.scrollTo(0, previous?.list ?? 0)
        window.scrollTo(0, previous?.top ?? 0)
      })
    }
    return () => {
      cancelAnimationFrame(frame)
      const scroll = list.current?.querySelector('.s-scroll')
      positions.current.set(key, { top: window.scrollY, list: scroll?.scrollTop ?? 0 })
      if (positions.current.size > 32) positions.current.delete(positions.current.keys().next().value!)
    }
  }, [location.key, navType])
  const active = data?.strategies.filter(s => s.meta.status !== 'paused') ?? []
  const selected = strategyId ? active.find(s => s.meta.id === strategyId) : active[0]
  const actualView = { ...view, strategy: selected?.meta.id ?? strategyId }
  const onlyMarket = selected?.meta.markets.length === 1 ? selected.meta.markets[0] : null
  const incompatible = !!onlyMarket && market !== 'ALL' && market !== onlyMarket
  const canScore = !!selected?.hits.some(h => (market === 'ALL' || h.code.startsWith(market + '.')) && isFiniteNumber(h.factor_score))
  const canShow = selected && !selected.meta.error && selected.meta.execution_status !== 'unavailable'
  const watchlist = useMemo(() => new Set(items.map(item => item.code)), [items])
  const candidates = useMemo(() => {
    if (!selected || !canShow) return []
    return filterAndSortHits(selected.hits, q, market, sort, dir)
  }, [selected, canShow, q, market, sort, dir])
  const raw = useMemo(() => candidates.filter(hit =>
    (!watch || watchlist.has(hit.code)) && (!scored || isFiniteNumber(hit.factor_score)) && matchesRanges(hit, view.ranges)),
  [candidates, watchlist, watch, scored, view.ranges])
  const hits = useMemo(() => move === 'all' ? raw : raw.filter(h => moveOf(h) === move), [move, raw])
  const counts = (['up','flat','down'] as const).map(type => ({ type, count: raw.filter(h => moveOf(h) === type).length }))
  const inspected = hits.find(h => h.code === (resumed || focus)) ?? hits[0]
  const filtered = Boolean(q || market !== 'ALL' || sort !== 'strategy' || watch || scored || move !== 'all' || view.ranges.length)
  const extra = Number(watch) + Number(scored) + Number(move !== 'all') + view.ranges.length
  const tracking = new URLSearchParams()
  if (selected) tracking.set('strategy', selected.meta.id)
  if (onlyMarket) tracking.set('market', onlyMarket)
  else if (market !== 'ALL') tracking.set('market', market)
  const scan = data && scanTimeInfo(data.generated_at)
  const incomplete = (['HK','US'] as const).filter(m => data?.market_health?.[m] && !data.market_health[m].included)
  const retained = (['HK','US'] as const).filter(m => data?.market_health?.[m]?.status === 'retained')
  const sectorCounts = hits.reduce((acc, h) => acc.set(h.sector || '未分类', 1 + (acc.get(h.sector || '未分类') ?? 0)), new Map<string, number>())
  const close = () => setSheet(null)

  useEffect(() => {
    if (libraryState?.size) setParams(libraryState, { replace: true, preventScrollReset: true })
  }, [libraryState])
  useEffect(() => {
    const find = (event: KeyboardEvent) => {
      if (event.isComposing || event.ctrlKey || event.metaKey || event.altKey || event.key !== '/' || document.querySelector('dialog[open]')) return
      if ((event.target as HTMLElement)?.closest('input,textarea,select,[contenteditable]')) return
      event.preventDefault()
      input.current?.focus()
      input.current?.select()
    }
    window.addEventListener('keydown', find)
    return () => window.removeEventListener('keydown', find)
  }, [])
  useLayoutEffect(() => {
    if (wide && sheet === 'preview') close()
  }, [wide, sheet])
  useEffect(() => {
    if (!data || !selected) return
    const tab = document.querySelector<HTMLElement>('.s-strategy-tabs [data-state=active]')
    if (tab?.parentElement) {
      const wrap = tab.parentElement
      const left = tab.offsetLeft - wrap.offsetLeft
      if (left < wrap.scrollLeft || left + tab.offsetWidth > wrap.offsetWidth + wrap.scrollLeft)
        wrap.scrollLeft = left - 6
    }
  }, [data, selected])

  const update = (change: Partial<ScreenView>, resetList = true) => {
    if (resetList) {
      list.current?.querySelector('.s-scroll')?.scrollTo(0, 0)
      setResumed('')
    }
    const next = { ...view, ...(resetList ? { focus: '' } : {}), ...change }
    setView(next)
    setParams(encodeView(next), { replace: true, preventScrollReset: true })
  }
  const reset = () => update({ ...DEFAULT_VIEW, strategy: strategyId, view: view.view })
  const switchStrategy = (strategy: string) => {
    const target = active.find(s => s.meta.id === strategy)
    const pickMarket = market !== 'ALL' && target?.meta.markets.length === 1 && !target.meta.markets.includes(market)
      ? 'ALL' : market
    const keepsScore = target?.hits.some(h => (pickMarket === 'ALL' || h.code.startsWith(pickMarket + '.')) && isFiniteNumber(h.factor_score))
    update({ strategy, market: pickMarket, ...(!keepsScore && { scored: false }), ...(sort === 'factor_score' && !keepsScore && { sort: 'strategy', dir: 'desc' }) })
  }
  const sortBy = (key: SortKey) => update({ sort: key, dir: key === sort && dir === 'desc' ? 'asc' : 'desc' })
  const choose = (hit: ScreenHit) => {
    setResumed('')
    update({ focus: hit.code }, false)
    if (wide) setPreview(true)
    else setSheet('preview')
    const row = Array.from(list.current?.querySelectorAll<HTMLElement>('tr[data-hit-code]') ?? []).find(row => row.dataset.hitCode === hit.code)
    const scroll = row?.closest<HTMLElement>('.s-scroll')
    if (wide && row && scroll) {
      const rect = row.getBoundingClientRect()
      const viewport = scroll.getBoundingClientRect()
      if (rect.top < viewport.top + 40 || rect.bottom > viewport.bottom) scroll.scrollTop += rect.top - viewport.top - 42
    }
  }
  const apply = (next: ScreenView) => update(next)
  const exportCsv = () => {
    if (!selected || !data || hits.length === 0) return
    const blob = new Blob([hitsToCsv(hits, selected.meta.name, data.generated_at)], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = `screener-${selected.meta.id.replace(/[^a-z0-9_-]/gi, '_')}-${market.toLowerCase()}.csv`
    document.body.appendChild(anchor)
    anchor.click()
    anchor.remove()
    window.setTimeout(() => URL.revokeObjectURL(url), 1_000)
  }
  const togglePreview = (open: boolean) => {
    setPreview(open)
    requestAnimationFrame(() => document.querySelector<HTMLButtonElement>('[data-preview-toggle]')?.focus({ preventScroll: true }))
  }
  const showPanel = wide && preview && !!inspected
  const panel = inspected && <Preview hits={hits} selected={inspected} view={actualView} choose={choose} mobile={!wide} close={() => togglePreview(false)}/>

  return <AppShell title="港美股选股台" evidence={tracking}>
    <div className="screen">
      <div className="s-scanline">
        <div className="s-scan-label">
          <h2>本期扫描</h2>
          {data && <span>{incomplete.length === 2 ? '市场待核对' : incomplete.includes('HK') ? '仅美股' : incomplete.includes('US') ? '仅港股' : '全市场'} <b>{data.universe_total.toLocaleString()}</b>　基础过滤后 <b>{data.universe_after_filter.toLocaleString()}</b></span>}
        </div>
        <div className="s-scan-date">
          {scan && <span title="扫描时间与实际成交时间可能不同">
            {retained.length > 0 && <span className="s-retained">{retained.length === 1 && (retained[0] === 'HK' ? '港股' : '美股')}沿用上期</span>}
            <span className="s-scan-text">扫描于 </span>{scan.display} {scan.ageHours === null ? '时区待核对' : 'HKT'}
          </span>}
          <button type="button" className="desk-icon" disabled={loading} aria-label="重新读取选股数据" title="重新读取选股数据" onClick={retry}>
            {loading ? <Loader2 className="animate-spin"/> : <RefreshCw/>}
          </button>
        </div>
      </div>
      {error && <div role="alert" className="s-load-error">
        <p>选股数据加载失败　{error}</p>
        {data && <p>当前保留上一次成功读取的结果。</p>}
        <button type="button" className="s-btn" disabled={loading} onClick={retry}><RefreshCw/>重试</button>
      </div>}
      {loading && !data && <div role="status" className="s-empty"><Loader2 className="animate-spin"/>正在读取选股数据</div>}

      {data && <>
        <ScanWarnings data={data}/>
        {active.length === 0 ? <p className="s-empty">本期没有启用或观察中的策略。</p> :
          <Tabs value={selected?.meta.id ?? ''} onValueChange={switchStrategy} className="s-panel">
            <div className="s-strategy-line">
              <TabsList aria-label="选股策略" className="s-strategy-tabs">
                {active.map(strategy => <TabsTrigger key={strategy.meta.id} value={strategy.meta.id}
                  title={strategy.meta.name} aria-label={strategy.meta.name + ' · ' + countText(strategy)}>
                  {shortName(strategy)}<span>{countText(strategy)}</span>
                </TabsTrigger>)}
              </TabsList>
              <div className="s-all-strategies">
                <span>{selected ? shortName(selected) : '选择策略'}<ChevronDown size={15}/></span>
                <select aria-label="切换选股策略" value={selected?.meta.id ?? ''} onChange={e => switchStrategy(e.target.value)}>
                  {!selected && <option value="">选择策略</option>}
                  {active.map(s => <option value={s.meta.id} key={s.meta.id}>{s.meta.name} ({countText(s)})</option>)}
                </select>
              </div>
              {selected && <div className="s-strategy-actions">
                <button type="button" onClick={() => setSheet('rules')}><CircleHelp/>筛选依据</button>
                <Link to={'/tracking?' + tracking.toString()}>追踪表现<ArrowUpRight/></Link>
              </div>}
            </div>
            {!selected && <div role="status" className="s-empty"><p>最新扫描暂无此策略的结果（{strategyId}）。</p>
              <button type="button" className="s-btn" onClick={() => update(DEFAULT_VIEW)}>返回默认策略</button></div>}
            {selected && <TabsContent className="s-current" value={selected.meta.id}>
              <div className="s-context">
                <span className={'s-strategy-state ' + selected.meta.status}>{STATUS_STYLE[selected.meta.status].label}</span>
                {canShow && <span><b>{selected.meta.hit_count}</b> 只命中
                  {(selected.meta.truncated || selected.meta.hit_count > selected.hits.length) && <> · 仅载入 <b>{selected.hits.length}</b> 只</>}</span>}
                {!!selected.meta.unavailable_count && canShow &&
                  <button type="button" className="s-exclusions" title="查看数据覆盖说明" onClick={() => setSheet('rules')}>
                    <Info/> <span className="s-unavailable-text">{selected.meta.unavailable_count.toLocaleString()} 只缺少必要字段</span><span>，未参与筛选</span>
                  </button>}
                {selected.meta.id === 'momentum_breakout' && <span className="s-factor-count">已评分 {selected.hits.filter(h => isFiniteNumber(h.factor_score)).length} 只</span>}
              </div>
              <div className={'s-work' + (showPanel ? ' is-split' : '')}>
                <div className="s-results" ref={list}>
                  <div className="s-tools">
                    <div className="s-search">
                      <Search aria-hidden="true"/>
                      <input aria-label="搜索代码或名称" ref={input} placeholder="代码或名称" maxLength={80} value={q} autoComplete="off" onChange={e => update({ q: e.target.value })} />
                      {q ? <button type="button" aria-label="清空搜索" onClick={() => { update({ q: '' }); input.current?.focus() }}><X/></button> : <kbd>/</kbd>}
                    </div>
                    <div className="s-segments s-market" role="group" aria-label="市场筛选">
                      {([['ALL','全部'],['HK','港股'],['US','美股']] as const).map(([value,label]) =>
                        <button type="button" key={value} aria-pressed={market === value && !incompatible}
                          disabled={!!onlyMarket && value !== 'ALL' && value !== onlyMarket}
                          title={onlyMarket && value !== 'ALL' && value !== onlyMarket ? '当前策略不覆盖' + label : undefined}
                          onClick={() => update({ market: value })}>{label}</button>)}
                    </div>
                    <div className="s-tool-buttons">
                      <button type="button" className={'s-btn' + (extra ? ' applied' : '')} onClick={() => setSheet('filters')} title="筛选条件" aria-label="筛选条件">
                        <SlidersHorizontal/><span>筛选</span>{extra > 0 && <em>{extra}</em>}
                      </button>
                      <button type="button" className="s-btn" onClick={() => setSheet('saved')} aria-label="我的筛选" title="保存、恢复或分享筛选"><Bookmark/><span>我的筛选</span></button>
                      <button type="button" className="s-btn" onClick={exportCsv} disabled={!hits.length} aria-label="导出当前结果 CSV" title="导出当前结果 CSV"><Download/></button>
                      {wide && !preview && <button type="button" className="s-btn" disabled={!hits.length} data-preview-toggle onClick={() => togglePreview(true)} aria-label="展开预览" title="展开预览"><PanelRightOpen/></button>}
                    </div>
                  </div>
                  <div className="s-list-controls">
                  <div className="s-subtools">
                    <div className="s-view-switch" role="group" aria-label="切换表格视图">
                      {(Object.keys(VIEWS) as ColumnView[]).map(key => <button type="button" key={key} aria-pressed={view.view === key}
                        onClick={() => update({ view: key }, false)}>{VIEWS[key]}</button>)}
                    </div>
                    <div className="s-sort">
                      <select aria-label="排序字段" value={sort} onChange={e => update({ sort: e.target.value as SortKey, dir: 'desc' })}>
                        {(Object.keys(SORT_LABELS) as SortKey[]).map(key => <option value={key} key={key} disabled={key === 'factor_score' && !canScore}>{SORT_LABELS[key]}</option>)}
                      </select>
                      <button type="button" disabled={sort === 'strategy'} onClick={() => update({ dir: dir === 'desc' ? 'asc' : 'desc' })}
                        aria-label={dir === 'desc' ? '当前降序，切换升序' : '当前升序，切换降序'} title={dir === 'desc' ? '降序，点击切换' : '升序，点击切换'}>
                        {dir === 'desc' ? <ArrowDownWideNarrow/> : <ArrowUpNarrowWide/>}
                      </button>
                    </div>
                  </div>
                  {canShow && <div className="s-breadth">
                    <div className="s-total" aria-live="polite">显示 <b>{hits.length}</b> / {selected.hits.length} 只</div>
                    {!!raw.length && <div className="s-direction" role="group" aria-label="按涨跌筛选">
                      <span className="s-distribution" aria-hidden="true">{counts.map(c => <i key={c.type} className={c.type} style={{ flex: c.count }}/>)}</span>
                      {counts.map(c => <button key={c.type} type="button" aria-label={MOVES[c.type] + ' ' + c.count + ' 只'} aria-pressed={move === c.type}
                        className={c.type} onClick={() => update({ move: c.type === move ? 'all' : c.type })}>
                        {c.type === move && <Check size={12}/>}{c.type === 'flat' ? '平' : MOVES[c.type].slice(-1)} {c.count}
                      </button>)}
                    </div>}
                    {filtered && <button type="button" className="s-reset" aria-label="清除筛选" onClick={reset}>清除筛选</button>}
                  </div>}
                  </div>
                  {(watch || scored || view.ranges.length > 0) && <div className="s-chips">
                    {view.ranges.map(range => <button type="button" key={range.metric} aria-label={'移除' + formatRange(range)}
                      onClick={() => update({ ranges: view.ranges.filter(r => r !== range) })}>{formatRange(range)}<X/></button>)}
                    {watch && <button type="button" onClick={() => update({ watch: false })}>仅自选<X/></button>}
                    {scored && <button type="button" onClick={() => update({ scored: false })}>有因子评分<X/></button>}
                  </div>}
                  {selected.meta.error ? <p role="alert" className="s-empty">本期策略执行失败　{selected.meta.error}</p>
                    : incompatible ? <div className="s-empty" role="status">
                      <p>这条策略仅覆盖{onlyMarket === 'US' ? '美股' : '港股'}，链接中的市场条件不适用。</p>
                      <button type="button" className="s-btn" onClick={() => update({ market: 'ALL' })}>使用策略覆盖的市场</button>
                    </div>
                    : selected.meta.execution_status === 'unavailable' ? <p role="status" className="s-empty">{selected.meta.data_note ?? '本期数据缺少策略所需字段，暂时无法执行筛选。'}</p>
                      : inspected ? <ResultRows hits={hits} selected={inspected} view={actualView} factor={selected.meta.id === 'momentum_breakout' || sort === 'factor_score'}
                        sort={sortBy} choose={choose} resume={setResumed}/>
                        : <div className="s-empty"><Search/><p>{scored && !canScore ? '当前策略和市场没有可用的因子评分。' : selected.hits.length > 0 ? '没有符合当前条件的标的。' : '本期策略没有命中标的。'}</p>
                          {filtered && <button type="button" className="s-btn" onClick={reset}>显示全部结果</button>}</div>}
                </div>
                {showPanel && <aside aria-label="股票预览" className="s-preview" onKeyDown={event => {
                  if (event.key !== 'Escape') return
                  event.preventDefault()
                  list.current?.querySelector<HTMLButtonElement>('tr[data-current=true] .s-next')?.focus()
                }}>{panel}</aside>}
              </div>
              <div className="s-footnote">
                <p>{selected.meta.risk}</p>
                {selected.meta.id.startsWith('value_dividend') && selected.meta.cloud_note && <p>{dataNote(selected)}</p>}
                {hits.some(h => h.sector && h.sector !== '未分类') && <details><summary>行业分布</summary><div className="mt-2 flex flex-wrap gap-3">
                  {[...sectorCounts.entries()].sort((a,b) => b[1] - a[1]).map(([sector, count]) => <span key={sector}>{sector} {count} / {hits.length}（{(count / hits.length * 100).toFixed(0)}%）</span>)}
                </div></details>}
              </div>
            </TabsContent>}
          </Tabs>}
        <div className="s-notebook">
          <section className="s-rules">
            <div className="s-rules-title"><h2>策略与参数</h2><Link to="/guide">策略指南<ArrowUpRight size={14}/></Link></div>
            {data.strategies.map(s => <StrategyDetails key={s.meta.id} result={s} data={data}/>)}
          </section>
          <Coverage data={data}/>
        </div>
        {sheet === 'rules' && selected && <DeskDialog title="筛选依据" onClose={close} className="s-rule-sheet">
          <div className="s-rule-body"><h3>{selected.meta.name}</h3>
            <p>{selected.meta.principle}</p>
            {selected.meta.cloud_note && <p>{dataNote(selected)}</p>}
            {selected.meta.unavailable_count != null && <p>有 {selected.meta.unavailable_count.toLocaleString()} 只标的因字段缺失未参与本次筛选。</p>}
            <h3>风险与限制</h3><p>{selected.meta.risk}</p>
            <Coverage data={data} factor={canScore || (selected.meta.id === 'momentum_breakout' && market !== 'HK')}/>
            <Link to={'/tracking?' + tracking.toString()}>查看这条策略的追踪记录 <ArrowUpRight size={14}/></Link>
          </div>
        </DeskDialog>}
        {sheet === 'filters' && <FilterSheet candidates={candidates} watchlist={watchlist} canScore={canScore} view={actualView} apply={apply} close={close}/>}
        {sheet === 'saved' && <SavedViews view={actualView} apply={apply} close={close} strategies={active}/>}
        {sheet === 'preview' && !wide && <DeskDialog title="股票预览" onClose={close} className="s-mobile-preview">
          {panel || <p className="s-empty">当前条件下没有可预览的标的。</p>}
        </DeskDialog>}
      </>}
    </div>
  </AppShell>
}
