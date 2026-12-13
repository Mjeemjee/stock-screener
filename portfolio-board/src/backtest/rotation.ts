/**
 * 横截面轮动引擎：复现聚宽文章 81505「ETF 三因子动量轮动」的轮动机制。
 *
 * 与既有「单标的信号 + 等权分散」引擎（engine.ts）的区别：
 *   engine.ts  ：每只标的独立出买卖信号，同时持有最多 N 只，等权分仓。
 *   rotation.ts：固定池内横截面打分，满仓持有**单一**标的，按乘法阈值换仓。
 *
 * 原作机制（逐条对齐 Python 源码）：
 *   1. 每个交易日对池内每只标的算三因子（bias / slope×R² / efficiency）。
 *   2. 三个因子各自在**当日可用标的的横截面**上做总体标准差 Z-Score（ddof=0），
 *      缺失任一因子的标的当日不参与（对应 Python 的 dropna）。
 *   3. 按权重加权求和（原作 0.3 / 0.3 / 0.4）得到综合分。
 *   4. 取综合分最高者为挑战者；空仓则直接买入。
 *   5. 已持仓时，仅当 `挑战者分数 > 持仓分数 × 阈值`（原作 1.5）才换仓，
 *      否则维持原持仓——这就是抑制频繁换手的乘法阈值。
 *
 * 本站适配（诚实记录差异）：
 *   - **T+1 执行**：信号在第 i 根收盘产生，第 i+1 根开盘成交（本站全站无未来函数约定，
 *     AC-404）。原作是 09:35 盘中同刻下单，本引擎延后一根 K 线。
 *   - **不模拟涨跌停**：原作在候选涨停/持仓跌停时跳过换仓；本站 ETF/个股历史数据
 *     不含涨跌停价字段，故不建模（ETF 涨跌停极少触发，影响可忽略）。
 *   - **开盘可成交性**：轮动换仓要求两腿同日可成交，否则等当日收盘重新排名；风控卖单保留到可交易日。
 */
import {
  benchmarkValues, canMark, canOpen, computeDrawdown, computeMetrics, displayTrades,
  initialCapital, netValue, riskExit, signalBars, tradeAt, tradingCost, validPrice,
} from './engine'
import type { Position } from './engine'
import { threeFactorSeries } from './threeFactors'
import type {
  BacktestOptions,
  BacktestResult,
  Bar,
  EquityPoint,
  StockSeries,
  Trade,
} from './types'

export interface RotationWeights {
  bias: number
  slope: number
  efficiency: number
}

export interface RotationConfig {
  biasN: number
  momN: number
  slopeN: number
  effN: number
  weights: RotationWeights
  /** 乘法换仓阈值：挑战者分数 > 持仓分数 × 阈值 才换仓（原作 1.5） */
  rebalanceThreshold: number
  /** 参与打分所需的最少 K 线数，默认 biasN+momN-1（原作 49） */
  historyN?: number
}

/** 每个交易日的打分与决策（审计用） */
export interface RotationLogEntry {
  d: number
  /** 参与当日横截面的标的代码（已通过因子有效性过滤） */
  eligible: string[]
  /** 各标的综合分（仅含 eligible） */
  scores: Record<string, number>
  /** 当日综合分最高者 */
  challenger: string | null
  /** 当日决策：买入 / 换仓 / 维持 / 空仓 */
  action: 'buy' | 'switch' | 'hold' | 'flat'
  /** 决策时持仓（若无则 null） */
  incumbent: string | null
}

export interface RotationResult extends BacktestResult {
  rotation: RotationLogEntry[]
  /** 换仓次数（不含首次建仓） */
  switchCount: number
}

const isNum = (x: number | null | undefined): x is number =>
  x != null && Number.isFinite(x)

/**
 * 横截面轮动回测。
 *
 * @param pool   固定标的池（顺序即打分并列时的优先级，对应原作 ETF_POOL 顺序）
 * @param cfg    因子窗口、权重、换仓阈值
 * @param opts   初始资金 / 单边成本 / 起止日期 / 止损止盈（可选）
 * @param bench  基准 K 线（可选）
 */
export function runRotationBacktest(
  pool: StockSeries[],
  cfg: RotationConfig,
  opts: BacktestOptions,
  bench?: Bar[],
): RotationResult {
  const t0 = performance.now()
  const cost = tradingCost(opts)
  const initialCash = initialCapital(opts)
  const inRange = (d: number) =>
    (!opts.startDate || d >= opts.startDate) && (!opts.endDate || d <= opts.endDate)
  const historyN = cfg.historyN ?? cfg.biasN + cfg.momN - 1

  // 1) 预计算池内每只标的的三因子序列与日期索引
  interface Prepared {
    s: StockSeries
    series: ReturnType<typeof threeFactorSeries>
    dateIdx: Map<number, number>
    factorIdx: Map<number, number>
  }
  const prepared: Prepared[] = []
  for (const s of pool) {
    if (s.bars.length === 0) continue
    const usable = signalBars(s.bars)
    const dateIdx = new Map<number, number>()
    s.bars.forEach((b, i) => dateIdx.set(b.d, i))
    prepared.push({
      s,
      series: threeFactorSeries(usable, {
        biasN: cfg.biasN,
        momN: cfg.momN,
        slopeN: cfg.slopeN,
        effN: cfg.effN,
      }),
      dateIdx,
      factorIdx: new Map(usable.map((b, i) => [b.d, i])),
    })
  }
  const byCode = new Map(prepared.map((p) => [p.s.code, p]))

  // 2) 交易日历（范围内，池内所有标的的并集）
  const dateSet = new Set<number>()
  for (const p of prepared)
    for (const b of p.s.bars) if (inRange(b.d)) dateSet.add(b.d)
  const calendar = [...dateSet].sort((a, b) => a - b)

  // 基准归一化
  const benchMap = benchmarkValues(bench, inRange)

  // 3) 逐日模拟（满仓单标的）
  let cash = initialCash
  let held: Position | null = null
  const trades: Trade[] = []
  const equity: EquityPoint[] = []
  const rotation: RotationLogEntry[] = []
  let switchCount = 0
  /** 待执行动作：下一交易日开盘执行 */
  type Order = { target: string | null; reason: string }
  let pending: Order | null = null

  const closeTrade = (pos: Position, price: number, d: number, reason: string, barIdx: number) => {
    const { proceeds, trade } = tradeAt(pos, price, d, reason, barIdx, cost)
    cash += proceeds
    trades.push(trade)
  }

  for (const d of calendar) {
    // 3a 开盘先执行上一交易日的待办（卖出 → 买入）
    if (pending) {
      const order: Order = pending
      const incumbent = held && byCode.get(held.code)
      const sellIndex = incumbent ? incumbent.dateIdx.get(d) : undefined
      const sellBar = sellIndex != null && incumbent ? incumbent.s.bars[sellIndex] : undefined
      const target = order.target == null ? undefined : byCode.get(order.target)
      const buyIndex = target?.dateIdx.get(d)
      const buyBar = target && buyIndex != null ? target.s.bars[buyIndex] : undefined
      const canSell = !held || (sellBar && canOpen(sellBar))
      const canBuy = order.target == null || (buyBar && canOpen(buyBar))
      if (canSell && canBuy) {
        const switching = held != null && order.target != null
        if (held && sellBar && sellIndex != null) {
          closeTrade(held, sellBar.o, d, order.reason, sellIndex)
          held = null
        }
        if (target && buyBar && buyIndex != null) {
          const shares = cash / buyBar.o / (1 + cost)
          if (validPrice(shares)) {
            held = {
              code: target.s.code,
              name: target.s.name,
              shares,
              entryPrice: buyBar.o,
              entryDate: d,
              entryBarIdx: buyIndex,
              entryCost: cash,
              lastClose: buyBar.o,
            }
            cash = 0
            if (switching) switchCount++
          }
        }
      }
      // 风控卖单保留；成交失败的排名订单由收盘新排名更新。
      if (order.target != null || canSell) pending = null
    }

    // 3b 收盘：更新持仓估值 + 止损/止盈（可选）+ 重新打分决策
    if (held) {
      const prep = byCode.get(held.code)
      const i = prep?.dateIdx.get(d)
      if (prep && i != null) {
        const bar = prep.s.bars[i]
        if (canMark(bar)) held.lastClose = bar.c
        const reason: string | null = pending ? null : riskExit(held, bar, i, opts)
        if (reason) pending = { target: null, reason }
      }
    }

    // 3c 横截面打分（仅在无待办动作时决策）
    if (!pending) {
      const eligible: string[] = []
      const raw: Record<string, { bias: number; slope: number; efficiency: number }> = Object.create(null)
      for (const p of prepared) {
        const i = p.factorIdx.get(d)
        if (i == null || i < historyN - 1) continue
        const f = p.series[i]
        if (!isNum(f.bias) || !isNum(f.slope) || !isNum(f.efficiency)) continue
        eligible.push(p.s.code)
        raw[p.s.code] = { bias: f.bias, slope: f.slope, efficiency: f.efficiency }
      }

      const { scores, challenger } = scoreCrossSection(eligible, raw, cfg.weights)

      const incumbent: string | null = held ? held.code : null
      let action: RotationLogEntry['action'] = incumbent == null ? 'flat' : 'hold'
      if (challenger != null) {
        if (incumbent == null) {
          action = 'buy'
          pending = { target: challenger, reason: '轮动建仓' }
        } else if (incumbent === challenger) {
          action = 'hold'
        } else if (
          scores[incumbent] != null &&
          !(scores[challenger] > scores[incumbent] * cfg.rebalanceThreshold)
        ) {
          action = 'hold'
        } else {
          action = 'switch'
          pending = { target: challenger, reason: '轮动换仓' }
        }
      }
      rotation.push({ d, eligible, scores, challenger, action, incumbent })
    }

    // 3d 收盘估值
    let eq = cash
    if (held) eq += held.shares * held.lastClose
    equity.push({ d, v: netValue(eq, initialCash), bench: benchMap.get(d) ?? null })
  }

  // 4) 期末结算：持仓没有可成交的终日收盘时保留估值。
  const lastDay = calendar[calendar.length - 1] ?? 0
  if (held) {
    const prep = byCode.get(held.code)
    const i = prep?.dateIdx.get(lastDay)
    if (prep && i != null && canMark(prep.s.bars[i])) {
      closeTrade(held, prep.s.bars[i].c, lastDay, '期末清算', i)
      held = null
    }
  }
  if (equity.length > 0) {
    equity[equity.length - 1] = {
      d: lastDay,
      v: netValue(cash + (held ? held.shares * held.lastClose : 0), initialCash),
      bench: benchMap.get(lastDay) ?? null,
    }
  }

  // 5) 回撤序列与指标（与 engine.ts 同一套定义）
  return {
    metrics: computeMetrics(equity, trades, initialCash),
    equity,
    drawdown: computeDrawdown(equity),
    trades: displayTrades(trades),
    strategyId: 'rotation',
    label: `横截面轮动 · ${prepared.length} 只池 · 阈值 ${cfg.rebalanceThreshold}`,
    params: {},
    options: opts,
    stockCount: prepared.length,
    elapsedMs: Math.round(performance.now() - t0),
    rotation,
    switchCount,
  }
}
/**
 * 横截面打分（纯函数，供轮动引擎与交叉验证脚本共用）。
 *
 * 对 eligible 内的标的，三个因子各自做总体标准差 Z-Score（ddof=0；标准差为 0 时 z=0），
 * 再按 weights 加权求和。挑战者 = 综合分最大者，并列时取 eligible 中先出现者
 * （eligible 由池顺序生成，对应原作 Python dict 保序 + max() 行为）。
 */
export function scoreCrossSection(
  eligible: string[],
  raw: Record<string, { bias: number; slope: number; efficiency: number }>,
  weights: RotationWeights,
): { scores: Record<string, number>; challenger: string | null } {
  const scores: Record<string, number> = Object.create(null)
  let challenger: string | null = null
  if (eligible.length === 0) return { scores: {}, challenger }

  const keys: (keyof RotationWeights)[] = ['bias', 'slope', 'efficiency']
  const zByKey: Record<string, Record<string, number>> = {}
  for (const k of keys) {
    const vals = eligible.map((c) => raw[c][k])
    const mean = vals.reduce((a, b) => a + b, 0) / vals.length
    const variance = vals.reduce((a, b) => a + (b - mean) * (b - mean), 0) / vals.length
    const std = Math.sqrt(variance)
    const z: Record<string, number> = Object.create(null)
    for (const c of eligible) z[c] = std > 0 ? (raw[c][k] - mean) / std : 0
    zByKey[k] = z
  }

  let best = -Infinity
  for (const c of eligible) {
    const sc =
      weights.bias * zByKey.bias[c] +
      weights.slope * zByKey.slope[c] +
      weights.efficiency * zByKey.efficiency[c]
    scores[c] = sc
    if (sc > best) {
      best = sc
      challenger = c
    }
  }
  return { scores: { ...scores }, challenger }
}
