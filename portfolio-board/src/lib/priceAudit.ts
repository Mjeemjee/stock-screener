/** Check the summary shown to readers. The runner additionally replays the sealed history. */
export interface CashProof {
  source: 'yahoo_chart' | 'tencent_us_daily'
  symbol: string
  provider_symbol: string
  basis: 'raw_open_pair' | 'cash_adjusted_to_entry'
  currency: 'USD' | 'HKD'
  entry_date: number
  exit_date: number
  original_entry_price: number
  raw_entry_price: number
  raw_exit_price: number
  adjusted_entry: number
  adjusted_exit: number
  series_hash: string
  dividends: Array<{date:number, amount:number, previous_close:number}>
}

type Priced = { status?:unknown, entry_price?:unknown, exit_price?:unknown, return_pct?:unknown, price_evidence?:unknown }
const positive = (v:unknown):v is number => typeof v==='number' && Number.isFinite(v) && v>0
const keys = (v:object,names:string) => Object.keys(v).sort().join(' ')===names.split(' ').sort().join(' ')
const close = (v:number,w:number) => Number.isFinite(w) && Math.abs(v-w)<=1e-10*Math.max(1,Math.abs(w))

export function validPrice(h:Priced, code:unknown, start:unknown, end:unknown, cost:unknown, officialTracking=false) {
  if (h.price_evidence===undefined) return true
  if (!h.price_evidence || typeof h.price_evidence!=='object' || h.status!=='matured'
      || !positive(h.entry_price) || !positive(h.exit_price) || typeof h.return_pct!=='number'
      || !Number.isFinite(h.return_pct) || !positive(start) || !positive(end) || start>=end
      || typeof code!=='string' || typeof cost!=='number' || !Number.isFinite(cost) || cost<0 || cost>=10000) return false
  const p=h.price_evidence as CashProof | {symbol:string,basis:string,original_entry_price:number}
  if (!('source' in p)) return officialTracking && code==='US.BKH' && p.symbol==='US.HZN'
    && p.basis==='single_adjusted_series' && positive(p.original_entry_price)
  if (!keys(p,'source symbol provider_symbol basis original_entry_price raw_entry_price raw_exit_price adjusted_entry adjusted_exit currency entry_date exit_date dividends series_hash')
      || !['yahoo_chart','tencent_us_daily'].includes(p.source) || p.symbol!==code || p.entry_date!==start || p.exit_date!==end
      || !/^(HK\.\d{5}|US\.[A-Z0-9]+([.-][A-Z0-9]+)*)$/.test(code)
      || p.currency!==(code.startsWith('HK.')?'HKD':'USD')
      || (p.source==='tencent_us_daily' ?
        (!officialTracking || !/^US\.[A-Z][A-Z0-9]{0,9}$/.test(code) || p.basis!=='raw_open_pair'
          || ![code.slice(3)+'.N',code.slice(3)+'.OQ'].includes(p.provider_symbol)) :
        p.provider_symbol!==(code.startsWith('HK.')?String(Number(code.slice(3))).padStart(4,'0')+'.HK':code.slice(3).replaceAll('.','-')))
      || p.raw_entry_price!==h.entry_price || p.original_entry_price!==h.entry_price
      || !positive(p.adjusted_entry) || !positive(p.raw_exit_price) || p.adjusted_exit!==p.raw_exit_price
      || typeof p.series_hash!=='string' || !/^[0-9a-f]{64}$/.test(p.series_hash)
      || !Array.isArray(p.dividends) || p.dividends.length>60 ||
      p.basis!==(p.dividends.length?'cash_adjusted_to_entry':'raw_open_pair')) return false
  let factor=1, last=end+1
  for (const e of p.dividends.slice().reverse()) {
    if (!e || typeof e!=='object' || !keys(e,'date amount previous_close') || !Number.isSafeInteger(e.date)
        || e.date<=start || e.date>=last || !positive(e.amount) || !positive(e.previous_close)
        || e.amount>=e.previous_close) return false
    factor*=1-e.amount/e.previous_close
    last=e.date
  }
  const fee=cost/10000
  return close(p.adjusted_entry,h.entry_price*factor) && close(h.exit_price,p.raw_exit_price/factor)
    && Math.abs(h.return_pct-(h.exit_price/h.entry_price*(1-fee)/(1+fee)-1)*100)<=.00000051
}
