import { useCallback, useEffect, useMemo, useRef, useState, type ComponentProps } from 'react'
import { Link, useSearchParams } from 'react-router'
import {
  ArrowDownToLine, ArrowUp, ArrowUpRight, Check, ChevronDown, ChevronLeft,
  ChevronRight, CodeXml, FileJson, ListFilter, Loader2, Play, Plus, RotateCcw, Search, SlidersHorizontal, Trash2,
} from 'lucide-react'
import './Backtest.css'
import { investmentMethodPreset } from '@/lib/investmentMethods'
import { dataUrl } from '@/lib/dataSource'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import {
  Area,
  AreaChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import AppShell from '@/components/AppShell'
import { runBacktestCore } from '@/backtest/engine'
import { auditPoolHygiene } from '@/backtest/hygiene'
import { runRotationBacktest, type RotationResult } from '@/backtest/rotation'
import { STRATEGIES } from '@/backtest/strategies'
import {
  DEFAULT_COMBO,
  comboLabel,
  combineSignals,
  parseStack,
  serializeStack,
  type EntryMode,
  type ExitMode,
  type StackConfig,
  type StrategyBlock,
} from '@/backtest/combo'
import type {
  BacktestResult,
  Bar,
  HistoryFile,
  IndexFile,
  RawBar,
  StockSeries,
} from '@/backtest/types'

type MarketKey = 'US' | 'HK'

interface MarketData {
  stocks: StockSeries[]
  generatedAt: string
  note: string
  minDate: number
  maxDate: number
}

const dataCache: Partial<Record<MarketKey, MarketData>> = {}
let benchCache: Record<'US' | 'HK', Bar[] | undefined> | null = null

const rawToBar = (b: RawBar): Bar => ({ d: b[0], o: b[1], h: b[2], l: b[3], c: b[4], v: b[5] })

async function loadMarket(m: MarketKey): Promise<MarketData> {
  const hit = dataCache[m]
  if (hit) return hit
  const r = await fetch(dataUrl(`history/${m.toLowerCase()}.json`))
  if (!r.ok) throw new Error(`${m} 历史数据加载失败（HTTP ${r.status}）`)
  const j = (await r.json()) as HistoryFile
  const stocks: StockSeries[] = j.stocks.map((s) => ({
    code: s.code,
    name: s.name,
    bars: s.bars.map(rawToBar),
  }))
  let minDate = Infinity
  let maxDate = 0
  for (const s of stocks)
    for (const b of s.bars) {
      if (b.d < minDate) minDate = b.d
      if (b.d > maxDate) maxDate = b.d
    }
  const md: MarketData = { stocks, generatedAt: j.generated_at, note: j.survivorship_note, minDate, maxDate }
  dataCache[m] = md
  return md
}

async function loadBench(m: MarketKey): Promise<Bar[] | undefined> {
  if (!benchCache) {
    benchCache = { US: undefined, HK: undefined }
    try {
      const r = await fetch(dataUrl('history/index.json'))
      if (r.ok) {
        const j = (await r.json()) as IndexFile
        if (j.indexes.SPX) benchCache.US = j.indexes.SPX.bars.map(rawToBar)
        if (j.indexes.HSI) benchCache.HK = j.indexes.HSI.bars.map(rawToBar)
      }
    } catch {
      // 基准缺失不阻塞回测
    }
  }
  return benchCache[m]
}

/** ETF 轮动池数据文件结构（screener/etf_fetch.py 产出） */
interface EtfFile {
  generated_at: string
  pool: [string, string, string][]
  bench: string
  bench_bars: RawBar[]
  survivorship_note: string
  source: string
  stocks: { code: string; name: string; bars: RawBar[] }[]
}

interface RotationData {
  stocks: StockSeries[]
  bench: Bar[]
  generatedAt: string
  note: string
  source: string
  minDate: number
  maxDate: number
}

let etfCache: RotationData | null = null

async function loadEtf(): Promise<RotationData> {
  if (etfCache) return etfCache
  const r = await fetch(dataUrl('history/etf.json'))
  if (!r.ok) throw new Error(`ETF 轮动池数据加载失败（HTTP ${r.status}）`)
  const j = (await r.json()) as EtfFile
  const stocks: StockSeries[] = j.stocks.map((s) => ({
    code: s.code,
    name: s.name,
    bars: s.bars.map(rawToBar),
  }))
  let minDate = Infinity
  let maxDate = 0
  for (const s of stocks)
    for (const b of s.bars) {
      if (b.d < minDate) minDate = b.d
      if (b.d > maxDate) maxDate = b.d
    }
  etfCache = {
    stocks,
    bench: (j.bench_bars ?? []).map(rawToBar),
    generatedAt: j.generated_at,
    note: j.survivorship_note,
    source: j.source,
    minDate,
    maxDate,
  }
  return etfCache
}

const toIso = (d: number) => {
  const s = String(d)
  return `${s.slice(0, 4)}-${s.slice(4, 6)}-${s.slice(6, 8)}`
}
const toYmd = (iso: string) => Number(iso.replaceAll('-', ''))
const fmtD = (d: number) => toIso(d)
const fmtPct = (v: number) => `${v >= 0 ? '+' : ''}${v.toFixed(2)}%`

const resolveStrategy = (id: string) => STRATEGIES.find((s) => s.id === id)

function defaultsOf(specs: { key: string; default: number }[]) {
  const out: Record<string, number> = {}
  for (const s of specs) out[s.key] = s.default
  return out
}

function mkBlock(strategyId: string): StrategyBlock | null {
  const m = resolveStrategy(strategyId)
  if (!m) return null
  return { strategyId, enabled: true, weight: 1, params: defaultsOf(m.params) }
}

function Pct({ v }: { v: number }) {
  return (
    <span className={`tnum ${v >= 0 ? 'text-rose-600' : 'text-emerald-600'}`}>{fmtPct(v)}</span>
  )
}

/** 手机端交易明细：一卡一笔 */
function TradeCards({ trades }: { trades: BacktestResult['trades'] }) {
  return (
    <div className="divide-y divide-border/60">
      {trades.map((t, i) => (
        <div key={`${t.code}-${t.exitDate}-${i}`} className="px-4 py-3 space-y-1">
          <div className="flex items-baseline justify-between gap-2">
            <div className="min-w-0">
              <span className="font-medium">{t.name}</span>
              <span className="ml-1.5 text-xs text-muted-foreground">{t.code}</span>
            </div>
            <Pct v={t.pnlPct} />
          </div>
          <p className="text-xs text-muted-foreground">
            {fmtD(t.entryDate)} 买 {t.entryPrice} → {fmtD(t.exitDate)} 卖 {t.exitPrice}
            ｜持 {t.holdingDays} 根K线｜{t.reason}
          </p>
        </div>
      ))}
    </div>
  )
}

function TradeTable({ trades }: { trades: BacktestResult['trades'] }) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>标的</TableHead>
          <TableHead className="text-right">买入</TableHead>
          <TableHead className="text-right">卖出</TableHead>
          <TableHead className="text-right">收益</TableHead>
          <TableHead className="text-right">持有</TableHead>
          <TableHead>出场原因</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {trades.map((t, i) => (
          <TableRow key={`${t.code}-${t.exitDate}-${i}`}>
            <TableCell>
              <div className="font-medium">{t.name}</div>
              <div className="text-xs text-muted-foreground">{t.code}</div>
            </TableCell>
            <TableCell className="text-right tnum">
              {t.entryPrice}
              <div className="text-xs text-muted-foreground">{fmtD(t.entryDate)}</div>
            </TableCell>
            <TableCell className="text-right tnum">
              {t.exitPrice}
              <div className="text-xs text-muted-foreground">{fmtD(t.exitDate)}</div>
            </TableCell>
            <TableCell className="text-right">
              <Pct v={t.pnlPct} />
            </TableCell>
            <TableCell className="text-right tnum">{t.holdingDays} 根</TableCell>
            <TableCell className="text-muted-foreground">{t.reason}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}

const TOOLTIP_STYLE = {
  background: 'hsl(0 0% 100%)',
  border: '1px solid hsl(220 16% 88%)',
  borderRadius: 10,
  fontSize: 12,
  boxShadow: '0 8px 24px -12px rgb(16 24 40 / 0.25)',
} as const

// Keep an in-progress numeric string visible while the existing handlers enforce the same limits.
function NumericInput({ value, onChange, ...props }: ComponentProps<typeof Input>) {
  const [draft, setDraft] = useState<string | null>(null)
  return <Input {...props} value={draft ?? value} onChange={event => {
    setDraft(event.target.value)
    onChange?.(event)
  }} onBlur={() => setDraft(null)} />
}

function jumpTo(node: HTMLElement | null) {
  if (!node) return
  node.focus({ preventScroll: true })
  node.scrollIntoView({ behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth' })
}

function Trades({ trades }: { trades: BacktestResult['trades'] }) {
  const [query, setQuery] = useState('')
  const [page, setPage] = useState(0)
  const start = useRef<HTMLHeadingElement>(null)
  const term = query.trim().toLocaleLowerCase()
  const list = useMemo(() => term
    ? trades.filter(t => [t.code, t.name, t.reason].some(s => s?.toLocaleLowerCase().includes(term)))
    : trades, [trades, term])
  const total = Math.ceil(list.length / 30)
  const at = Math.max(0, Math.min(page, total - 1))
  const visible = list.slice(at * 30, (at + 1) * 30)
  const goToPage = (idx: number) => {
    setPage(idx)
    jumpTo(start.current)
  }
  return <section className="bt-trades" aria-label="交易明细">
    <div className="bt-trade-head">
      <h3 tabIndex={-1} ref={start}>交易明细 <span>共 {trades.length} 笔，按出场时间倒序</span></h3>
      {trades.length > 0 && <label><Search size={15} />
        <input type="search" aria-label="搜索交易明细" value={query} placeholder="股票、代码或出场原因"
          onChange={event => { setQuery(event.target.value); setPage(0) }}/>
      </label>}
    </div>
    <div className="bt-page" aria-live="polite">
      {list.length > 0
        ? <span>显示 {at * 30 + 1}–{at * 30 + visible.length} / {list.length} 笔</span>
        : <span>{trades.length === 0 ? '区间内没有已完成的交易。' : '没有匹配的交易。'}</span>}
      {total > 1 && <nav aria-label="交易明细分页">
        <button type="button" aria-label="交易上一页" disabled={!at} onClick={() => goToPage(at - 1)}><ChevronLeft /></button>
        <select aria-label="交易页码" value={at} onChange={e => goToPage(Number(e.target.value))}>
          {Array.from({ length: total }, (_, i) => <option key={i} value={i}>{i + 1} / {total}</option>)}
        </select>
        <button type="button" aria-label="交易下一页" disabled={at + 1 >= total} onClick={() => goToPage(at + 1)}><ChevronRight /></button>
      </nav>}
    </div>
    {visible.length > 0 && <>
      <div className="md:hidden"><TradeCards trades={visible} /></div>
      <div className="hidden md:block"><TradeTable trades={visible} /></div>
    </>}
  </section>
}

function BlockCard({ block, onChange, onRemove }: {
  block: StrategyBlock
  onChange: (patch: Partial<StrategyBlock>) => void
  onRemove: () => void
}) {
  const mod = resolveStrategy(block.strategyId)
  if (!mod) return null
  return (
    <section className="bt-block" aria-label={mod.name} data-enabled={block.enabled && block.weight > 0}>
      <div className="bt-block-title">
        <h3>{mod.name}</h3>
        <div className="bt-block-tools">
          <label>权重
            <NumericInput type="number" min={0} max={10} step={0.5} value={block.weight}
              onChange={(e) => {
                const v = Number(e.target.value)
                if (Number.isFinite(v)) onChange({ weight: Math.min(10, Math.max(0, v)) })
              }} />
          </label>
          <button type="button" role="switch" aria-checked={block.enabled}
            aria-label={(block.enabled ? '停用' : '启用') + mod.name}
            title={block.enabled ? '停用模块' : '启用模块'}
            onClick={() => onChange({ enabled: !block.enabled })}>
            <span />
          </button>
          <button type="button" className="bt-remove" onClick={onRemove} aria-label={'移除' + mod.name}
            title="移除模块"><Trash2 size={16} /></button>
        </div>
      </div>
      <p>{mod.description}</p>
      {mod.params.length > 0 && (
        <div className="bt-fields bt-params">
          {mod.params.map((spec) => (
            <label key={spec.key} title={spec.description}>
              <span>{spec.label} <small>{spec.min}–{spec.max}</small></span>
              <NumericInput
                type="number"
                min={spec.min}
                max={spec.max}
                step={spec.step}
                value={block.params[spec.key] ?? spec.default}
                disabled={!block.enabled}
                onChange={(e) => {
                  const v = Number(e.target.value)
                  if (Number.isNaN(v)) return
                  onChange({
                    params: { ...block.params, [spec.key]: Math.min(spec.max, Math.max(spec.min, v)) },
                  })
                }}
              />
            </label>
          ))}
        </div>
      )}
    </section>
  )
}

function downloadStack(stack: StackConfig) {
  const anchor = document.createElement('a')
  const url = URL.createObjectURL(new Blob([serializeStack(stack)], { type: 'application/json' }))
  anchor.href = url
  anchor.download = 'strategy-stack.json'
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export default function Backtest() {
  const [searchParams] = useSearchParams()
  const methodId = searchParams.get('method')
  const methodPreset = useMemo(() => investmentMethodPreset(methodId, resolveStrategy), [methodId])
  const [mode, setMode] = useState<'single' | 'rotation'>('single')
  const [rot, setRot] = useState({
    biasN: 25,
    momN: 25,
    slopeN: 25,
    effN: 25,
    wBias: 0.3,
    wSlope: 0.3,
    wEff: 0.4,
    threshold: 1.5,
  })
  const [market, setMarket] = useState<MarketKey>('US')
  const [stack, setStack] = useState<StackConfig>(() => methodPreset.stack ?? ({
    combo: { ...DEFAULT_COMBO },
    blocks: [mkBlock('ma-cross'), mkBlock('breakout')].filter((b): b is StrategyBlock => b != null),
  }))
  const [codeMode, setCodeMode] = useState(false)
  const [codeText, setCodeText] = useState('')
  const [codeErrors, setCodeErrors] = useState<string[]>([])
  const [codeMsg, setCodeMsg] = useState<string | null>(null)
  const [initialCash, setInitialCash] = useState(1000000)
  const [maxPositions, setMaxPositions] = useState(10)
  const [costPct, setCostPct] = useState(0.15)
  const [stopLoss, setStopLoss] = useState(0)
  const [takeProfit, setTakeProfit] = useState(0)
  const [maxHold, setMaxHold] = useState(0)
  const [startIso, setStartIso] = useState('')
  const [endIso, setEndIso] = useState('')
  const [md, setMd] = useState<MarketData | null>(null)
  const [excludeSplits, setExcludeSplits] = useState(false)
  const hygiene = useMemo(() => auditPoolHygiene(md?.stocks ?? []), [md])
  const pool = useMemo(() => {
    if (!md) return []
    if (!excludeSplits || !hygiene.affectedCodes.length) return md.stocks
    const excluded = new Set(hygiene.affectedCodes)
    return md.stocks.filter(stock => !excluded.has(stock.code))
  }, [md, hygiene, excludeSplits])
  const [loading, setLoading] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [running, setRunning] = useState(false)
  const [result, setResult] = useState<BacktestResult | null>(null)
  const [costStress, setCostStress] = useState(true)
  const [stress, setStress] = useState<{ mult: number; ret: number; sharpe: number }[] | null>(null)
  const resultRef = useRef<HTMLDivElement>(null)

  const [etf, setEtf] = useState<RotationData | null>(null)
  const [reload, setReload] = useState(0)
  const [lastSetup, setLastSetup] = useState('')
  const [adding, setAdding] = useState(false)
  const [runId, setRunId] = useState(0)
  const setupRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLDivElement>(null)
  const picker = useRef<HTMLButtonElement>(null)
  const codeFile = useRef<HTMLInputElement>(null)
  const source = mode === 'single' ? md : etf
  const name = mode === 'rotation' ? 'A 股 ETF' : market === 'US' ? '美股' : '港股'
  const benchmark = mode === 'rotation' ? '沪深 300' : market === 'US' ? '标普 500' : '恒生指数'
  const bounds = source && source.stocks.length && source.minDate <= source.maxDate
    ? { min: toIso(source.minDate), max: toIso(source.maxDate) } : null
  const dateError = startIso && endIso && startIso > endIso ? '开始日期不能晚于结束日期。'
    : bounds && ((endIso && endIso < bounds.min) || (startIso && startIso > bounds.max))
      ? '日期超出可用行情范围，请选择有效区间。' : ''
  const unapplied = mode === 'single' && codeMode && codeText !== serializeStack(stack)
  const configKey = JSON.stringify([
    mode, mode === 'single' ? [market, stack, maxPositions, excludeSplits, costStress] : rot,
    startIso, endIso, initialCash, costPct, takeProfit, stopLoss, maxHold,
  ])
  const edited = result && (lastSetup !== configKey || unapplied)
  const selectYears = (years: number) => {
    if (!bounds) return
    const end = new Date(bounds.max + 'T00:00:00Z')
    end.setUTCFullYear(end.getUTCFullYear() - years)
    const start = end.toISOString().slice(0, 10)
    setStartIso(!years || start < bounds.min ? bounds.min : start)
    setEndIso(bounds.max)
  }
  useEffect(() => {
    if (methodPreset.stack) {
      setStack(methodPreset.stack)
      setMode('single')
      setCodeMode(false)
      setResult(null)
      setStress(null)
    }
  }, [methodPreset])
  const methodCustom = methodPreset.stack != null && (mode !== 'single' ||
    serializeStack(stack) !== serializeStack(methodPreset.stack) || initialCash !== 1000000 ||
    maxPositions !== 10 || costPct !== .15 || stopLoss !== 0 || takeProfit !== 0 || maxHold !== 0 ||
    pool.length !== hygiene.totalStocks)


  // Only the currently selected universe may initialize the date inputs.
  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setLoadError(null)
    setResult(null)
    setStress(null)
    setMd(null)
    setEtf(null)
    setStartIso('')
    setEndIso('')
    const pending: Promise<MarketData | RotationData> = mode === 'single' ? loadMarket(market) : loadEtf()
    pending.then((d) => {
      if (cancelled) return
      if (!d.stocks.length || !Number.isFinite(d.minDate) || d.minDate > d.maxDate) {
        throw new Error('缺少可用的历史行情，暂时无法运行。')
      }
      if ('bench' in d) setEtf(d)
      else setMd(d)
      setStartIso(toIso(d.minDate))
      setEndIso(toIso(d.maxDate))
    })
      .catch((e: Error) => !cancelled && setLoadError(e.message))
      .finally(() => !cancelled && setLoading(false))
    return () => { cancelled = true }
  }, [market, mode, reload])

  const updateBlock = useCallback((idx: number, patch: Partial<StrategyBlock>) => {
    setStack((prev) => ({
      ...prev,
      blocks: prev.blocks.map((b, i) => (i === idx ? { ...b, ...patch } : b)),
    }))
  }, [])

  const removeBlock = useCallback((idx: number) => {
    setStack((prev) => ({ ...prev, blocks: prev.blocks.filter((_, i) => i !== idx) }))
  }, [])

  const addBlock = useCallback((strategyId: string) => {
    const b = mkBlock(strategyId)
    if (b) setStack((prev) => ({ ...prev, blocks: [...prev.blocks, b] }))
  }, [])

  const availableToAdd = useMemo(
    () => STRATEGIES.filter((s) => !stack.blocks.some((b) => b.strategyId === s.id)),
    [stack.blocks],
  )

  const activeCount = stack.blocks.filter((b) => b.enabled && b.weight > 0).length


  const disabled = !!(methodPreset.error || running || loading || !bounds || dateError || unapplied ||
    (mode === 'single' && (!pool.length || !activeCount)))
  const enterCodeMode = () => {
    setCodeText(serializeStack(stack))
    setCodeErrors([])
    setCodeMsg(null)
    setCodeMode(true)
    setAdding(false)
  }
  const applyCode = () => {
    const r = parseStack(codeText, resolveStrategy)
    if (r.ok) {
      setStack(r.stack)
      setCodeText(serializeStack(r.stack))
      setCodeErrors([])
      setCodeMsg('已应用，参数按允许范围显示。')
    } else {
      setCodeErrors(r.errors)
      setCodeMsg(null)
    }
  }
  const readFile = async (file?: File) => {
    if (!file) return
    setCodeMsg(null)
    if (file.size > 250000) { setCodeErrors(['组合文件请小于 250 KB。']); return }
    try {
      const draft = await file.text()
      setCodeText(draft)
      setCodeErrors([])
      setCodeMsg('已载入文件，请核对并应用。')
    } catch { setCodeErrors(['读取失败，请重新选择文件或粘贴 JSON。']) }
  }
  function showResult(res: BacktestResult) {
    setResult(res)
    setRunId(id => id + 1)
    setLastSetup(configKey)
    window.setTimeout(() => jumpTo(resultRef.current), 80)
  }

  function handleRun() {
    if (disabled) return
    if (mode === 'rotation') {
      handleRunRotation()
      return
    }
    if (!pool.length) return
    setRunning(true)
    setLoadError(null)
    const opts = {
      initialCash,
      maxPositions,
      costPct,
      startDate: startIso ? toYmd(startIso) : undefined,
      endDate: endIso ? toYmd(endIso) : undefined,
      stopLossPct: stopLoss,
      takeProfitPct: takeProfit,
      maxHoldDays: maxHold,
    }
    // 让出一帧渲染 loading，再跑计算
    setTimeout(() => {
      void loadBench(market)
        .then(async (bench) => {
          const provider = combineSignals(stack, resolveStrategy)
          const res = runBacktestCore(pool, provider, opts, bench, comboLabel(stack))
          if (costStress) {
            // 成本压力：同一组合在 2×/3× 成本下重跑，检验策略对交易成本的敏感度
            const rows = [{ mult: 1, ret: res.metrics.totalReturnPct, sharpe: res.metrics.sharpe }]
            for (const mult of [2, 3]) {
              const r = runBacktestCore(
                pool,
                combineSignals(stack, resolveStrategy),
                { ...opts, costPct: costPct * mult },
                bench,
                comboLabel(stack),
              )
              rows.push({ mult, ret: r.metrics.totalReturnPct, sharpe: r.metrics.sharpe })
            }
            setStress(rows)
          } else {
            setStress(null)
          }
          return res
        })
        .then((res) => {
          showResult(res)
        })
        .catch((e: Error) => setLoadError(`回测运行失败：${e.message}`))
        .finally(() => setRunning(false))
    }, 60)
  }

  function handleRunRotation() {
    setRunning(true)
    setLoadError(null)
    const opts = {
      initialCash,
      maxPositions: 1,
      costPct,
      startDate: startIso ? toYmd(startIso) : undefined,
      endDate: endIso ? toYmd(endIso) : undefined,
      stopLossPct: stopLoss,
      takeProfitPct: takeProfit,
      maxHoldDays: maxHold,
    }
    setTimeout(() => {
      void loadEtf()
        .then((etf) => {
          const res = runRotationBacktest(
            etf.stocks,
            {
              biasN: rot.biasN,
              momN: rot.momN,
              slopeN: rot.slopeN,
              effN: rot.effN,
              weights: { bias: rot.wBias, slope: rot.wSlope, efficiency: rot.wEff },
              rebalanceThreshold: rot.threshold,
            },
            opts,
            etf.bench,
          )
          setStress(null)
          return res
        })
        .then((res: RotationResult) => {
          showResult(res)
        })
        .catch((e: Error) => setLoadError(`轮动回测运行失败：${e.message}`))
        .finally(() => setRunning(false))
    }, 60)
  }

  const m = result?.metrics
  const metricCards = m
    ? [
        { label: '总收益', node: <Pct v={m.totalReturnPct} /> },
        { label: '年化收益', node: <Pct v={m.cagrPct} /> },
        {
          label: '最大回撤',
          node: <span className="tnum text-amber-600">{m.maxDrawdownPct.toFixed(2)}%</span>,
        },
        { label: '夏普比率', node: <span className="tnum">{m.sharpe.toFixed(2)}</span> },
        { label: '胜率', node: <span className="tnum">{m.winRatePct.toFixed(1)}%</span> },
        { label: '交易次数', node: <span className="tnum">{m.tradeCount}</span> },
      ]
    : []

  return <AppShell title="策略回测实验室">
    <div className="bt-desk">
      <div className="bt-mode">
        <div role="group" aria-label="回测模式">
          {(['single','rotation'] as const).map(key =>
            <button key={key} type="button" aria-pressed={mode === key} disabled={running}
              onClick={() => {
                if (key === mode) return
                setMode(key)
                setResult(null)
                setStress(null)
              }}>
              {key === 'single' ? '单标的组合' : '横截面 · ETF 轮动'}
            </button>
          )}
        </div>
        <p>{source
          ? <>{name}池 {source.stocks.length} 只 <span>· 数据更新于 {source.generatedAt}</span></>
          : loading ? '正在载入历史数据…' : '行情待载入'}</p>
      </div>
      <div className="bt-actions">
        <nav aria-label="回测页导航">
          <button type="button" aria-label={mode === 'single' ? '策略组合' : '轮动参数'} onClick={() => jumpTo(setupRef.current)}>
            <SlidersHorizontal />{mode === 'single' ? <>策略<span>组合</span></> : <>轮动<span>参数</span></>}</button>
          <button type="button" aria-label="运行条件" onClick={() => jumpTo(inputRef.current)}><span>运行</span>条件</button>
          {result && <button type="button" onClick={() => jumpTo(resultRef.current)}>结果{edited && ' *'}</button>}
        </nav>
        {bounds && <span className="bt-run-range">{startIso || bounds.min} 至 {endIso || bounds.max}</span>}
        <Button type="button" onClick={handleRun} disabled={disabled} className="bt-run">
          {running || loading ? <Loader2 className="animate-spin" aria-hidden="true" /> : <Play aria-hidden="true"/>}
          {loading ? '数据加载中…' : running ? '回测运行中…'
            : mode === 'rotation' ? '运行轮动回测' : `运行回测（${activeCount} 块）`}
        </Button>
      </div>
      {methodPreset.error && <div role="alert" className="bt-warning">{methodPreset.error} <Link to="/methods">返回方法库</Link>　<Link to="/backtest">使用普通回测</Link></div>}
      {methodPreset.method && !methodPreset.error &&
        <div className="bt-method" data-testid="method-backtest-context">
          <strong>{methodPreset.method.name} · {methodCustom ? '自定义配置' : '项目初始配置'}</strong>
          <p>简化版采用收盘突破、放量过滤、股票只做多、等权分仓和次日开盘成交。原系统的波动仓位、加仓和空头规则未复现。</p>
          <Link to={`/methods/${methodPreset.method.id}`}>查看来源与完整差异说明 <ArrowUpRight size={14}/></Link>
        </div>}
      {loadError && <div role="alert" className="bt-warning">{loadError} {!source && <button type="button" onClick={() => setReload(v => v + 1)}>重新加载</button>}</div>}
      {mode === 'single' && hygiene.affectedCodes.length > 0 && (
        <aside aria-label="历史价格断层提示" className="bt-warning">
          <p><strong>{hygiene.affectedCodes.length} 只标的疑似存在未复权拆合股断层</strong> · {hygiene.affectedCodes.join('、')}</p>
          <p>价格跳变可能扭曲收益或误触止损。默认保留原股票池，勾选后将整只排除。</p>
          <div className="flex flex-wrap items-center gap-x-5 gap-y-1">
            <label className="flex cursor-pointer items-center gap-2 font-medium">
              <input type="checkbox" checked={excludeSplits} disabled={running}
                onChange={event => {
                  setExcludeSplits(event.target.checked)
                  setResult(null)
                  setStress(null)
                }} />
              回测时排除含未复权拆股断层的标的
            </label>
            <span aria-live="polite">实际参测 {pool.length} / {hygiene.totalStocks} 只</span>
          </div>
        </aside>
      )}
      {edited && <div role="status" className="bt-warning">
        配置已修改。下方仍为上一次运行的结果，重新回测后更新。
      </div>}
      <fieldset disabled={running} className="bt-workspace">
        <legend className="sr-only">回测设置</legend>
        <div tabIndex={-1} ref={setupRef} className="bt-rules">
          {mode === 'rotation' ? <>
            <div className="bt-head"><h2>三因子轮动</h2><span>聚宽 81505 · 规则复现</span></div>
            <p className="bt-note">对固定 ETF 池打分。候选得分高于持仓得分 × 阈值时换仓，单只满仓。</p>
            <div className="bt-fields bt-rot">
                <label>
                  <span>乖离周期</span>
                  <NumericInput type="number" min={10} max={60} step={1} value={rot.biasN}
                    onChange={(e) => setRot({ ...rot, biasN: Math.min(60, Math.max(10, Math.round(Number(e.target.value) || 25))) })} className="tnum" />
                </label>
                <label>
                  <span>动量回归窗口</span>
                  <NumericInput type="number" min={10} max={50} step={5} value={rot.momN}
                    onChange={(e) => setRot({ ...rot, momN: Math.min(50, Math.max(10, Math.round(Number(e.target.value) || 25))) })} className="tnum" />
                </label>
                <label>
                  <span>斜率与效率窗口</span>
                  <NumericInput type="number" min={10} max={60} step={5} value={rot.slopeN}
                    onChange={(e) => {
                      const v = Math.min(60, Math.max(10, Math.round(Number(e.target.value) || 25)))
                      setRot({ ...rot, slopeN: v, effN: v })
                    }} className="tnum" />
                </label>
                <label>
                  <span>换仓阈值（倍）</span>
                  <NumericInput type="number" min={1} max={3} step={0.1} value={rot.threshold}
                    onChange={(e) => setRot({ ...rot, threshold: Math.min(3, Math.max(1, Number(e.target.value) || 1.5)) })} className="tnum" />
                </label>
                <label>
                  <span>乖离动量权重</span>
                  <NumericInput type="number" min={0} max={1} step={0.05} value={rot.wBias}
                    onChange={(e) => setRot({ ...rot, wBias: Math.min(1, Math.max(0, Number(e.target.value) || 0)) })} className="tnum" />
                </label>
                <label>
                  <span>斜率 × R² 权重</span>
                  <NumericInput type="number" min={0} max={1} step={0.05} value={rot.wSlope}
                    onChange={(e) => setRot({ ...rot, wSlope: Math.min(1, Math.max(0, Number(e.target.value) || 0)) })} className="tnum" />
                </label>
                <label>
                  <span>效率权重</span>
                  <NumericInput type="number" min={0} max={1} step={0.05} value={rot.wEff}
                    onChange={(e) => setRot({ ...rot, wEff: Math.min(1, Math.max(0, Number(e.target.value) || 0)) })} className="tnum" />
                </label>
            </div>
            <p className="bt-note">原文默认权重依次为 0.3、0.3、0.4，换仓阈值为 1.5 倍。</p>
            {etf && <section className="bt-pool">
              <h3>固定 ETF 池 <span>{etf.stocks.length} 只</span></h3>
              <ul>{etf.stocks.map(stock => <li key={stock.code}><span>{stock.name}</span><small>{stock.code}</small></li>)}</ul>
            </section>}
          </> : <>
            <div className="bt-head">
              <h2>策略模块 <span>{activeCount} / {stack.blocks.length} 生效</span></h2>
              <div className="bt-format" role="group" aria-label="设置方式">
                <button type="button" aria-pressed={!codeMode} onClick={() => setCodeMode(false)}>
                  <ListFilter/>可视化
                </button>
                <button type="button" aria-pressed={codeMode} onClick={() => { if (!codeMode) enterCodeMode() }}>
                  <CodeXml/>代码
                </button>
              </div>
            </div>
            <p className="bt-note">每只股票独立产生信号，入选后等权分仓。权重只决定投票分量。</p>
            {codeMode ? (
              <section className="bt-code" aria-label="编辑组合 JSON">
                <div className="bt-inline-actions">
                  <button type="button" onClick={() => codeFile.current?.click()}><FileJson /> 导入 JSON</button>
                  <input type="file" aria-label="选择策略组合文件" accept=".json,application/json" ref={codeFile} hidden
                    onChange={e => { void readFile(e.target.files?.[0]); e.target.value = '' }}/>
                  <button type="button" onClick={() => downloadStack(stack)}><ArrowDownToLine/> 导出已应用组合</button>
                </div>
                <textarea value={codeText} aria-label="策略组合 JSON" rows={15}
                  onChange={event => {
                    setCodeText(event.target.value)
                    setCodeMsg(null)
                    setCodeErrors([])
                  }} spellCheck={false} className="code-editor" />
                <div className="bt-code-actions">
                  <Button size="sm" onClick={applyCode}><Check/> 应用代码</Button>
                  <Button size="sm" variant="outline" onClick={enterCodeMode}><RotateCcw/>还原为当前组合</Button>
                </div>
                {codeMsg && <p className="bt-note" role="status">{codeMsg}</p>}
                {codeErrors.length > 0 && <div role="alert" className="bt-warning">
                  {codeErrors.map((e,i) => <p key={i}>{e}</p>)}
                </div>}
                {unapplied && <p className="bt-note">有待应用的代码。切回可视化会放弃本次编辑。</p>}
                <details className="bt-code-guide">
                  <summary>JSON 字段说明</summary>
                  <p>strategy 对应模块 ID。可用值有 {STRATEGIES.map(s => s.id).join('、')}。</p>
                  <p>entryMode 支持 all、any、vote，分别对应全部同意、任一同意、按权重投票。voteThresholdPct 设置投票阈值。</p>
                  <p>exitMode 支持 any 或 all。weight 为投票权重，params 超出范围会按边界值应用。JSON 只包含模块与表决规则，日期和资金等运行条件单独设置。</p>
                </details>
              </section>
            ) : <>
              <div className="bt-add">
                <button type="button" aria-expanded={adding} ref={picker} disabled={!availableToAdd.length}
                  onClick={() => setAdding(value => !value)} className="bt-add-btn">
                  <Plus/> {availableToAdd.length ? '添加模块' : '模块已全部添加'} <ChevronDown/>
                </button>
                <Link to="/learn">策略说明 <ArrowUpRight/></Link>
              </div>
              {adding && availableToAdd.length > 0 && <div className="bt-menu">
                {availableToAdd.map(s =>
                  <button type="button" key={s.id} title={s.description} onClick={() => {
                    addBlock(s.id)
                    setAdding(false)
                    picker.current?.focus({preventScroll:true})
                  }}>
                    <span>{s.name}</span><Plus size={15}/>
                  </button>)}
              </div>}
              <div className="bt-block-list">
                {stack.blocks.length === 0 && <p className="bt-note">组合为空。添加一个模块后可运行回测。</p>}
                {stack.blocks.map((b, i) => <BlockCard key={`${b.strategyId}-${i}`} block={b}
                  onChange={patch => updateBlock(i, patch)}
                  onRemove={() => removeBlock(i)}/>)}
              </div>
              <section className="bt-vote">
                <h3>组合表决</h3>
                <div className="bt-fields">
                  <label><span>买入规则</span>
                    <select value={stack.combo.entryMode} onChange={event => {
                      const entryMode = event.target.value as EntryMode
                      setStack(prev => ({ ...prev, combo: { ...prev.combo, entryMode } }))
                    }}>
                      <option value="all">全部同意</option>
                      <option value="any">任一同意</option>
                      <option value="vote">加权投票</option>
                    </select>
                  </label>
                  {stack.combo.entryMode === 'vote' && <label>
                    <span>投票阈值 <b>{stack.combo.voteThresholdPct}%</b></span>
                    <input type="range" min={1} max={100} step={1} value={stack.combo.voteThresholdPct}
                      onChange={event => {
                        const voteThresholdPct = Number(event.target.value)
                        setStack(prev => ({ ...prev, combo: { ...prev.combo, voteThresholdPct } }))
                      }}/>
                  </label>}
                  <label><span>卖出规则</span>
                    <select value={stack.combo.exitMode} onChange={event => {
                      const exitMode = event.target.value as ExitMode
                      setStack(prev => ({ ...prev, combo: { ...prev.combo, exitMode } }))
                    }}>
                      <option value="any">任一发出卖出信号</option>
                      <option value="all">全部发出卖出信号</option>
                    </select>
                  </label>
                </div>
                <p className="bt-note">
                  {stack.combo.entryMode === 'all' && '同一天所有生效模块均发出买入信号才会入场。'}
                  {stack.combo.entryMode === 'any' && '任一生效模块发出买入信号即入场。'}
                  {stack.combo.entryMode === 'vote' && `买入权重占比达到 ${stack.combo.voteThresholdPct}% 时入场。`}
                  停用或权重为 0 的模块不参与表决。
                </p>
              </section>
            </>}
            {activeCount === 0 && <p role="status" className="bt-warning">至少启用一个权重大于 0 的模块。</p>}
          </>}
        </div>
        <div ref={inputRef} tabIndex={-1} className="bt-settings">
          <div className="bt-head"><h2>运行条件</h2><span>基准 · {benchmark}</span></div>
          <div className="bt-market">
            {mode === 'single'
              ? <div role="group" aria-label="回测市场" className="bt-format">
                {(['US','HK'] as const).map(key => <button key={key} type="button" aria-pressed={market === key}
                  onClick={() => setMarket(key)}>{key === 'US' ? '美股' : '港股'}</button>)}
                </div>
              : <strong>固定 A 股 ETF 池</strong>}
            {source && <span>{mode === 'single' ? '实际参测 ' + pool.length + ' 只' : '仅持有 1 只'}</span>}
          </div>
          <div className="bt-period">
            <h3>历史区间</h3>
            <div>{[1,3,0].map(years =>
              <button type="button" key={years} onClick={() => selectYears(years)} disabled={!bounds}
                title={years ? '从最近可用交易日向前取数，最早为历史起点' : '恢复全部历史'}>
                {years ? '近' + years + '年' : '全部'}
              </button>)}
            </div>
          </div>
          <div className="bt-fields bt-dates">
            <label><span>开始日期</span>
              <Input type="date" value={startIso} onChange={e => setStartIso(e.target.value)}
                disabled={!bounds} min={bounds?.min} max={bounds?.max} aria-invalid={!!dateError} />
            </label>
            <label><span>结束日期</span>
              <Input type="date" value={endIso} onChange={e => setEndIso(e.target.value)}
                disabled={!bounds} min={bounds?.min} max={bounds?.max} aria-invalid={!!dateError}/>
            </label>
          </div>
          {dateError && <p role="alert" className="bt-warning">{dateError}</p>}
          {!dateError && bounds && <p className="bt-note">可用行情　{bounds.min} 至 {bounds.max}</p>}
          <div className="bt-subhead"><h3>资金与成本</h3></div>
          <div className="bt-fields">
              <label>
                <span>初始资金（原币）</span>
                <NumericInput
                  type="number"
                  min={10000}
                  step={10000}
                  value={initialCash}
                  onChange={(e) => setInitialCash(Math.max(10000, Number(e.target.value) || 10000))}
                  className="tnum"
                />
              </label>
              <label>
                <span>单边成本 %</span>
                <NumericInput
                  type="number"
                  min={0}
                  max={2}
                  step={0.05}
                  value={costPct}
                  onChange={(e) => setCostPct(Math.min(2, Math.max(0, Number(e.target.value) || 0)))}
                  className="tnum"
                />
              </label>
          </div>
          {mode === 'single' && <label className="bt-stress-option">
            <input type="checkbox" checked={costStress} onChange={event => setCostStress(event.target.checked)}/>
            <span>成本压力测试 <small>1× / 2× / 3×</small></span>
          </label>}
          <div className="bt-subhead"><h3>持仓与退出</h3><span>风控参数为 0 时关闭</span></div>
          <div className="bt-fields">
            {mode === 'single' ? <label><span>最大持仓只数</span>
                  <NumericInput
                    type="number"
                    min={1}
                    max={50}
                    value={maxPositions}
                    onChange={(e) =>
                      setMaxPositions(Math.min(50, Math.max(1, Math.round(Number(e.target.value) || 1))))
                    }
                    className="tnum"
                  />
            </label> : <div className="bt-fixed"><span>最大持仓只数</span><b>1 只 · 满仓</b></div>}
              <label>
                <span>止损 %</span>
                <NumericInput
                  type="number"
                  min={0}
                  max={50}
                  step={1}
                  value={stopLoss}
                  onChange={(e) => setStopLoss(Math.min(50, Math.max(0, Number(e.target.value) || 0)))}
                  className="tnum"
                />
              </label>
              <label>
                <span>止盈 %</span>
                <NumericInput
                  type="number"
                  min={0}
                  max={200}
                  step={5}
                  value={takeProfit}
                  onChange={(e) => setTakeProfit(Math.min(200, Math.max(0, Number(e.target.value) || 0)))}
                  className="tnum"
                />
              </label>
              <label>
                <span>最长持有（K 线）</span>
                <NumericInput
                  type="number"
                  min={0}
                  max={500}
                  step={5}
                  value={maxHold}
                  onChange={(e) => setMaxHold(Math.min(500, Math.max(0, Math.round(Number(e.target.value) || 0))))}
                  className="tnum"
                />
              </label>
          </div>
          <p className="bt-note">收盘产生信号，下一交易日开盘执行。成本包括佣金和滑点。输入超出允许范围时按边界值应用。</p>
          {source && <span className="bt-mobile-updated">行情更新于 {source.generatedAt}</span>}
        </div>
      </fieldset>
      {result && m && (
        <div ref={resultRef} className="bt-output" tabIndex={-1} aria-label="历史模拟结果">
          <div className="bt-output-head">
            <h2>{edited ? '上一次回测结果' : '回测结果'}</h2>
            <span>{name} · {result.stockCount} 只 · {result.elapsedMs} ms</span>
            <button type="button" onClick={() => jumpTo(setupRef.current)}><ArrowUp/>调整配置</button>
          </div>
          {edited && <p className="bt-warning">当前设置与本次结果不同，请重新运行回测。</p>}
          <p className="bt-run-info">
            {result.equity.length > 0
              ? <>{fmtD(result.equity[0].d)} 至 {fmtD(result.equity[result.equity.length-1].d)} · </>
              : '区间内没有可用行情。'}
            初始资金 {result.options.initialCash.toLocaleString()} · 单边成本 {result.options.costPct}%
          </p>
          <div className="bt-metrics">
            {metricCards.map(c => <div key={c.label}>
              <p>{c.label}</p><p>{result.equity.length ? c.node : '—'}</p>
            </div>)}
          </div>
          {result.equity.length > 0 && <>
            <div className="bt-report-grid">
              <section className="bt-chart">
                <h3>净值曲线 <span>起点 = 1</span></h3>
                <p className="bt-note">{result.label?.replace('拼图组合', '组合') ?? result.strategyId}</p>
                {!result.equity.some(d => d.bench !== null) && <p className="bt-warning">{benchmark}数据缺失，图中仅显示策略净值。</p>}
                <div className="bt-line">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart syncId="bt-lines" data={result.equity} margin={{ top: 8, right: 8, bottom: 0, left: -12 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="hsl(220 16% 90%)" opacity={0.8} />
                      <XAxis
                        dataKey="d"
                        tickFormatter={(d: number) => toIso(d).slice(0, 7)}
                        tick={{ fontSize: 11, fill: 'hsl(220 12% 42%)' }}
                        minTickGap={48}
                      />
                      <YAxis
                        tickFormatter={(v: number) => v.toFixed(2)}
                        tick={{ fontSize: 11, fill: 'hsl(220 12% 42%)' }}
                        domain={['auto', 'auto']}
                      />
                      <Tooltip
                        contentStyle={TOOLTIP_STYLE}
                        labelStyle={{ color: '#182532' }}
                        labelFormatter={(d) => fmtD(Number(d))}
                        formatter={(value: number | string, name: string) => [
                          typeof value === 'number' ? value.toFixed(3) : value,
                          name,
                        ]}
                      />
                      <Legend />
                      <Line
                        type="linear"
                        dataKey="v"
                        name="策略净值"
                        stroke="#096b75"
                        dot={false} isAnimationActive={false}
                        strokeWidth={2}
                      />
                      <Line
                        type="linear"
                        dataKey="bench"
                        name={benchmark} hide={!result.equity.some(d => d.bench !== null)}
                        stroke="#64748b"
                        dot={false} isAnimationActive={false}
                        strokeWidth={1.2}
                        strokeDasharray="4 3"
                        connectNulls={false}
                      />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
                <h3 className="bt-dd-head">回撤（%）</h3>
                <div className="bt-dd">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart syncId="bt-lines" data={result.drawdown} margin={{ top: 8, right: 8, bottom: 0, left: -12 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="hsl(220 16% 90%)" opacity={0.8} />
                      <XAxis
                        dataKey="d"
                        tickFormatter={(d: number) => toIso(d).slice(0, 7)}
                        tick={{ fontSize: 11, fill: 'hsl(220 12% 42%)' }}
                        minTickGap={48}
                      />
                      <YAxis
                        tickFormatter={(v: number) => v.toFixed(0)}
                        tick={{ fontSize: 11, fill: 'hsl(220 12% 42%)' }}
                      />
                      <Tooltip
                        contentStyle={TOOLTIP_STYLE}
                        labelStyle={{ color: '#182532' }}
                        labelFormatter={(d) => fmtD(Number(d))}
                        formatter={(value: number | string) => [
                          `${typeof value === 'number' ? value.toFixed(2) : value}%`,
                          '回撤',
                        ]}
                      />
                      <Area type="linear" isAnimationActive={false} dataKey="dd" stroke="#a46517" fill="#c7862326" strokeWidth={1.4} />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              </section>
              <aside className="bt-report-side" aria-label="结果解读">
                {stress && <section className="bt-stress">
                  <h3>成本压力测试</h3>
                  <table aria-label="不同单边成本下的历史表现">
                    <thead><tr><th>单边成本</th><th>总收益率</th><th>夏普</th></tr></thead>
                    <tbody>{stress.map(s => <tr key={s.mult}>
                      <td>{s.mult}× <small>{Number((s.mult * result.options.costPct).toFixed(5))}%</small></td>
                      <td><Pct v={s.ret}/></td><td>{s.sharpe.toFixed(2)}</td>
                    </tr>)}</tbody>
                  </table>
                  <p className="bt-note">保持策略与样本不变，分别以三档单边成本重新计算。</p>
                </section>}
                <section className="bt-limits">
                  <h3>模拟口径</h3>
                  <p>以{benchmark}为参照，按前复权日线生成信号，次日开盘成交。收益已计入设定的交易成本。</p>
                  <p>{mode === 'single'
                    ? '等权分仓，允许零碎股。股票池按当期成交额筛选，回测可能高估历史表现。'
                    : '固定 ETF 池，持有单一标的。回测未反映可选基金范围的变化。'}</p>
                  <p>历史模拟不代表未来收益。</p>
                  <Link to="/learn">查看指标释义 <ArrowUpRight size={14}/></Link>
                </section>
              </aside>
            </div>
            <Trades trades={result.trades} key={runId} />
          </>}
        </div>
      )}
      <footer className="bt-terms">
        <h3>模型与数据限制</h3>
        <p>{mode === 'single'
          ? '前复权日线，信号当日收盘产生、次日开盘成交（T+1）。等权分仓，允许零碎股。单边成本包含佣金与滑点。'
          : '前复权日线，固定 ETF 池横截面打分，单只满仓。候选得分高于持仓得分乘以换仓阈值才换仓，默认阈值 1.5。收盘产生信号，次日开盘成交（T+1）。单边成本包含佣金与滑点。'}</p>
        <p>{mode === 'rotation' ? '沿用原文固定的 ETF 池，未模拟可选基金范围随时间变化。'
          : md?.note ?? '按当期成交额筛选的股票池存在幸存者偏差，结果可能偏乐观。'}</p>
        <p>历史模拟结果仅供研究，不构成投资建议。</p>
      </footer>
    </div>
  </AppShell>
}
