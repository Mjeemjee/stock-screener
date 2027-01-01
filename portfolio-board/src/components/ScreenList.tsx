import { useEffect, useRef, type KeyboardEvent, type MouseEvent, type ReactNode } from 'react'
import { Link } from 'react-router'
import { ArrowDown, ArrowUp, ArrowUpDown, ArrowUpRight, ChevronDown, ChevronLeft, ChevronRight, ChevronUp, Maximize2, PanelRightClose } from 'lucide-react'
import WatchButton from '@/components/WatchButton'
import DeskPriceChart from '@/components/DeskPriceChart'
import { currencyOf, formatNumber, isFiniteNumber, marketValue, marketValueBasis, type SortKey } from '@/lib/screener'
import { encodeView, METRICS, rangePosition, SORT_LABELS, type Metric, type ScreenView } from '@/lib/screenView'
import type { ScreenHit } from '@/types/screener'

const FACTOR_STATUS: Record<string, string> = {
  unsupported_scope: '不在评分范围',
  budget_excluded: '未纳入本轮计算',
  history_unavailable: '历史数据不可用',
  stale_history: '历史数据不同步',
  insufficient_sample: '有效样本不足',
}

export function fmtMv(value: unknown) {
  if (!isFiniteNumber(value)) return '-'
  if (value >= 1e12) return (value / 1e12).toFixed(2) + 'T'
  if (value >= 1e9) return (value / 1e9).toFixed(1) + 'B'
  return (value / 1e6).toFixed(1) + 'M'
}

function capLabel(hit: ScreenHit) {
  const basis = marketValueBasis(hit)
  return basis === 'us_total' ? '总市值' : basis === 'hk_listed' ? '港股市值' : '市值'
}


export const RETURN_KEY = 'desk.returnHit.v1'
function Rate({ n, signed = false }: { n?: number | null; signed?: boolean }) {
  if (!isFiniteNumber(n)) return <>—</>
  return <span className={signed ? n > 0 ? 'rise' : n < 0 ? 'fall' : '' : ''}>
    {signed && n > 0 ? '+' : ''}{n.toFixed(2)}%
  </span>
}
function Position({ hit }: { hit: ScreenHit }) {
  const at = rangePosition(hit)
  if (at == null) return <span title="本期未提供可核对的区间">—</span>
  const label = `52周最低 ${formatNumber(hit.lowest52weeks_price)}，最高 ${formatNumber(hit.highest52weeks_price)}，现价位于区间 ${at.toFixed(0)}%`
  return <span role="img" className="s-range" title={label} aria-label={label}><span style={{ left: at + '%' }} /></span>
}
function Score({ hit, long }: { hit: ScreenHit; long?: boolean }) {
  const reason = FACTOR_STATUS[hit.factor_status ?? ''] ?? '暂无评分'
  if (!isFiniteNumber(hit.factor_score)) return <span title={reason}>{long ? reason : '—'}</span>
  return <span title={hit.factor_note}>
    {isFiniteNumber(hit.factor_rank) && <small className="s-rank">#{hit.factor_rank}</small>} {formatNumber(hit.factor_score)}
    {long && hit.factor_as_of && <small> · {hit.factor_as_of}</small>}
  </span>
}

const shortMetric: Record<Metric, string> = {
  yield: '股息率 TTM', pe: '市盈 TTM', pb: '市净率', volatility: '20日波动', drawdown: '120日回撤', offHigh: '距年高',
}
function columnKeys(view: ScreenView, factor: boolean): { key: SortKey | 'range'; label: string; less?: boolean }[] {
  switch (view.view) {
    case 'valuation': return [
      { key: 'pe_ttm_ratio', label: '市盈 TTM' }, { key: 'pb_ratio', label: '市净率' },
      { key: 'dividend_ratio_ttm', label: '股息率 TTM' }, { key: 'circular_market_val', label: '市值', less: true },
    ]
    case 'risk': return [
      { key: 'volatility_20d_pct', label: '20日波动' }, { key: 'drawdown_120d_pct', label: '120日回撤' },
      { key: 'off_52w_high_pct', label: '距年高' }, { key: 'range', label: '52周位置', less: true },
    ]
    default: {
      // Expose the values the user actually filtered on. Keep the first one on narrower tables.
      const [first, second] = view.ranges.map(({ metric }) => ({ key: METRICS[metric].key, label: shortMetric[metric] }))
      const extra = factor ? { key: 'factor_score' as const, label: '因子评分' } : { key: 'range' as const, label: '52周位置' }
      return [
        { key: 'last_price', label: '最新价' }, { key: 'change_rate', label: '涨跌幅' },
        first ? { ...first, less: false } : { key: 'circular_market_val', label: '市值', less: true },
        first ? { ...(second ?? extra), less: true } : extra,
      ]
    }
  }
}
function cell(key: SortKey | 'range', hit: ScreenHit): ReactNode {
  switch (key) {
    case 'range': return <Position hit={hit}/>
    case 'circular_market_val': return <span title={capLabel(hit) + ' · ' + currencyOf(hit.code)}>{fmtMv(marketValue(hit))}</span>
    case 'factor_score': return <Score hit={hit}/>
    case 'change_rate': return <Rate n={hit.change_rate} signed/>
    case 'last_price': return <span title={currencyOf(hit.code)}>{formatNumber(hit.last_price)}</span>
    case 'dividend_ratio_ttm': case 'volatility_20d_pct': case 'drawdown_120d_pct': case 'off_52w_high_pct':
      return <Rate n={hit[key]}/>
    case 'pe_ttm_ratio': case 'pb_ratio': return formatNumber(hit[key])
    default: return '—'
  }
}
function detailState(view: ScreenView, code: string) {
  return { from: '/?' + encodeView({ ...view, focus: code }).toString(), fromLabel: '选股台' }
}
function remember(code: string) {
  const row = Array.from(document.querySelectorAll<HTMLElement>('[data-hit-code]')).find(el => el.dataset.hitCode === code && el.offsetWidth)
  try { sessionStorage.setItem(RETURN_KEY, JSON.stringify({ code, top: row?.getBoundingClientRect().top ?? 200 })) }
  catch { /* URL is enough to reproduce the view. */ }
}

type ResultProps = {
  hits: ScreenHit[]
  selected: ScreenHit
  view: ScreenView
  factor: boolean
  sort: (key: SortKey) => void
  choose: (hit: ScreenHit) => void
  resume: (code: string) => void
}
export function ResultRows({ hits, selected, view, factor, sort, choose, resume }: ResultProps) {
  const list = useRef<HTMLDivElement>(null)
  const cols = columnKeys(view, factor)
  const order = (key: string) => view.sort === key ? view.dir === 'asc' ? 'ascending' : 'descending' : undefined
  function heading(key: SortKey | 'range', label: string) {
    if (key === 'range') return <span title="低点在左，高点在右。圆点代表当前价在 52 周区间内的位置。">{label}</span>
    const Icon = view.sort === key ? view.dir === 'asc' ? ArrowUp : ArrowDown : ArrowUpDown
    return <button type="button" onClick={() => sort(key)} title={SORT_LABELS[key]}>{label}<Icon aria-hidden="true"/></button>
  }
  const pick = (event: MouseEvent, hit: ScreenHit) => {
    if ((event.target as Element).closest('a,button') || window.getSelection()?.toString()) return
    choose(hit)
  }
  const move = (event: KeyboardEvent<HTMLButtonElement>, index: number) => {
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return
    event.preventDefault()
    const next = Math.min(hits.length - 1, Math.max(0, index + (event.key === 'ArrowUp' ? -1 : 1)))
    const target = list.current?.querySelectorAll<HTMLButtonElement>('tr .s-next')[next]
    if (target) { target.focus({ preventScroll: true }); target.scrollIntoView({ block: 'nearest' }); choose(hits[next]) }
  }
  const name = (hit: ScreenHit) => <Link className="s-symbol" to={'/stock/' + encodeURIComponent(hit.code)}
    state={detailState(view, hit.code)} onClick={() => remember(hit.code)} title={hit.name + ' · 打开个股详情'}>
      <strong>{hit.name || hit.code}</strong>
      <span>{hit.code} <small>{currencyOf(hit.code)}</small></span>
    </Link>
  useEffect(() => {
    let saved: { code?: string; top?: number } = {}
    try {
      saved = JSON.parse(sessionStorage.getItem(RETURN_KEY) ?? '{}') || {}
    } catch { /* Optional return position. */ }
    if (!saved.code) return
    const code = saved.code
    const target = Array.from(list.current?.querySelectorAll<HTMLElement>('[data-hit-code]') ?? []).find(el => el.offsetWidth && el.dataset.hitCode === code)
    if (!target) { try { sessionStorage.removeItem(RETURN_KEY) } catch { /* Unavailable */ } return }
    const frame = requestAnimationFrame(() => {
      try { sessionStorage.removeItem(RETURN_KEY) } catch { /* Unavailable */ }
      resume(code)
      const cap = Math.max(130, Math.min(innerHeight - 140, saved.top ?? 200))
      const scroller = target.closest<HTMLElement>('.s-scroll')
      if (scroller) scroller.scrollTop += target.getBoundingClientRect().top - cap
      window.scrollBy(0, target.getBoundingClientRect().top - cap)
      target.querySelector<HTMLElement>('a')?.focus({ preventScroll: true })
    })
    return () => cancelAnimationFrame(frame)
  // Restore only on returning to a mounted list, never on a live filter change.
  }, [])
  return <div ref={list}>
    <div className="s-scroll">
      <table className="s-grid-table" aria-label="筛选结果">
        <thead><tr><th scope="col" className="s-watch-col"><span className="sr-only">自选</span></th>
          <th scope="col" className="s-name-col" aria-sort={order('code')}>{heading('code', '股票')}</th>
          {cols.map(({ key, label, less }) => <th scope="col" key={key} aria-sort={order(key)}
            className={less ? 's-secondary-col' : ''}>{heading(key, label)}</th>)}
          <th scope="col" className="s-open-col"><span className="sr-only">预览</span></th>
        </tr></thead>
        <tbody>{hits.map((hit, index) =>
          <tr key={hit.code} data-hit-code={hit.code} data-current={selected.code === hit.code} onClick={e => pick(e, hit)}>
            <td className="s-watch-col"><WatchButton name={hit.name} code={hit.code}/></td>
            <td className="s-name-col">{name(hit)}</td>
            {cols.map(({ key, less }) => <td key={key} className={less ? 's-secondary-col' : ''}>{cell(key, hit)}</td>)}
            <td className="s-open-col"><button type="button" className="s-next" title="上下键切换，Enter 进入预览，Esc 返回名单"
              onClick={event => {
                choose(hit)
                if (event.detail === 0) requestAnimationFrame(() =>
                  document.querySelector<HTMLAnchorElement>('.s-preview .s-peek-name a')?.focus())
              }} aria-label={'预览 ' + hit.code} aria-pressed={selected.code === hit.code}
              onKeyDown={event => move(event, index)}><ChevronRight size={15} /></button></td>
          </tr>)}</tbody>
      </table>
    </div>
    <div className="s-cards">
      {hits.map(hit => <article key={hit.code} data-hit-code={hit.code} data-current={selected.code === hit.code} onClick={e => pick(e, hit)}>
        <WatchButton name={hit.name} code={hit.code}/>{name(hit)}
        <div className="s-card-quote">
          <b>{cell('last_price', hit)}</b>{cell('change_rate', hit)}
        </div>
        <button type="button" className="s-next" onClick={() => choose(hit)} aria-label={'预览 ' + hit.code}><ChevronRight /></button>
        <div className="s-card-facts">
          {cols.filter(c => c.key !== 'last_price' && c.key !== 'change_rate' && (view.view === 'quote' || !c.less)).map(c =>
            <span key={c.key}>{c.label} <b>{cell(c.key, hit)}</b></span>)}
        </div>
      </article>)}
    </div>
  </div>
}

export function Preview({ hits, selected: hit, view, choose, close, mobile }: Omit<ResultProps, 'factor' | 'sort' | 'resume'> & {
  close: () => void
  mobile: boolean
}) {
  const index = hits.indexOf(hit)
  const link = '/stock/' + encodeURIComponent(hit.code)
  return <div className="s-preview-body">
    <div className="s-peek-head">
      <div className="s-peek-name"><Link to={link} state={detailState(view, hit.code)} onClick={() => remember(hit.code)}>
        {hit.name || hit.code} <ArrowUpRight aria-hidden="true" size={16}/>
      </Link><p>{hit.code} <span>{hit.quote_time?.slice(0, 10)}</span></p></div>
      <div className="s-peek-tools">
        <button type="button" className="desk-icon" disabled={index <= 0} aria-label="上一只" title="上一只" onClick={() => choose(hits[index-1])}>{mobile ? <ChevronLeft/> : <ChevronUp/>}</button>
        <button type="button" className="desk-icon" disabled={index >= hits.length - 1} aria-label="下一只" title="下一只" onClick={() => choose(hits[index+1])}>{mobile ? <ChevronRight/> : <ChevronDown/>}</button>
        {!mobile && <button type="button" className="desk-icon" aria-label="收起预览" title="收起预览" data-preview-toggle onClick={close}><PanelRightClose /></button>}
      </div>
    </div>
    <div className="s-peek-price"><strong>{formatNumber(hit.last_price)}</strong><span>{currencyOf(hit.code)}</span>
      <span className="s-day-move">当日 <Rate n={hit.change_rate} signed /></span>
    </div>
    <DeskPriceChart code={hit.code}/>
    <dl className="s-peek-stats">
      {view.ranges.map(({ metric }) => <div key={metric} className="s-active-stat">
        <dt>{shortMetric[metric]}</dt><dd>{cell(METRICS[metric].key, hit)}</dd>
      </div>)}
      <div><dt>{capLabel(hit)}</dt><dd>{fmtMv(marketValue(hit))}</dd></div>
      <div><dt>成交额</dt><dd>{fmtMv(hit.turnover)}</dd></div>
      <div><dt>52周低点</dt><dd>{formatNumber(hit.lowest52weeks_price)}</dd></div>
      <div><dt>52周高点</dt><dd>{formatNumber(hit.highest52weeks_price)}</dd></div>
    </dl>
    <section className="s-reason">
      <h3>入选依据</h3>
      <p>{hit.reason || '本期未记录具体原因。'}</p>
      {hit.factor_status && hit.factor_status !== 'unsupported_scope' && <p>因子评分　<Score hit={hit} long/></p>}
      {hit.factor_note && <p>{hit.factor_note}</p>}
    </section>
    <Link to={link} state={detailState(view, hit.code)} className="s-peek-detail" onClick={() => remember(hit.code)}>
      <Maximize2 size={14} aria-hidden="true" /> 查看完整 K 线与记录
    </Link>
  </div>
}
