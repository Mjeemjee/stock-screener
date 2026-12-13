/** 回测引擎：指标计算 + 组合级模拟。
 *
 * 交易规则（所有策略共用）：
 *  - 信号在第 i 根 K 线收盘产生，第 i+1 根开盘成交（T+1，无未来函数）
 *  - 等权分仓：单笔目标金额 = 当前净值 / 最大持仓数，不超过可用现金
 *  - 单边成本 = 佣金+滑点合并百分比，买卖各收一次；允许零碎股（简化）
 *  - 出场优先级：策略出场信号 / 止损 / 止盈 / 最大持有K线数，先到先出
 */
import type {
  BacktestOptions,
  BacktestResult,
  Bar,
  EquityPoint,
  Metrics,
  SignalProvider,
  StockSeries,
  StrategyModule,
  Trade,
} from './types'

export const validPrice = (price: number) => Number.isFinite(price) && price > 0
export const hasVolume = (bar: Bar) => Number.isFinite(bar.v) && bar.v > 0
export const canOpen = (bar: Bar) => validPrice(bar.o) && hasVolume(bar)
export const canMark = (bar: Bar) => validPrice(bar.c) && hasVolume(bar)

/** Skip unusable observations for indicators, keeping their original dates for execution. */
export const signalBars = (bars: Bar[]) =>
  bars.filter((b) => canOpen(b) && canMark(b) && validPrice(b.h) && validPrice(b.l) &&
    b.h >= Math.max(b.o, b.c) && b.l <= Math.min(b.o, b.c))

const validPeriod = (period: number) => Number.isInteger(period) && period > 0

// ---------------------------------------------------------------- 指标工具

export function sma(values: number[], period: number): (number | null)[] {
  const out: (number | null)[] = new Array(values.length).fill(null)
  if (!validPeriod(period)) return out
  let origin = 0
  let hasOrigin = false
  let sum = 0
  let invalid = 0
  for (let i = 0; i < values.length; i++) {
    if (Number.isFinite(values[i])) {
      if (!hasOrigin) {
        origin = values[i]
        hasOrigin = true
      }
      sum += values[i] - origin
    } else invalid++
    if (i >= period) {
      const left = values[i - period]
      if (Number.isFinite(left)) sum -= left - origin
      else invalid--
    }
    const mean = origin + sum / period
    if (i >= period - 1 && invalid === 0 && Number.isFinite(mean)) out[i] = mean
  }
  return out
}

export function ema(values: number[], period: number): (number | null)[] {
  const out: (number | null)[] = new Array(values.length).fill(null)
  if (!validPeriod(period)) return out
  const k = 2 / (period + 1)
  let average = 0
  let count = 0
  for (let i = 0; i < values.length; i++) {
    if (!Number.isFinite(values[i])) {
      count = 0
      average = 0
      continue
    }
    count++
    average += (values[i] - average) * (count <= period ? 1 / count : k)
    if (count >= period && Number.isFinite(average)) out[i] = average
  }
  return out
}

/** Wilder RSI */
export function rsi(closes: number[], period: number): (number | null)[] {
  const out: (number | null)[] = new Array(closes.length).fill(null)
  if (!validPeriod(period)) return out
  let count = 0
  let avgGain = 0
  let avgLoss = 0
  for (let i = 1; i < closes.length; i++) {
    const change = closes[i] - closes[i - 1]
    if (!Number.isFinite(change)) {
      count = 0
      avgGain = 0
      avgLoss = 0
      continue
    }
    count = Math.min(count + 1, period)
    avgGain += (Math.max(change, 0) - avgGain) / count
    avgLoss += (Math.max(-change, 0) - avgLoss) / count
    if (count === period) {
      out[i] = avgLoss === 0 ? (avgGain === 0 ? 50 : 100) : 100 - 100 / (1 + avgGain / avgLoss)
    }
  }
  return out
}

export function macd(closes: number[], fast: number, slow: number, signalP: number) {
  const ef = ema(closes, fast)
  const es = ema(closes, slow)
  const dif: (number | null)[] = closes.map((_, i) =>
    ef[i] != null && es[i] != null ? ef[i]! - es[i]! : null,
  )
  const dea = ema(dif.map((value) => value ?? NaN), signalP)
  return { dif, dea }
}

/** 前 N 根（不含当根）滚动最大值 */
export function rollingMaxPrev(values: number[], period: number): (number | null)[] {
  const out: (number | null)[] = new Array(values.length).fill(null)
  if (!validPeriod(period)) return out
  for (let i = period; i < values.length; i++) {
    let m = values[i - period]
    for (let j = i - period + 1; j < i; j++) m = Math.max(m, values[j])
    if (Number.isFinite(m)) out[i] = m
  }
  return out
}

/** 前 N 根（不含当根）滚动最小值 */
export function rollingMinPrev(values: number[], period: number): (number | null)[] {
  const out: (number | null)[] = new Array(values.length).fill(null)
  if (!validPeriod(period)) return out
  for (let i = period; i < values.length; i++) {
    let m = values[i - period]
    for (let j = i - period + 1; j < i; j++) m = Math.min(m, values[j])
    if (Number.isFinite(m)) out[i] = m
  }
  return out
}

/** 滚动标准差（含当根，用于布林带） */
export function rollingStd(values: number[], period: number): (number | null)[] {
  return sma(values, period).map((mean, i) => {
    if (mean == null) return null
    let deviations = 0
    for (let j = i - period + 1; j <= i; j++) deviations += (values[j] - mean) ** 2
    const std = Math.sqrt(deviations / period)
    return Number.isFinite(std) ? std : null
  })
}

/** a 上穿 b：a[i] > b[i] 且 a[i-1] <= b[i-1]（null 不参与） */
export function crossUp(a: (number | null)[], b: (number | null)[]): boolean[] {
  const out = new Array<boolean>(a.length).fill(false)
  for (let i = 1; i < a.length; i++) {
    const x0 = a[i - 1]
    const x1 = a[i]
    const y0 = b[i - 1]
    const y1 = b[i]
    if (x0 == null || x1 == null || y0 == null || y1 == null) continue
    out[i] = x1 > y1 && x0 <= y0
  }
  return out
}

export function crossDown(a: (number | null)[], b: (number | null)[]): boolean[] {
  const out = new Array<boolean>(a.length).fill(false)
  for (let i = 1; i < a.length; i++) {
    const x0 = a[i - 1]
    const x1 = a[i]
    const y0 = b[i - 1]
    const y1 = b[i]
    if (x0 == null || x1 == null || y0 == null || y1 == null) continue
    out[i] = x1 < y1 && x0 >= y0
  }
  return out
}

// ---------------------------------------------------------------- 模拟器

interface Prepared {
  s: StockSeries
  entries: boolean[]
  exits: boolean[]
  dateIdx: Map<number, number>
}

export interface Position {
  code: string
  name: string
  shares: number
  entryPrice: number
  entryDate: number
  entryBarIdx: number
  entryCost: number
  lastClose: number
}

export const r4 = (x: number) => {
  if (!Number.isFinite(x)) return 0
  const rounded = Math.abs(x) < Number.MAX_SAFE_INTEGER / 10000 ? Math.round(x * 10000) / 10000 : x
  return rounded === 0 ? 0 : rounded
}

export const initialCapital = (opts: BacktestOptions) => validPrice(opts.initialCash) ? opts.initialCash : 0
export const tradingCost = (opts: BacktestOptions) =>
  Number.isFinite(opts.costPct) ? Math.min(100, Math.max(0, opts.costPct)) / 100 : 0
export const netValue = (equity: number, initialCash: number) =>
  initialCash > 0 ? Math.max(0, equity / initialCash) : 1

export function benchmarkValues(bench: Bar[] | undefined, inRange: (d: number) => boolean) {
  const values = new Map<number, number>()
  let base: number | undefined
  for (const b of bench ?? []) {
    if (!inRange(b.d) || !validPrice(b.c)) continue
    base ??= b.c
    const value = b.c / base
    if (Number.isFinite(value)) values.set(b.d, value)
  }
  return values
}

export function riskExit(pos: Position, bar: Bar, i: number, opts: BacktestOptions): string | null {
  if (canMark(bar)) {
    const change = (bar.c / pos.entryPrice - 1) * 100
    // 容忍百分比公式在阈值相等时的浮点误差。
    if (opts.stopLossPct > 0 && change <= -opts.stopLossPct + 1e-10)
      return `止损 -${opts.stopLossPct}%`
    if (opts.takeProfitPct > 0 && change >= opts.takeProfitPct - 1e-10)
      return `止盈 +${opts.takeProfitPct}%`
  }
  // 建仓日收盘即完成第一根持仓 K 线。
  if (opts.maxHoldDays > 0 && i - pos.entryBarIdx + 1 >= opts.maxHoldDays)
    return `持有满 ${opts.maxHoldDays} 根K线`
  return null
}

export function tradeAt(pos: Position, price: number, date: number, reason: string, i: number, cost: number) {
  const multiplier = (price / pos.entryPrice) * ((1 - cost) / (1 + cost))
  const proceeds = pos.entryCost * multiplier
  const pnl = pos.entryCost * (multiplier - 1)
  const trade: Trade = {
    code: pos.code,
    name: pos.name,
    entryDate: pos.entryDate,
    entryPrice: r4(pos.entryPrice),
    exitDate: date,
    exitPrice: r4(price),
    pnlPct: (multiplier - 1) * 100,
    pnl,
    holdingDays: i - pos.entryBarIdx,
    reason,
  }
  return { proceeds, trade }
}

export function computeDrawdown(equity: EquityPoint[]): BacktestResult['drawdown'] {
  let peak = 1
  return equity.map(({ d, v }) => {
    if (Number.isFinite(v)) peak = Math.max(peak, v)
    const ratio = Number.isFinite(v) ? Math.min(1, Math.max(0, v / peak)) : 1
    return { d, dd: r4((ratio - 1) * 100) }
  })
}

export function displayTrades(trades: Trade[]): Trade[] {
  return trades.sort((a, b) => b.exitDate - a.exitDate)
    .map((trade) => ({ ...trade, pnl: Math.round(trade.pnl), pnlPct: r4(trade.pnlPct) }))
}

export function computeMetrics(
  equity: EquityPoint[],
  trades: Trade[],
  initialCash: number,
): Metrics {
  const n = equity.length
  const finalV = n > 0 ? equity[n - 1].v : 1
  const totalReturnPct = (finalV - 1) * 100
  const annualFactor = Math.pow(Math.max(0, finalV), 252 / n)
  const cagrPct = n > 1 ? (Math.min(annualFactor, Number.MAX_VALUE / 128) - 1) * 100 : 0
  const maxDrawdown = computeDrawdown(equity).reduce((worst, p) => Math.max(worst, -p.dd), 0)

  const rets: number[] = []
  for (let i = 1; i < n; i++) {
    const ret = equity[i].v / equity[i - 1].v - 1
    if (Number.isFinite(ret)) rets.push(ret)
  }
  let sharpe = 0
  if (rets.length > 1) {
    const mean = rets.reduce((a, b) => a + b, 0) / rets.length
    const variance = rets.reduce((a, b) => a + (b - mean) * (b - mean), 0) / (rets.length - 1)
    const std = Math.sqrt(variance)
    sharpe = std > 0 ? (mean / std) * Math.sqrt(252) : 0
  }

  const wins = trades.filter((t) => t.pnl > 0)
  const losses = trades.filter((t) => t.pnl <= 0)
  const sumWin = wins.reduce((a, t) => a + t.pnl, 0)
  const sumLoss = Math.abs(losses.reduce((a, t) => a + t.pnl, 0))

  return {
    totalReturnPct: r4(totalReturnPct),
    cagrPct: r4(cagrPct),
    maxDrawdownPct: maxDrawdown,
    sharpe: r4(sharpe),
    winRatePct: trades.length > 0 ? r4((wins.length / trades.length) * 100) : 0,
    tradeCount: trades.length,
    avgPnlPct: trades.length > 0 ? r4(trades.reduce((a, t) => a + t.pnlPct, 0) / trades.length) : 0,
    profitFactor: sumLoss > 0 ? r4(sumWin / sumLoss) : null,
    finalEquity: Math.round(finalV * initialCash),
  }
}

/** 组合/单策略通用入口：provider.prepare 产出每只股票的信号数组 */
export function runBacktestCore(
  stocks: StockSeries[],
  provider: SignalProvider,
  opts: BacktestOptions,
  bench?: Bar[],
  label?: string,
): BacktestResult {
  const t0 = performance.now()
  const cost = tradingCost(opts)
  const initialCash = initialCapital(opts)
  const maxPositions = Number.isInteger(opts.maxPositions) && opts.maxPositions > 0 ? opts.maxPositions : 1
  const inRange = (d: number) =>
    (!opts.startDate || d >= opts.startDate) && (!opts.endDate || d <= opts.endDate)

  // 1) 预计算每只股票的信号与日期索引
  const prepared: Prepared[] = []
  for (const s of stocks) {
    if (s.bars.length === 0) continue
    const usable = signalBars(s.bars)
    const signals = provider.prepare(usable)
    const signalIdx = new Map(usable.map((b, i) => [b.d, i]))
    const entries = s.bars.map((b) => signals.entries[signalIdx.get(b.d) ?? -1])
    const exits = s.bars.map((b) => signals.exits[signalIdx.get(b.d) ?? -1])
    const dateIdx = new Map<number, number>()
    s.bars.forEach((b, i) => dateIdx.set(b.d, i))
    prepared.push({ s, entries, exits, dateIdx })
  }
  const byCode = new Map(prepared.map((p) => [p.s.code, p]))

  // 2) 交易日历（范围内）
  const dateSet = new Set<number>()
  for (const p of prepared)
    for (const b of p.s.bars) if (inRange(b.d)) dateSet.add(b.d)
  const calendar = [...dateSet].sort((a, b) => a - b)

  // 基准归一化
  const benchMap = benchmarkValues(bench, inRange)

  // 3) 逐日模拟
  let cash = initialCash
  const positions = new Map<string, Position>()
  const pendingBuys = new Set<string>()
  const pendingSells = new Map<string, string>()
  const trades: Trade[] = []
  const equity: EquityPoint[] = []
  let lastEquity = initialCash

  const closeTrade = (pos: Position, price: number, d: number, reason: string, barIdx: number) => {
    const { proceeds, trade } = tradeAt(pos, price, d, reason, barIdx, cost)
    cash += proceeds
    trades.push(trade)
    positions.delete(pos.code)
  }

  for (const d of calendar) {
    // 3a 开盘先卖
    for (const [code, reason] of [...pendingSells]) {
      const prep = byCode.get(code)
      const pos = positions.get(code)
      if (!prep || !pos) {
        pendingSells.delete(code)
        continue
      }
      const i = prep.dateIdx.get(d)
      if (i == null || !canOpen(prep.s.bars[i])) continue
      closeTrade(pos, prep.s.bars[i].o, d, reason, i)
      pendingSells.delete(code)
    }
    // 3b 开盘再买
    for (const code of [...pendingBuys]) {
      const prep = byCode.get(code)
      if (!prep) {
        pendingBuys.delete(code)
        continue
      }
      const i = prep.dateIdx.get(d)
      if (i == null || !canOpen(prep.s.bars[i])) continue
      pendingBuys.delete(code)
      if (positions.has(code) || positions.size >= maxPositions) continue
      const price = prep.s.bars[i].o
      const alloc = Math.min(cash, lastEquity / maxPositions)
      if (!(alloc > 0) || alloc < initialCash * 0.005) continue // 现金不足一格，放弃
      const shares = alloc / price / (1 + cost)
      if (!validPrice(shares)) continue
      cash -= alloc
      positions.set(code, {
        code,
        name: prep.s.name,
        shares,
        entryPrice: price,
        entryDate: d,
        entryBarIdx: i,
        entryCost: alloc,
        lastClose: price,
      })
    }
    // 3c 收盘评估信号
    for (const prep of prepared) {
      const i = prep.dateIdx.get(d)
      if (i == null) continue
      const bar = prep.s.bars[i]
      const pos = positions.get(prep.s.code)
      if (pos) {
        if (canMark(bar)) pos.lastClose = bar.c
        if (pendingSells.has(prep.s.code)) continue
        const reason = prep.exits[i] ? '策略出场信号' : riskExit(pos, bar, i, opts)
        if (reason) pendingSells.set(prep.s.code, reason)
      } else if (prep.entries[i]) {
        pendingBuys.add(prep.s.code)
      }
    }
    // 3d 收盘估值
    let eq = cash
    for (const pos of positions.values()) eq += pos.shares * pos.lastClose
    lastEquity = eq
    equity.push({ d, v: netValue(eq, initialCash), bench: benchMap.get(d) ?? null })
  }

  // 4) 期末结算：有有效终日收盘的持仓按收盘清算，其余保留估值。
  const lastDay = calendar[calendar.length - 1] ?? 0
  for (const pos of [...positions.values()]) {
    const prep = byCode.get(pos.code)
    const i = prep?.dateIdx.get(lastDay)
    if (prep && i != null && canMark(prep.s.bars[i]))
      closeTrade(pos, prep.s.bars[i].c, lastDay, '期末清算', i)
  }
  if (equity.length > 0) {
    let finalEq = cash
    for (const pos of positions.values()) finalEq += pos.shares * pos.lastClose
    equity[equity.length - 1] = {
      d: lastDay,
      v: netValue(finalEq, initialCash),
      bench: benchMap.get(lastDay) ?? null,
    }
  }

  // 5) 回撤序列与指标
  return {
    metrics: computeMetrics(equity, trades, initialCash),
    equity,
    drawdown: computeDrawdown(equity),
    trades: displayTrades(trades),
    strategyId: provider.id,
    label,
    params: {},
    options: opts,
    stockCount: prepared.length,
    elapsedMs: Math.round(performance.now() - t0),
  }
}

/** 单策略回测（兼容入口）：包装为 provider 后走核心模拟 */
export function runBacktest(
  stocks: StockSeries[],
  strategy: StrategyModule,
  params: Record<string, number>,
  opts: BacktestOptions,
  bench?: Bar[],
): BacktestResult {
  const res = runBacktestCore(
    stocks,
    { id: strategy.id, prepare: (bars) => strategy.prepare(bars, params) },
    opts,
    bench,
  )
  res.params = params
  return res
}
