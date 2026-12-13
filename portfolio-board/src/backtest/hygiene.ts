import type { Bar, StockSeries } from './types'

const validPrice = (price: number) => Number.isFinite(price) && price > 0

/** M17: dates of suspected scale changes in ascending daily bars. */
export function detectSplitJumps(candles: readonly Bar[]): number[] {
  const dates: number[] = []
  for (let i = 1; i < candles.length; i++) {
    const prev = candles[i - 1]
    const bar = candles[i]
    if (!validPrice(prev.c) || !validPrice(bar.o) || !validPrice(bar.c)) continue
    const up = Math.min(bar.o, bar.c) / prev.c >= 1.8
    const down = Math.max(bar.o, bar.c) / prev.c <= 0.55
    if (!up && !down) continue
    // Very wide, high-volume sessions can be news gaps instead.
    if (bar.h >= 1.5 * bar.l && bar.v > 10 * prev.v) continue
    dates.push(bar.d)
  }
  return dates
}

export function auditPoolHygiene(stocks: readonly StockSeries[]) {
  const samples: { code: string; date: number }[] = []
  for (const stock of stocks) {
    for (const date of detectSplitJumps(stock.bars)) samples.push({ code: stock.code, date })
  }
  samples.sort((a, b) => a.code.localeCompare(b.code) || a.date - b.date)
  const affectedCodes = [...new Set(samples.map(sample => sample.code))]
  return { totalStocks: stocks.length, affectedCodes, jumpCount: samples.length, samples }
}
