import type { Evaluation, TrackingData } from '@/types/tracking'
import { startTransition, useOptimistic, useMemo, useRef, useState } from 'react'
import { dividendMarket, evidenceChoice } from '@/lib/deskNav'
import { Link, useSearchParams, useLocation } from 'react-router'
import './EvidenceDesk.css'
import { ArrowRight, ArrowUpRight, ArrowDown, ScanLine, ChevronDown, ChevronRight, RefreshCw } from 'lucide-react'
import AppShell from '@/components/AppShell'
import { Button } from '@/components/ui/button'
import { hasNweSuspension, NWE_SUSPENSION } from '@/lib/trackingAudit'
import { useTracking } from '@/hooks/useTracking'
import { cashComparison, groupAttribution, explainOversoldGroups, type Contribution } from '@/lib/attribution'
import { formatNumber, scanTimeInfo } from '@/lib/screener'
import { validationGroups, type ValidationGroup } from '@/lib/validation'

const percent = (value: number | null | undefined) => value == null ? '-' : `${value > 0 ? '+' : ''}${formatNumber(value)}%`
const dateLabel = (value?: number) => value ? `${String(value).slice(0, 4)}-${String(value).slice(4, 6)}-${String(value).slice(6, 8)}` : '-'
const points = (value: number | null) => value === null ? '—' : `${value >= 0.005 ? '+' : ''}${(Math.abs(value) < 0.005 ? 0 : value).toFixed(2)} pp`
const groupNames = { added: '拉入', dropped: '挤出', overlap: '共同持有' }
const scrollRegion = 'overflow-x-auto focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring'

function ContributionTable({ title, items }: { title: string; items: Contribution[] }) {
  return <div className="min-w-0 space-y-2">
    <h4 className="text-sm font-semibold">{title}</h4>
    {items.length === 0 ? <p className="text-xs text-muted-foreground">本组暂无记录。</p> :
      <div className={scrollRegion} tabIndex={0} role="region" aria-label={title}>
        <table className="w-full text-left text-xs tnum">
          <thead><tr className="border-b text-muted-foreground">
            <th scope="col" className="px-1 py-2 font-medium sm:px-2">开仓日</th>
            <th scope="col" className="px-1 py-2 font-medium sm:px-2">代码 / 归因</th>
            <th scope="col" className="px-1 py-2 text-right font-medium sm:px-2">单股净收益</th>
            <th scope="col" className="px-1 py-2 text-right font-medium sm:px-2">当期贡献</th>
          </tr></thead>
          <tbody>{items.map(item => <tr key={`${item.entryDate}-${item.code}`} className="border-b last:border-0">
            <td className="whitespace-nowrap px-1 py-2 sm:px-2">{dateLabel(item.entryDate)}</td>
            <td className="px-1 py-2 sm:px-2"><span className="font-medium">{item.code}</span><span className="block text-muted-foreground">{groupNames[item.group]}</span></td>
            <td className="whitespace-nowrap px-1 py-2 text-right sm:px-2">{percent(item.netPct)}</td>
            <td className="whitespace-nowrap px-1 py-2 text-right font-semibold sm:px-2">{points(item.contributionPp)}</td>
          </tr>)}</tbody>
        </table>
      </div>}
  </div>
}

const PAGE_SIZE = 30

function BasketLinks({ row, securities }: { row: Evaluation; securities: TrackingData['securities'] }) {
  const location = useLocation()
  const [open, setOpen] = useState(false)
  return <details onToggle={event => setOpen(event.currentTarget.open)}>
    <summary className="cursor-pointer whitespace-nowrap text-primary">查看股票 / K线</summary>
    {open && <div className="space-y-3 py-3">
      {(['selected', 'original'] as const).map(mode => {
        const basket = row.baskets[mode]
        if (!basket) return null
        const period = [row.snapshot_id, row.strategy_id, row.horizon, mode].join(':')
        return <div key={mode}>
          <p className="mb-1 font-medium">{mode === 'selected' ? '最终排序' : '原排序'}</p>
          <ul className="space-y-2">{basket.holdings.map(h => <li key={h.code}>
            <Link className="block text-primary underline underline-offset-2"
              state={{ from: location.pathname + location.search }}
              to={'/stock/' + encodeURIComponent(h.code) + '?period=' + encodeURIComponent(period)}>
              {securities[h.code]?.name ?? h.code} · {h.code}
            </Link>
            <span className="text-muted-foreground tnum">
              {h.return_pct == null ? '收益待定' : percent(h.return_pct)}
              {h.entry_conflict && ' · 买入价待核对'}
              {h.price_evidence?.symbol==='US.HZN' && ' · 更名为 HZN，含分红调整'}
            </span>
          </li>)}</ul>
        </div>
      })}
    </div>}
  </details>
}

function ResultTable({ rows, data, archives }: {
  rows: Evaluation[]; data: TrackingData; archives: Map<string, TrackingData['archives'][number]>
}) {
  // HashRouter commits the URL in a transition. Reflect native controls on the input event.
  const [stored, setParams] = useSearchParams()
  const [params, reflect] = useOptimistic(stored)
  const page = Math.max(1, Math.trunc(Number(params.get('page'))) || 1)
  const startRef = useRef<HTMLHeadingElement>(null)
  const tableRef = useRef<HTMLDivElement>(null)
  const total = Math.ceil(rows.length / PAGE_SIZE)
  const current = Math.min(page, total)
  const start = (current - 1) * PAGE_SIZE
  // Only paginate the visible rows. All comparisons above still use the full data set.
  const visible = rows.slice(Math.max(0, rows.length - start - PAGE_SIZE), rows.length - start).reverse()
  const changePage = (value: number) => {
    const next = new URLSearchParams(params)
    next.set('page', String(value))
    startTransition(() => { reflect(next); setParams(next, { replace: true }) })
    if (tableRef.current) tableRef.current.scrollLeft = 0
    startRef.current?.focus({preventScroll: true})
    startRef.current?.scrollIntoView({block:'start'})
  }
  const controls = (where:string) => total > 1 && <nav aria-label={'逐期结果' + where + '分页'}
    className="flex flex-wrap items-center gap-2 text-xs">
    <Button type="button" variant="outline" size="sm" disabled={current<=1} onClick={() => changePage(current - 1)}>上一页</Button>
    <select aria-label={where+'页码'} className="h-9 rounded-md border bg-background px-2 tnum"
      value={current} onChange={event => changePage(Number(event.target.value))}>
      {Array.from({length:total}, (_,i) => <option key={i+1} value={i+1}>第 {i+1} / {total} 页</option>)}
    </select>
    <Button type="button" variant="outline" size="sm" disabled={current>=total} onClick={() => changePage(current + 1)}>下一页</Button>
  </nav>
  return <section className="ev-paper ev-periods space-y-3" aria-labelledby="tracking-periods">
    <h2 ref={startRef} id="tracking-periods" tabIndex={-1} className="scroll-mt-32 text-sm font-semibold">逐期结果</h2>
    {!rows.length ? <p className="py-6 text-sm text-muted-foreground">当前市场和策略暂无记录。</p> : <>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p aria-live="polite" className="text-xs text-muted-foreground tnum">第 {start + 1}–{start + visible.length} 条，共 {rows.length} 条 · 最近在前</p>
        {controls('上方')}
      </div>
      <p className="text-xs leading-5 text-muted-foreground">明细保留每份名单，同一开盘可能有多条。上方统计按策略版本和开盘日去重，使用全部页的记录。</p>
      <div ref={tableRef} className={scrollRegion} tabIndex={0} role="region" aria-label="逐期名单与股票">
        <table className="w-full text-left text-xs"><thead className="border-b text-muted-foreground"><tr>
          {['冻结时间', '策略', '状态', '最终排序', '原排序', '指数', '股票 / K线'].map(label =>
            <th key={label} scope="col" className="whitespace-nowrap p-2 font-normal">{label}</th>)}
        </tr></thead>
        <tbody>{visible.map(row => {
          const archive = archives.get(row.snapshot_id)
          const selected = row.baskets.selected
          const status = !row.prospective ? '历史导入' : !row.exit_date ? '未到期' :
            !selected.complete || !row.baskets.original?.complete ? '缺价格' : row.benchmark_pct == null ? '基准缺价' : '已到期'
          return <tr key={row.snapshot_id + '-' + row.strategy_id} className="border-b align-top">
            <td className="whitespace-nowrap p-2">{archive ? scanTimeInfo(archive.frozen_at).display : '-'}</td>
            <td className="min-w-28 p-2">{row.strategy_name}</td>
            <td className="whitespace-nowrap p-2">{status}<span className="block text-[10px] text-muted-foreground">
              {status === '未到期' ? '预计 ' + dateLabel(row.scheduled_exit_date) : '价格 ' + selected.known_count + '/' + selected.count}
            </span></td>
            <td className="p-2 tnum">{percent(selected.return_pct)}</td>
            <td className="p-2 tnum">{percent(row.baskets.original?.return_pct)}</td>
            <td className="p-2 tnum">{percent(row.benchmark_pct)}</td>
            <td className="min-w-48 p-2"><BasketLinks row={row} securities={data.securities}/></td>
          </tr>
        })}</tbody></table>
      </div>
      {controls('下方')}
    </>}
  </section>
}

const marketName = (id: string) => id === 'HK' ? '港股' : '美股'
const movement = (n: number | null) => n == null || !Number.isFinite(n) || Math.abs(n) < .005 ? '' : n > 0 ? 'ev-gain' : 'ev-loss'
const matchesStrategy = (id: string, filter: string) => filter === 'ALL' || id === filter

function PairedResults({ rows, names, dates, market, horizon, groups }: {
  groups: ValidationGroup[]
  rows: TrackingData['summary']; names: Map<string, string>; dates: Map<string, string>; market: string; horizon: number
}) {
  const [stored, setParams] = useSearchParams()
  const [params, reflect] = useOptimistic(stored)
  const readyOnly = params.get('paired') === '1'
  const full = params.get('versions') === 'all'
  const setView = (ready: boolean, expanded: boolean) => {
    const next = new URLSearchParams(params)
    if (ready) next.set('paired','1')
    else next.delete('paired')
    if (expanded) next.set('versions','all')
    else next.delete('versions')
    startTransition(() => { reflect(next); setParams(next, { replace: true }) })
  }
  const ready = rows.filter(row => row.matured_pairs > 0)
  const filtered = readyOnly ? ready : rows
  // Order by release date, never by the return. Keep the newest complete pair in sight.
  const first = new Set<string>()
  const complete = new Set<string>()
  const recent = filtered.filter(row => {
    const id = row.strategy_id
    const keep = !first.has(id) || (!complete.has(id) && row.matured_pairs > 0)
    first.add(id)
    if (row.matured_pairs > 0) complete.add(id)
    return keep
  })
  const visible = full || readyOnly ? filtered : recent
  const heading = useRef<HTMLHeadingElement>(null)
  return <section className="ev-paper ev-paired" aria-label="前瞻配对统计">
    <div className="ev-heading">
      <div>
        <h2 ref={heading} tabIndex={-1}>前瞻配对统计</h2>
        <p>{marketName(market)} · {horizon} 日 · 各版本平均单期净收益</p>
      </div>
      {rows.length > 0 && <label className="ev-ready">
        <input type="checkbox" checked={readyOnly} onChange={e => { setView(e.target.checked, false) }} />
        仅看已有完整配对 <span>{ready.length} 条</span>
      </label>}
    </div>
    {!visible.length ? <p className="ev-empty" role="status">{readyOnly ? '尚无完整配对。取消勾选可查看待核对的版本。' : '暂无前瞻样本。历史导入不参与此统计。'}</p> :
      <div className="ev-scroll" tabIndex={0} role="region" aria-label="各策略版本的前瞻配对结果">
        <table className="ev-table">
          <thead><tr>
            {['策略 / 版本', '完整 / 总期数', '最终排序', '原排序', '同期指数', '重排差值'].map(label => <th scope="col" key={label}>{label}</th>)}
            <th scope="col" aria-label="操作" />
          </tr></thead>
          <tbody>{visible.map(row => {
            const id = row.strategy_id
            const version = row.strategy_version
            const name = names.get(id) ?? id
            const detail = '/validation?' + new URLSearchParams({ market, horizon: String(horizon), strategy: id, version })
            const day = dates.get(version)
            const bucket = groups.find(g => g.version === version && g.strategy === id)
            const pending = bucket?.periods.find(period => period.state === 'pending')
            return <tr key={id + version}>
              <th scope="row">
                <Link to={detail} title={name + ' · ' + version}>
                  <span>{name.split(' · ')[0]}<ChevronRight size={14} /></span>
                  <small>{day && <time>{day} 起</time>} <span title={version}>{version.slice(0, 8)}</span></small>
                </Link>
              </th>
              <td><span className="ev-count" title="完整配对 / 总期数">{row.matured_pairs} <span>/ {row.cohorts}</span></span>
                {row.cohorts > 0 && <span className="ev-track" aria-hidden="true"><i style={{width: 100 * row.matured_pairs / row.cohorts + '%'}} /></span>}
              </td>
              {row.matured_pairs === 0 && bucket && (pending || bucket.all.missing > 0)
                ? <td colSpan={4} className="ev-pending">
                    {bucket.all.missing > 0 && <span>{bucket.all.missing} 期缺价　</span>}
                    {pending && <span>{bucket.all.pending} 期未到期 · 预计最早 {dateLabel(pending.exit)} 退出</span>}
                  </td>
                : <><td data-label="最终排序" className={movement(row.mean_selected_pct)}>{row.mean_selected_pct == null ? '待定' : percent(row.mean_selected_pct)}</td>
              <td data-label="原排序">{percent(row.mean_original_pct)}</td>
              <td data-label="同期指数">{percent(row.mean_benchmark_pct)}</td>
              <td data-label="重排差值" className={movement(row.mean_delta_pp)}>{row.mean_delta_pp == null ? '—' : formatNumber(row.mean_delta_pp) + ' pp'}</td></>}
              <td><Link to={detail} aria-label={`验证 ${name} 版本 ${version.slice(0, 10)}`}>看验证 <ArrowUpRight size={14}/></Link></td>
            </tr>
          })}</tbody>
        </table>
      </div>}
    <div className="ev-summary-footer">
      <span role="status">{filtered.length > 0 && `显示 ${visible.length} / ${filtered.length} 条　`}{!full && !readyOnly && filtered.length > recent.length && '各策略取最新版本及最近已有配对的版本。' }重排差值以百分点计。</span>
      {!readyOnly && filtered.length > recent.length && <button type="button" className="ev-text" aria-expanded={full} onClick={() => {
        if (full) heading.current?.scrollIntoView({ block: 'start' })
        setView(false,!full)
      }}>{full ? '收起' : '展开全部版本'}<ChevronDown size={14} /></button>}
    </div>
  </section>
}

export default function Tracking() {
  const { data, error, loading, retry } = useTracking()
  const location = useLocation()
  const [stored, setParams] = useSearchParams()
  const [params, reflect] = useOptimistic(stored)
  const strategy = params.get('strategy') || 'ALL'
  const requestedMarket = params.get('market')
  const market = requestedMarket === 'HK' || (!requestedMarket && strategy === 'value_dividend_hk') ? 'HK' : 'US'
  const requiredMarket = dividendMarket(strategy)
  const wrongMarket = requiredMarket && requiredMarket !== market
  const requestedHorizon = params.get('horizon')
  const horizon = requestedHorizon === '5' ? 5 : requestedHorizon === '60' ? 60 : 20
  const invalidParams = (requestedMarket && !['HK','US'].includes(requestedMarket)) ||
    (requestedHorizon && !['5','20','60'].includes(requestedHorizon))
  const version = params.get('version') || ''
  const change = (patch: Record<string, string>) => {
    const next = new URLSearchParams({ market, horizon: String(horizon), strategy, ...evidenceChoice(strategy, patch) })
    if (next.get('strategy') === 'ALL') next.delete('strategy')
    if (!next.get('version')) next.delete('version')
    startTransition(() => { reflect(next); setParams(next, { replace: true }) })
  }
  const evidence = new URLSearchParams({ market, horizon: String(horizon) })
  if (strategy !== 'ALL') evidence.set('strategy', strategy)
  if (version) evidence.set('version', version)
  const groups = useMemo(() => data ? validationGroups(data).groups : [], [data])
  const visibleGroups = useMemo(() => groups.filter(g => g.market === market && g.horizon === horizon &&
    matchesStrategy(g.strategy, strategy) && (!version || g.version === version)), [groups, market, horizon, strategy, version])
  const review = useMemo(() => strategy === 'ALL' || strategy === 'oversold_watch'
    ? explainOversoldGroups(visibleGroups, market, horizon) : null, [visibleGroups, market, horizon, strategy])
  const exceptions = useMemo(() => data ? visibleGroups.flatMap(g => g.periods.flatMap(p =>
    (['selected', 'original'] as const).flatMap(mode => {
      const alt = cashComparison(p.row.baskets[mode], p.row.entry_date, p.row.exit_date, data.protocol.cost_bps_per_side)
      return alt ? [{ ...alt, key: p.row.snapshot_id + g.strategy + mode, name: g.name, mode, exit: p.exit }] : []
    }))) : [], [data, visibleGroups])
  const archives = useMemo(() => new Map(data?.archives.map(record => [record.id, record]) ?? []), [data])
  const datedVersions = new Map<string, string>()
  for (const archive of data?.archives ?? []) {
    const day = scanTimeInfo(archive.frozen_at).display.split(' ')[0]
    if (day < (datedVersions.get(archive.strategy_version) ?? 'z')) datedVersions.set(archive.strategy_version, day)
  }
  const baseRows = data?.evaluations.filter(row => row.market === market && row.horizon === horizon &&
    matchesStrategy(row.strategy_id, strategy)) ?? []
  const rows = !version ? baseRows : baseRows.filter(row => row.strategy_version === version)
  const newestFirst = (a: string, b: string) => (datedVersions.get(b) ?? '').localeCompare(datedVersions.get(a) ?? '')
  const versions = [...new Set(baseRows.map(row => row.strategy_version))].sort(newestFirst)
  const summary = data?.summary.filter(row => row.market === market && row.horizon === horizon &&
    matchesStrategy(row.strategy_id, strategy) && (!version || row.strategy_version === version))
    .sort((a,b) => newestFirst(a.strategy_version, b.strategy_version)) ?? []
  const names = new Map(data?.evaluations.map(row => [row.strategy_id, row.strategy_name]) ?? [])
  const otherMarket = market === 'US' ? 'HK' : 'US'
  const inOtherMarket = data?.evaluations.some(row => row.market === otherMarket && row.horizon === horizon &&
    matchesStrategy(row.strategy_id, strategy) && (!version || row.strategy_version === version))
  const attribution = useMemo(() => visibleGroups.flatMap(group => {
    const result = groupAttribution(group)
    return result.hasRerankDiff ? [{ ...result, strategyId: group.strategy }] : []
  }), [visibleGroups])
  return <AppShell title="选股效果追踪" evidence={evidence} subtitle={data ?
    `${data.archives.filter(row => row.provenance === 'prospective').length} 份前瞻档案 · ${data.archives.filter(row => row.provenance === 'historical_import').length} 份历史导入 · ${scanTimeInfo(data.generated_at).display} HKT` : '每日冻结名单与排序对照'}
    actions={<Button variant="outline" size="icon" aria-label="刷新追踪数据" title="刷新追踪数据" disabled={loading} onClick={retry}><RefreshCw className={loading ? 'animate-spin' : ''}/></Button>}>
    {loading && !data && <p role="status" className="py-8 text-sm text-muted-foreground">读取追踪数据…</p>}
    {error && <p role="alert" className="py-4 text-sm text-destructive">{error}{data && '。下方保留上次读取的记录。'}</p>}
    {data && <div className="ev-desk ev-tracking">
      <section aria-label="追踪筛选" className="ev-paper ev-filters">
        <div className="ev-filter-grid">
          <div role="group" aria-label="追踪市场" className="ev-market">
            {['US', 'HK'].map(value => <button key={value} type="button" aria-pressed={market === value} onClick={() => {
              if (value !== market) change({market: value})
            }}>{marketName(value)}</button>)}
          </div>
          <label>持有期<select aria-label="追踪持有期" value={horizon} onChange={event => change({horizon:event.target.value})}>
            {[5, 20, 60].map(value => <option key={value} value={value}>{value} 交易日</option>)}
          </select></label>
          <label>策略<select aria-label="追踪策略" value={strategy} onChange={event => change({strategy:event.target.value})}>
            <option value="ALL">全部策略</option>
            {strategy !== 'ALL' && !names.has(strategy) && <option value={strategy}>未收录 · {strategy}</option>}
            {[...names].map(([id, name]) => <option key={id} value={id}>{name}</option>)}
          </select></label>
          <label>规则版本<select aria-label="追踪规则版本" value={version} onChange={event => change({version:event.target.value})}>
            <option value="">全部版本</option>
            {version && !versions.includes(version) && <option value={version}>未收录 · {version.slice(0, 10)}</option>}
            {versions.map(v => <option key={v} value={v}>{datedVersions.get(v)} · {v.slice(0, 8)}</option>)}
          </select></label>
        </div>
        <div className="ev-actions">
          <Link to={'/validation?' + evidence} aria-label="策略验证 · 期数很多，证据就充分了吗？" title="期数很多，证据就充分了吗？"><ScanLine size={15}/> 策略验证</Link>
          {rows.length > 0 && !invalidParams && <button type="button" className="ev-text" onClick={() => {
            const target = document.getElementById('tracking-periods')
            target?.focus({preventScroll:true})
            target?.scrollIntoView({block:'start'})
          }}>逐期名单 <ArrowDown size={14}/></button>}
          <Link to="/tracking/oversold">超跌模拟跟踪 <ArrowUpRight size={14}/></Link>
          <Link to={`/lab/evolution?market=${market}`}>策略进化 <ArrowUpRight size={14}/></Link>
          {strategy !== 'ALL' && <Link to={'/?' + new URLSearchParams({ strategy, market })}>回到选股台 <ArrowUpRight size={14}/></Link>}
          <button type="button" className="ev-text" onClick={() => setParams({}, { replace: true })}>重置条件</button>
        </div>
        {requiredMarket && !wrongMarket && <p className="ev-market-note" role="status">
          {marketName(market)}高息 · 两地使用不同的市值口径。切换市场会同时切换到对应的高息策略。
        </p>}
      </section>
      {invalidParams ? <p role="status" className="ev-paper ev-empty">链接中的市场或持有期无效，请重新选择条件或重置。</p> :
       wrongMarket ? <div role="status" className="ev-paper ev-empty">
         <p>该策略仅覆盖{marketName(requiredMarket)}。链接中的市场与策略不匹配。</p>
         <button type="button" className="ev-text" onClick={() => change({market:requiredMarket, version})}>查看{marketName(requiredMarket)}的相同条件 <ArrowRight size={15}/></button>
       </div> :
       !rows.length && !summary.length ? <div role="status" className="ev-paper ev-empty">
        <p>当前市场和策略暂无记录。</p>
        {inOtherMarket && <button type="button" className="ev-text" onClick={() => change({market:otherMarket, version})}>查看{marketName(otherMarket)}的相同条件 <ArrowRight size={15}/></button>}
        {version && <button type="button" className="ev-text" onClick={() => change({version:''})}>查看全部版本</button>}
      </div> : <>
      <PairedResults key={evidence.toString()} rows={summary} groups={visibleGroups} names={names} dates={datedVersions} market={market} horizon={horizon} />
      <details className="ev-note">
        <summary>计算与数据覆盖　前 {data.protocol.top_n} 只等权 · 单边 {data.protocol.cost_bps_per_side} bp{data.settled_through?.[market] && ` · 核价至 ${dateLabel(data.settled_through[market])}`}</summary>
        <p>每市场取前 {data.protocol.top_n} 只等权。冻结后的下一次市场开盘进入，持有期结束开盘退出。行情时间晚于冻结时，入场顺延至行情之后的首次开盘。收盘后核对当日开盘价，缺价不重新分配权重。</p>
        <p>重排差值为最终排序减原排序。仅比较两种名单与基准价格均完整的同一期。重叠持有期展示平均单期收益，不复合为组合净值。指数为价格基准，不扣交易费。</p>
        <p>仅美股动量候选使用因子重排，其他策略保留原排序。同一入场日与版本仅计最早冻结的一份名单，重复扫描不增加样本数。版本日期为档案首次记录日期。</p>
        {rows.some(hasNweSuspension) && <p>{NWE_SUSPENSION.message} <a className="underline" href={NWE_SUSPENSION.source} target="_blank" rel="noreferrer">核对 SEC 公告</a></p>}
      </details>
      {review && <section aria-label="超跌收益拆解" className="ev-paper ev-slice space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-semibold">超跌观察 · 收益从哪里来</h2>
          <span className="text-xs text-muted-foreground">{horizon} 日 · 版本 {review.version.slice(0,10)}</span>
        </div>
        {review.newer && <p className="text-xs text-muted-foreground">此策略的最新版本尚无完整成绩。这里展示最近有完整成绩的版本，各版本分开计算。</p>}
        <div className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-4">
          {([['平均单期净收益',percent(review.stats.net)],['同期指数',percent(review.stats.benchmark)],
            ['完整期数',review.stats.complete + ' 期'],['不重叠期数',review.separate.complete + ' 期']] as const).map(([label,val]) =>
            <div key={label}><span className="text-muted-foreground">{label}</span><strong className="tnum mt-1 block text-lg">{val}</strong></div>)}
        </div>
        {review.best && <p className="rounded-md bg-accent/60 p-3 text-sm leading-relaxed">
          {review.best.code} 入选 {review.best.count} 期，给平均收益贡献 {review.best.points.toFixed(2)} 个百分点。假设这只股票的资金一直留作现金，平均每期剩 {percent(review.cash)}。原成绩保留所有涨跌。
        </p>}
        <div className="space-y-1 text-xs tnum">
          <h3 className="font-medium">最近到期的完整名单</h3>
          {review.recent.map(p=><div key={p.entry} className="flex flex-wrap justify-between gap-2 border-b py-2">
            <span>{dateLabel(p.entry)} 至 {dateLabel(p.exit)}</span>
            <span>组合 {percent(p.row.baskets.selected.return_pct)}　指数 {percent(p.row.benchmark_pct)}</span>
          </div>)}
        </div>
        <details><summary className="cursor-pointer text-xs font-medium text-primary">查看全部 {review.ranked.length} 只股票的贡献</summary>
          <table className="mt-3 w-full text-xs tnum"><thead><tr><th className="text-left">股票</th><th>入选</th><th className="text-right">贡献（百分点）</th></tr></thead>
          <tbody>{review.ranked.map(r=><tr key={r.code} className="border-b"><td className="py-2"><Link className="text-primary underline" state={{ from: location.pathname + location.search }} to={`/stock/${encodeURIComponent(r.code)}`}>{r.code}</Link></td>
            <td className="text-center">{r.count} 期</td><td className="text-right">{r.points.toFixed(3)}</td></tr>)}</tbody></table>
        </details>
        <p className="text-xs leading-relaxed text-muted-foreground">同一天入场只取最早的名单。若连续入选的股票遇到同一次大涨，多期成绩会一起受益。以上是模拟单期平均，不能相加当作账户收益。</p>
      </section>}
      {exceptions.length>0 && <section className="ev-paper ev-slice space-y-2 text-xs leading-relaxed" aria-label="现金收购对照">
        <h2 className="text-sm font-semibold">现金收购对照 · 单独估算</h2>
        <p>收购完成后已无原定开盘价。这里按公告现金对价估值，沿用双边费用，现金不计息，不假定到账日，不并入正式统计。</p>
        {exceptions.map(e=><div key={e.key} className="flex flex-wrap gap-x-3 gap-y-1 border-b py-2">
          <span>{dateLabel(e.exit)} · {e.name} · {e.mode === 'selected' ? '最终排序' : '原排序'}</span>
          {e.events.map(event=><a key={event.code} className="text-primary underline" target="_blank" rel="noopener noreferrer" href={event.url}>{event.code} 每股 {event.cash} 美元</a>)}
          <strong>整组估算 {percent(e.net)}</strong>
        </div>)}
      </section>}
      {attribution.length > 0 && <section aria-labelledby="rerank-attribution-title" className="ev-paper ev-slice space-y-3">
        <h2 id="rerank-attribution-title" className="text-sm font-semibold">三因子重排逐股归因</h2>
        <p className="text-xs leading-6 text-muted-foreground">比较最终排序与原排序。按各篮子等权拆解逐股净收益，每组贡献除以全部成熟配对期数。</p>
        {attribution.map(item => <article key={`${item.strategyId}-${item.version}`} className="space-y-4 rounded-lg border bg-card p-3 sm:p-5">
          <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
            <h3 className="text-sm font-semibold">{names.get(item.strategyId) ?? item.strategyId}</h3>
            <p className="text-xs text-muted-foreground tnum">{item.maturePeriods} 期成熟配对 · {item.changedPeriods} 期换股 · {item.version?.slice(0, 10)}</p>
          </div>
          <table className="w-full text-left text-xs tnum">
            <thead><tr className="border-b text-muted-foreground"><th scope="col" className="px-2 py-2 font-medium">归因</th><th scope="col" className="px-2 py-2 text-right font-medium">平均单期贡献</th></tr></thead>
            <tbody>{([[groupNames.added, item.addedPp], [groupNames.dropped, item.droppedPp], [groupNames.overlap, item.overlapPp], ['总重排差', item.totalPp]] as const).map(([label, value], i) =>
              <tr key={label} className={i === 3 ? 'bg-accent/50 font-semibold' : 'border-b'}>
                <th scope="row" className="px-2 py-2 font-medium">{label}</th><td className="px-2 py-2 text-right">{points(value)}</td>
              </tr>)}</tbody>
          </table>
          <div className="grid gap-4 xl:grid-cols-2">
            <ContributionTable title="Top 3 正贡献" items={item.topPositive} />
            <ContributionTable title="Top 3 负拖累" items={item.topNegative} />
          </div>
        </article>)}
        <p className="rounded-md border-l-4 border-amber-600 bg-amber-50/60 px-3 py-2 text-xs leading-6 text-muted-foreground">成熟样本有限，持有窗口可能共享行情。全量窗口的重排差区间也可能跨零，当前均值只描述这批样本。</p>
      </section>}
      <ResultTable key={[market, horizon, strategy, data.generated_at].join(':')} rows={rows} data={data} archives={archives}/>
      </>}
      <details className="ev-note">
        <summary className="cursor-pointer font-medium">归档记录（{data.archives.length}）</summary>
        <div className="mt-3 divide-y">{[...data.archives].reverse().map(record => <div key={record.id} className="flex flex-wrap gap-x-4 gap-y-1 py-3 text-muted-foreground"><span>{scanTimeInfo(record.frozen_at).display}</span><span>{record.provenance === 'prospective' ? '前瞻冻结' : '历史导入'}</span><span>{record.candidate_count} 条候选 · {record.complete_candidates ? '完整名单' : '部分名单'}</span><span className="font-mono">{record.strategy_version.slice(0, 10)}</span></div>)}</div>
      </details>
      {!!data.history_refresh.entry_conflicts && <p className="text-xs leading-5 text-amber-700">有 {data.history_refresh.entry_conflicts} 条记录的原买价与最新行情有差异。保留原买价，核对前不计收益。同一只股票可能出现在多项策略中，展开股票 K 线可查看两种价格。</p>}
      {(data.history_refresh.failed.length > 0 || data.history_refresh.budget_excluded > 0) && <p className="text-xs text-amber-700">待补充历史价格 {data.history_refresh.needed} 只，本轮取数失败 {data.history_refresh.failed.length} 只，未请求 {data.history_refresh.budget_excluded} 只。</p>}
    </div>}
  </AppShell>
}
