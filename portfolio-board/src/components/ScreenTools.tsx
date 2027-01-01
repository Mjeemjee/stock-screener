import { useState, type FormEvent } from 'react'
import { Bookmark, Check, CheckCheck, ChevronRight, Copy, Plus, Trash2, X } from 'lucide-react'
import DeskDialog from '@/components/DeskDialog'
import { decodeView, encodeView, MOVES, parseSaved, SAVED_KEY, SORT_LABELS, VIEWS,
  METRICS, METRIC_IDS, formatRange, matchesRanges, metricValue, moveOf, readRange, type Metric, type MetricRange, type RangeInput,
  type ScreenView, type Move, type SavedScreen } from '@/lib/screenView'
import type { ScreenHit, StrategyResult } from '@/types/screener'

type Props = { view: ScreenView; apply: (next: ScreenView) => void; close: () => void }

export function FilterSheet({ view, apply, close, canScore, candidates, watchlist }: Props & {
  canScore: boolean; candidates: ScreenHit[]; watchlist: Set<string>
}) {
  const [draft, setDraft] = useState(view)
  const [fields, setFields] = useState<RangeInput[]>(() => view.ranges.map(({ metric, lower, upper }) =>
    ({ metric, lower: lower?.toString() ?? '', upper: upper?.toString() ?? '' })))
  const parsed = fields.map(readRange)
  const ranges = parsed.filter((result): result is MetricRange => typeof result !== 'string')
  const ready = fields.length === ranges.length
  const available = METRIC_IDS.filter(id => !fields.some(f => f.metric === id))
  const data = candidates.filter(hit => (!draft.watch || watchlist.has(hit.code)) &&
    (!draft.scored || Number.isFinite(hit.factor_score)) && (draft.move === 'all' || moveOf(hit) === draft.move))
  const count = data.filter(hit => matchesRanges(hit, ranges)).length
  const edit = (id: Metric, change: Partial<RangeInput>) =>
    setFields(current => current.map(f => f.metric === id ? { ...f, ...change } : f))
  const add = (value: string) => {
    const metric = available.find(id => id === value)
    if (!metric) return
    setFields(current => [...current, { metric, lower: '', upper: '' }])
    requestAnimationFrame(() => document.getElementById('range-' + metric)?.focus())
  }
  return <DeskDialog title="筛选条件" onClose={close} className="s-tool-sheet">
    <form className="s-sheet-form s-filter-form" onSubmit={event => {
      event.preventDefault()
      if (ready) { apply({ ...draft, ranges }); close() }
    }}>
      <fieldset>
        <legend>当日涨跌</legend>
        <div className="s-move-pick">{(Object.keys(MOVES) as Move[]).map(key =>
          <button key={key} type="button" aria-pressed={draft.move === key} onClick={() => setDraft({ ...draft, move: key })}>
            {MOVES[key]}</button>)}</div>
      </fieldset>
      <section className="s-rules-editor" aria-label="指标范围">
        <div className="s-range-top"><h3>指标范围</h3>
          {!!available.length && <select className="s-add-range" aria-label="添加指标" value="" onChange={e => add(e.target.value)}>
            <option value="" disabled>＋ 添加指标</option>
            {available.map(id => {
              const covered = data.filter(hit => metricValue(hit, id) !== null).length
              return <option key={id} value={id} disabled={!covered}>{METRICS[id].label} · {covered ? covered + ' 只有数据' : '暂无数据'}</option>
            })}
          </select>}
        </div>
        {!fields.length && <small>可叠加股息率、估值、波动和回撤条件。</small>}
        {fields.map(({ metric, lower, upper }, index) => {
          const { label, unit, absolute } = METRICS[metric]
          const covered = data.filter(hit => metricValue(hit, metric) !== null).length
          const message = parsed[index]
          return <div key={metric} className="s-range-editor">
            <div className="s-range-top">
              <span><strong>{label}</strong>（{unit}）</span>
              <button type="button" className="desk-icon" aria-label={'移除' + label}
                onClick={() => setFields(current => current.filter(f => f.metric !== metric))}><X size={16}/></button>
            </div>
            <div className="s-range-fields">
              <input id={'range-' + metric} aria-label={label + '下限'} inputMode="decimal" maxLength={16} autoComplete="off"
                placeholder="最低" value={lower} onChange={e => edit(metric, { lower: e.target.value })}/>
              <span>至</span>
              <input aria-label={label + '上限'} inputMode="decimal" maxLength={16} autoComplete="off"
                placeholder="最高" value={upper} onChange={e => edit(metric, { upper: e.target.value })}/>
            </div>
            {typeof message === 'string' && (lower || upper)
              ? <small className="s-range-error" role="alert">{message}</small>
              : <small>{covered} / {data.length} 只有数据{absolute ? '，跌幅按正数填写' : ''}。{!lower && !upper && '至少填一项。'}</small>}
          </div>
        })}
        {!!fields.length && <small>按表格显示值筛选，包含边界，缺少所选指标的股票不计入。</small>}
      </section>
      <label className="s-check"><input type="checkbox" checked={draft.watch} onChange={e => setDraft({ ...draft, watch: e.target.checked })} />
        <span>只看自选股<small>使用当前浏览器中的观察名单</small></span></label>
      <label className="s-check"><input type="checkbox" disabled={!draft.scored && !canScore} checked={draft.scored} onChange={e => setDraft({ ...draft, scored: e.target.checked })} />
        <span>只看有因子评分的股票<small>{canScore ? '隐藏无评分的股票。未评分不代表低分。' : '当前策略和市场没有可用评分。'}</small></span></label>
      <div className="s-sheet-actions">
        <span aria-live="polite" className="s-match-count">{ready ? <><b>{count}</b> / {candidates.length} 只符合条件</> : '请检查指标范围'}</span>
        <button type="button" className="s-btn" onClick={() => {
          setFields([])
          setDraft({ ...draft, watch: false, scored: false, move: 'all', ranges: [] })
        }}>重置</button>
        <button type="submit" className="s-btn primary" disabled={!ready}><Check />应用条件</button>
      </div>
    </form>
  </DeskDialog>
}

function readSaved() {
  try { return parseSaved(localStorage.getItem(SAVED_KEY) ?? '[]') } catch { return [] }
}

export function SavedViews({ view, apply, close, strategies }: Props & { strategies: StrategyResult[] }) {
  const [saved, setSaved] = useState(readSaved)
  const [name, setName] = useState('')
  const [message, setMessage] = useState('')
  const [removed, setRemoved] = useState<SavedScreen | null>(null)
  const [share, setShare] = useState('')
  const [copied, setCopied] = useState(false)
  const persist = (next: SavedScreen[], status: string) => {
    try {
      localStorage.setItem(SAVED_KEY, JSON.stringify(next))
      setSaved(next)
      setMessage(status)
      return true
    } catch { setMessage('当前浏览器未允许保存，请复制筛选链接。'); return false }
  }
  const summary = (draft: ScreenView) => [
    strategies.find(s => s.meta.id === draft.strategy)?.meta.name.split(' · ')[0] ?? (draft.strategy ? '本期缺少该策略' : '默认策略'),
    draft.market === 'HK' ? '港股' : draft.market === 'US' ? '美股' : '全部市场', VIEWS[draft.view],
    draft.q && '“' + draft.q + '”', draft.move !== 'all' && MOVES[draft.move], draft.watch && '仅自选', draft.scored && '已评分',
    ...draft.ranges.map(formatRange),
    draft.sort !== 'strategy' && SORT_LABELS[draft.sort] + (draft.dir === 'asc' ? ' ↑' : ' ↓'),
  ].filter(Boolean).join(' · ')
  const search = encodeView({ ...view, focus: '' }).toString()
  const save = (e: FormEvent) => {
    e.preventDefault()
    const title = name.trim()
    if (!title) { setMessage('请填写筛选名称。'); return }
    const current = readSaved()
    if (current.some(item => item.name === title)) { setMessage('这个名字已用过，请换一个名称。'); return }
    if (current.length >= 40) { setMessage('已保存 40 个筛选，可以先删除不常用的条件。'); return }
    if (persist([{ name: title, search }, ...current], '已保存“' + title + '”')) {
      setName(''); setRemoved(null)
    }
  }
  const copy = async () => {
    // Do not expose an external data URL, an account or personal watchlist in a share link.
    const url = new URL(location.href)
    url.hash = '/?' + search
    url.search = ''
    try {
      await navigator.clipboard.writeText(url.href)
      setCopied(true)
      setMessage('已复制筛选链接。收件人打开时会读取当时的最新名单。')
    } catch {
      setShare(url.href)
      setMessage('请选中下方地址手动复制。')
    }
  }
  return <DeskDialog title="我的筛选" onClose={close} className="s-tool-sheet">
    <form className="s-sheet-form" onSubmit={save}>
      <div><h3>当前条件</h3><p className="s-saved-summary">{summary(view)}</p></div>
      <div className="s-save-row">
        <input data-initial-focus aria-label="筛选名称" placeholder="给这组条件起个名字" maxLength={32} value={name} onChange={e => setName(e.target.value)}/>
        <button type="submit" className="s-btn primary"><Plus/>保存</button>
      </div>
      <div className="s-save-share">
        <span>条件保存在本机。链接不含自选名单和私人数据源。</span>
        <button type="button" onClick={copy}>{copied ? <CheckCheck/> : <Copy/>}复制链接</button>
      </div>
      {share && <input readOnly value={share} aria-label="可复制的筛选链接" onFocus={event => event.target.select()}/>}
      {message && <p aria-live="polite" className="s-toast">{message}
        {removed && <button type="button" onClick={() => {
          const current = readSaved()
          if (current.length >= 40 || current.some(r => r.name === removed.name)) { setMessage('名称重复或保存空间已满，无法还原。'); return }
          if (persist([removed, ...current], '筛选已还原。')) setRemoved(null)
        }}>撤销</button>}</p>}
      <div>
        <h3 className="s-saved-title"><Bookmark size={15}/>已保存 {saved.length}</h3>
        {saved.length === 0 && <p className="s-saved-summary">保存后，点这里的名称就能套用到最新一期。</p>}
        {saved.map(item => <div className="s-saved-line" key={item.name}>
          <button type="button" className="s-saved-apply" onClick={() => { apply(decodeView(new URLSearchParams(item.search))); close() }}>
            <span>{item.name}<small>{summary(decodeView(new URLSearchParams(item.search)))}</small></span><ChevronRight size={15}/></button>
          <button type="button" className="desk-icon" aria-label={'删除筛选 ' + item.name} onClick={() => {
            if (persist(readSaved().filter(v => v.name !== item.name), '已删除“' + item.name + '”。')) setRemoved(item)
          }}><Trash2/></button>
        </div>)}
      </div>
    </form>
  </DeskDialog>
}
