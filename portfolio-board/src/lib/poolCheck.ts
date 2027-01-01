import { countOrNull, isRecord } from './screener'
import { validDate } from './validation'

type Region = {
  market: 'HK' | 'US'
  expected: number
  stocks: number
  current: number
  last: number | null
  index: number | null
}

function region(value:unknown, expected:unknown, market:Region['market']):Region | null {
  if (!isRecord(value) || !validDate(expected) || value.expected!==expected) return null
  const stocks=countOrNull(value.stocks), current=countOrNull(value.current)
  const {last,index}=value
  if (stocks===null || current===null || current>stocks || (last!==null && !validDate(last))
      || (index!==null && !validDate(index)) || (last!==null && last>expected)
      || (index!==null && index>expected) || (last===expected)!==(current>0)
      || (!stocks && last!==null)) return null
  return {market,expected,stocks,current,last,index}
}

/** Only use a dated check from this tracking response. No estimated or local pool dates. */
export function readPoolCheck(tracking:unknown) {
  if (!isRecord(tracking) || !isRecord(tracking.history_refresh) || !isRecord(tracking.settled_through)) return null
  const v=tracking.history_refresh.hygiene
  if (!isRecord(v) || v.version!==1 || !isRecord(v.markets) || !isRecord(v.sha256)
      || (v.status!=='available' && v.status!=='partial')) return null
  const hk=region(v.markets.HK,tracking.settled_through.HK,'HK')
  const us=region(v.markets.US,tracking.settled_through.US,'US')
  const series=countOrNull(v.series), bars=countOrNull(v.bars), splits=countOrNull(v.split_symbols)
  const spikes=countOrNull(v.single_day_spikes), jumps=countOrNull(v.intraday_moves), errors=countOrNull(v.violations)
  if (!hk || !us || !series || bars===null || bars<series || splits===null || splits>series
      || spikes===null || jumps===null || errors===null || !Array.isArray(v.split_codes)
      || v.split_codes.length!==splits || new Set(v.split_codes).size!==splits
      || v.split_codes.some(code=>typeof code!=='string'|| !/^(?:(?:US|HK)\.[A-Z0-9.-]{1,31}|[A-Z0-9^]{1,12})$/.test(code))) return null
  const hashes=v.sha256
  const known=['hk.json','us.json','index.json']
  if (!Object.keys(hashes).length || Object.keys(hashes).some(name=>!known.includes(name)
      || typeof hashes[name]!=='string' || !/^[0-9a-f]{64}$/.test(hashes[name] as string))) return null
  if (v.status==='available' && (known.some(name=>!hashes[name]) || hk.stocks+us.stocks+2!==series)) return null
  const markets=[hk,us]
  return {series,bars,splits,codes:v.split_codes as string[],spikes,jumps,errors,markets,
    issues:!!(splits||spikes||errors),partial:v.status==='partial',
    late:markets.some(r=>r.last!==r.expected || r.index!==r.expected || r.current!==r.stocks)}
}
