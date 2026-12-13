import { fundamentalsHealth, formatNumber, scanTimeInfo } from '@/lib/screener'

const STATUS = {
  available: '可用', unavailable: '核验不可用', intraday_reference: '盘中参考',
  not_applicable: '本期不适用', unknown: '快照未提供核验状态',
}
const REASONS: Record<string, string> = {
  not_covered: '来源未覆盖', stale_quote: '报价日期不符', invalid_report_period: '财报期间不符',
  missing_price_basis: '缺少价格核验字段', price_mismatch: '价格核对不符', source_error: '来源异常',
  calendar_error: '交易日历异常', intraday_reference: '盘中参考', unavailable: '核验不可用',
  missing_tencent_quote: '缺少腾讯报价', duplicate_tencent_quote: '腾讯报价重复',
}
const count = (n: number | null) => n === null ? '—' : n.toLocaleString()

export default function FundamentalsHealth({ health }: { health: ReturnType<typeof fundamentalsHealth> }) {
  const { market, state, mode, verifiedPct, verified, requested, candidates, dividends, matched,
    intradayCount, failures, source, fetchedAt, session, noCandidates } = health
  const denominator = market === 'HK' ? requested : candidates
  const title = market === 'HK' ? '港股 F10' : '美股 F10 双源'
  const caution = state === 'unavailable' || state === 'intraday_reference'
  return <section aria-label={title} className="min-w-0 rounded-md border bg-card p-4">
    <div className="flex flex-wrap items-baseline justify-between gap-2">
      <h3 className="text-sm font-semibold">{title}</h3>
      <span className={`text-xs font-medium ${caution ? 'text-amber-800' : 'text-muted-foreground'}`}>{STATUS[state]}</span>
    </div>
    {(state !== 'unknown' || verified !== null || verifiedPct !== null || matched !== null || failures.length > 0) && <>
      <dl className="mt-3 flex flex-wrap gap-x-5 gap-y-2 text-xs tnum">
        <div><dt className="text-muted-foreground">{market === 'US' ? '候选股核验率' : '港股核验率'}</dt>
          <dd className="mt-1 text-sm font-semibold">{verifiedPct === null ? '—' : `${formatNumber(verifiedPct)}%`}
            <span className="ml-1 text-xs font-normal text-muted-foreground">({count(verified)} / {count(denominator)})</span></dd></div>
        <div><dt className="text-muted-foreground">股息可用</dt><dd className="mt-1 text-sm">{count(dividends)}</dd></div>
        <div><dt className="text-muted-foreground">盘中参考</dt><dd className="mt-1 text-sm">{count(intradayCount)}</dd></div>
      </dl>
      {noCandidates && <p className="mt-2 text-xs text-muted-foreground">本期无符合预筛条件的候选股。</p>}
      {(state === 'intraday_reference' || mode === 'intraday_reference') && <p className="mt-2 text-xs leading-5 text-amber-800">盘中报价仅供参考。估值与股息须在收盘后核验。</p>}
      <p className="mt-2 break-words text-xs leading-5 text-muted-foreground">
        {source ?? '来源未记录'}{session && ` · 收盘交易日 ${session}`}{fetchedAt && ` · 采集 ${scanTimeInfo(fetchedAt).display}`}
        {market === 'HK' && matched !== null && ` · 来源匹配 ${count(matched)} / ${count(requested)}`}
      </p>
      {failures.length > 0 && <details className="mt-2 text-xs text-muted-foreground">
        <summary className="cursor-pointer rounded-sm focus-visible:outline-2 focus-visible:outline-ring">未核验原因</summary>
        <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 tnum">{failures.map(({ reason, count }) =>
          <li key={reason}>{REASONS[reason] ?? reason} {count.toLocaleString()}</li>)}</ul>
      </details>}
    </>}
  </section>
}
