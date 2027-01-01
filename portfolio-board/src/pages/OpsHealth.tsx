import { useEffect, useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { AlertTriangle, ArrowRight, CircleAlert, RefreshCw } from 'lucide-react'
import AppShell from '@/components/AppShell'
import FundamentalsHealth from '@/components/FundamentalsHealth'
import LabCountdown from '@/components/LabCountdown'
import LabTabs from '@/components/LabTabs'
import { Button } from '@/components/ui/button'
import { isTrackingData } from '@/lib/tracking'
import { auditTracking } from '@/lib/trackingAudit'
import { dataUrl } from '@/lib/dataSource'
import { buildOpsSummary, OPS_SOURCES, type OpsSummary } from '@/lib/ops'
import { formatNumber, scanTimeInfo } from '@/lib/screener'
import { dateLabel } from '@/lib/validation'

const FOCUS = 'rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring'
const LINK_CLASS = `${FOCUS} inline-flex items-center gap-1 text-xs font-medium text-primary underline underline-offset-4`
const LEVELS = {
  blocker: { text: '阻塞', style: 'border-rose-200 bg-rose-50/70 text-rose-900', icon: CircleAlert },
  warning: { text: '预警', style: 'border-amber-200 bg-amber-50/70 text-amber-900', icon: AlertTriangle },
  monitor: { text: '观察', style: 'border-border bg-muted/50 text-foreground', icon: CircleAlert },
}
const SOURCE_STATES = { current: '近期更新', stale: '已陈旧', unavailable: '读取失败', unknown: '生成时间待核对', future: '生成时间待核对' }
const CALL_LABELS: Record<string, string> = {
  verified: '连接已核验', missing_key: '尚未配置', authentication_failed: '认证失败', unavailable: '连接不可用',
  model_unavailable: '模型不可用', unknown: '状态未公开', completed: '完成', incomplete: '未完成',
  failed: '失败', cancelled: '已取消', queued: '排队中', in_progress: '进行中', interrupted: '中断',
  input_too_large: '输入超限', http_error: 'HTTP 错误', response_limit: '响应超限', network_error: '网络错误',
  invalid_response: '响应格式异常', invalid_proposals: '候选格式异常',
  max_output_tokens: '达到输出上限', content_filter: '内容过滤', server_error: '服务异常',
  rate_limit_exceeded: '请求频率受限', invalid_prompt: '输入无效', timeout: '调用超时',
}
const BASKETS: Record<string, string> = { combined: '流动性＋动量', momentum: '纯动量', liquidity: '纯流动性' }
const number = (value: number | null) => value === null ? '—' : value.toLocaleString()
const value = (n: number | null, unit: string) => n === null ? '—' : `${formatNumber(n)}${unit}`
const time = (at: string | null) => at ? scanTimeInfo(at).display : '—'
const marketName = (market: string) => market === 'HK' ? '港股' : '美股'

function Jump({ to, children }: { to: string; children: ReactNode }) {
  return <Link to={to} className={LINK_CLASS}>{children}<ArrowRight aria-hidden="true" className="size-3.5" /></Link>
}

function Section({ id, title, action, children }: { id: string; title: string; action?: ReactNode; children: ReactNode }) {
  return <section id={id} aria-labelledby={`${id}-title`} className="min-w-0 space-y-3 border-t pt-4">
    <div className="flex flex-wrap items-baseline justify-between gap-2">
      <h2 id={`${id}-title`} className="text-base font-semibold">{title}</h2>{action}
    </div>
    {children}
  </section>
}

function Alerts({ triggers }: Pick<OpsSummary, 'triggers'>) {
  return <section aria-label="行动告警" className="space-y-2" aria-live="polite">
    <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
      <h2 className="text-base font-semibold">行动告警</h2>
      <p className="text-xs text-muted-foreground tnum">
        {(['blocker', 'warning', 'monitor'] as const).map(level => `${triggers.filter(t => t.severity === level).length} 项${LEVELS[level].text}`).join(' · ')}
      </p>
    </div>
    {!triggers.length ? <p className="rounded-md border bg-card p-3 text-sm">本轮未检出告警。</p> : <ul className="space-y-1.5">
      {triggers.map(trigger => {
        const { text, style, icon: Icon } = LEVELS[trigger.severity]
        return <li key={trigger.id} className={`flex items-start gap-2 rounded-md border px-3 py-2 text-xs ${style}`}>
          <Icon aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          <div className="min-w-0 flex-1 break-words leading-5">
            <span className="mr-2 font-medium">{text}</span><strong>{trigger.title}</strong>
            <span className="block sm:ml-2 sm:inline">{trigger.detail}</span>
          </div>
          {trigger.target.startsWith('#') ? <a href={trigger.target} onClick={event => {
            event.preventDefault()
            const section = document.getElementById(trigger.target.slice(1))
            section?.scrollIntoView({ block: 'center' })
            section?.querySelector('h2')?.focus({ preventScroll: true })
          }} className={`${FOCUS} shrink-0 py-0.5 underline underline-offset-4`}>看快照</a>
            : <Link to={trigger.target} className={`${FOCUS} shrink-0 py-0.5 underline underline-offset-4`}>查看详情</Link>}
        </li>
      })}
    </ul>}
  </section>
}

function TrackingStats({ stats, scope }: { stats: OpsSummary['trackingOverview']['overview'][number]['all']; scope?: string }) {
  return <div className="space-y-1.5 text-xs tnum">
    {scope && <p className="font-medium">{scope}</p>}
    <p className="text-muted-foreground">成熟 {stats.complete} · 缺证 {stats.missing} · 待到期 {stats.pending}</p>
    <div className="grid grid-cols-3 gap-2">
      <div><span className="block text-muted-foreground">净收益</span><span>{value(stats.net, '%')}</span></div>
      <div><span className="block text-muted-foreground">超额</span><Signed amount={stats.excess} /></div>
      <div><span className="block text-muted-foreground">重排差</span><Signed amount={stats.delta} /></div>
    </div>
  </div>
}

function Signed({ amount }: { amount: number | null }) {
  const style = amount !== null && amount > 0 ? 'font-semibold text-emerald-800'
    : amount !== null && amount < 0 ? 'text-rose-800' : 'text-muted-foreground'
  return <span className={`whitespace-nowrap ${style}`}>{amount !== null && amount > 0 ? '+' : ''}{value(amount, ' pp')}</span>
}

function PoolSection({ pool }: { pool: OpsSummary['pool'] }) {
  return <Section id="pool-check" title="回测行情和指数更新到哪天">
    {!pool ? <p className="text-sm text-muted-foreground">这份报告未提供可核对的日线记录。</p> : <>
      <p className="text-xs leading-5 text-muted-foreground tnum">发布前核对 {number(pool.series)} 条序列、{number(pool.bars)} 根日线。下表使用各地交易日期，比较的是同一市场最后一个已收盘的交易日。</p>
      <div className="grid gap-3 sm:grid-cols-2">{pool.markets.map(m=>
        <article key={m.market} className="rounded-md border bg-card p-3 text-sm tnum">
          <h3 className="flex flex-wrap items-center justify-between gap-2 font-medium">{marketName(m.market)}
            <span className="text-xs font-normal text-muted-foreground">结算至 {dateLabel(m.expected)}</span></h3>
          <dl className="mt-3 grid grid-cols-2 gap-2 text-xs leading-5">
            <div><dt className="text-muted-foreground">日线已跟上结算</dt>
              <dd className={m.current && m.current===m.stocks?'font-medium':'text-amber-800'}>{m.stocks?m.current+' / '+m.stocks+' 只':'暂无行情'}</dd>
              {m.last!==m.expected && <dd className="text-amber-800">最新 {m.last?dateLabel(m.last):'待核对'}</dd>}</div>
            <div><dt className="text-muted-foreground">{m.market==='HK'?'恒生指数':'标普 500'}</dt>
              <dd className={m.index===m.expected?'font-medium':'text-amber-800'}>{m.index?dateLabel(m.index):'缺少日线'}</dd>
              {m.index!==m.expected && <dd className="text-amber-800">指数待更新</dd>}</div>
          </dl>
        </article>)}</div>
      <p className={'text-xs leading-5 '+(pool.issues||pool.partial?'text-amber-800':'text-muted-foreground')}>
        {pool.partial && '只有部分文件可用。'}疑似拆并股 {pool.splits} 只{pool.codes.length?'（'+pool.codes.join('、')+'）':''}，异常尖峰 {pool.spikes} 处，日线格式或价格异常 {pool.errors} 处。
        {pool.jumps>0 && <>另有 {pool.jumps} 处大幅涨跌，需结合公告判断原因。</>}这项检查只覆盖回测池和指数，单笔模拟成交另行核对。
      </p>
    </>}
  </Section>
}

function TrackingSection({ data }: { data: OpsSummary['trackingOverview'] }) {
  const { archiveCount, prospectiveCount, version, overview, missingWindows, missingBenchmark, hotspots } = data
  return <Section id="tracking-overview" title="模拟追踪归因" action={<nav aria-label="追踪与验证" className="flex gap-4">
    <Jump to="/tracking">收益追踪</Jump><Jump to="/validation">验证口径</Jump>
  </nav>}>
    {version ? <p className="break-words text-xs text-muted-foreground tnum">
      {archiveCount} 次扫描留档 · {prospectiveCount} 次前向冻结 · 当前追踪版本 <code title={version}>{version.slice(0, 12)}</code>
    </p> : <p className="text-sm text-muted-foreground">当前快照没有可识别的前向策略版本。</p>}
    {missingWindows > 0 && <div className="rounded-md border bg-muted/30 p-3 text-xs leading-5">
      <p className="font-medium tnum">到期缺证 {missingWindows} 窗 · 其中基准缺价 {missingBenchmark} 窗</p>
      <p className="mt-2">其中 {data.eventOnly} 窗只涉及公司事件，另有 {data.unpriced} 窗仍要补行情或核对基准。同一期开盘的重复名单合并计算，部分持有期仍会重叠。</p>
      {!!data.companyEvents.length && <details className="mt-3">
        <summary className="cursor-pointer font-semibold">为什么停牌或并购要单独核对</summary>
        <p className="my-2 text-muted-foreground">旧代码可能已停牌，或已换成另一种证券。未经核实的卖出价会让人误判盈亏。这些组合继续留空，下面可查公司公告。同一窗口可能含多只股票。</p>
        <ul className="flex flex-wrap gap-3">{data.companyEvents.map(c=><li key={c.code}>
          <a className="underline underline-offset-4" href={c.filing} target="_blank" rel="noopener noreferrer">{c.code} · {c.periods} 窗</a>
        </li>)}</ul>
      </details>}
      {hotspots.length > 0 && <div className="mt-2 flex flex-wrap items-baseline gap-x-4 gap-y-1">
        <strong>需查开盘价</strong>
        <ol className="flex flex-wrap gap-x-4 gap-y-1 tnum">{hotspots.map(({ code, periods }) =>
          <li key={code}><span className="font-medium">{code}</span> {periods} 窗</li>)}</ol>
      </div>}
    </div>}
    {(data.conflicts>0 || data.receiptCount>0) && <p className="my-3 text-xs leading-5 text-muted-foreground">
      {data.conflicts>0 && <>另有 {data.distinctConflictCodes} 只股票的 {data.conflicts} 条买入记录与最新报价不一致，保留原价等待核对。不同组合可能持有同一只股票。</>}
      {data.receiptCount>0 && <>已通过独立行情复核 {data.receiptCount} 条买卖记录，原始开盘和分红见个股图表。</>}
    </p>}
    {data.reviews.length>0 && <details className="rounded-md border bg-card p-3 text-xs leading-5">
      <summary className="cursor-pointer font-medium">查看 {data.reviews.length} 条还需核对的旧成交</summary>
      <p className="my-2 text-muted-foreground">这些收益在早期已经记账，尚无完整的公司变动凭据。保留原数供核查。点击股票可查看当期记录。</p>
      <ul className="divide-y">{data.reviews.map(r=><li key={r.code+r.period} className="flex flex-wrap justify-between gap-2 py-2">
        <span className="w-full text-muted-foreground">选股时间（香港） {time(r.frozen)}</span>
        <Jump to={'/stock/'+r.code+'?period='+encodeURIComponent(r.period)}>{r.code} · {dateLabel(r.entry)} 至 {dateLabel(r.exit)} · {r.period.endsWith(':original')?'原排序':'最终排序'}</Jump>
        <a href={r.filing} target="_blank" rel="noopener noreferrer" className={LINK_CLASS}>公司公告</a>
        {r.dividend && <span className="w-full text-amber-800">这期还跨过除息日，需确认原收益是否反映分红。</span>}
      </li>)}</ul>
    </details>}
    {overview.length === 0 ? <p className="text-sm text-muted-foreground">暂无当前版本的 5／20 日前向窗口。</p> : <>
      <div className="grid gap-2 md:hidden">
        {overview.map(row => <article key={`${row.strategy}-${row.market}-${row.horizon}`} className="space-y-3 rounded-md border bg-card p-3">
          <h3 className="text-sm font-semibold">{row.name} · {marketName(row.market)} · {row.horizon} 日</h3>
          <TrackingStats stats={row.all} scope="全部成熟" />
          <div className="border-t pt-2"><TrackingStats stats={row.separated} scope="严格不重叠" /></div>
        </article>)}
      </div>
      <table aria-label="当前策略版本的 5 日和 20 日归因" className="hidden w-full table-fixed text-left md:table">
        <thead className="border-b bg-muted/40 text-xs text-muted-foreground"><tr>
          <th scope="col" className="w-1/4 p-3 font-medium">策略 / 市场 / 持有期</th>
          <th scope="col" className="p-3 font-medium">全部成熟</th>
          <th scope="col" className="p-3 font-medium">严格不重叠</th>
        </tr></thead>
        <tbody>{overview.map(row => <tr key={`${row.strategy}-${row.market}-${row.horizon}`} className="border-b align-top">
          <th scope="row" className="break-words p-3 text-sm font-medium">{row.name}
            <span className="mt-1 block text-xs font-normal text-muted-foreground tnum">{marketName(row.market)} · {row.horizon} 日</span>
          </th>
          <td className="p-3"><TrackingStats stats={row.all} /></td>
          <td className="p-3"><TrackingStats stats={row.separated} /></td>
        </tr>)}</tbody>
      </table>
    </>}
    <p className="text-xs leading-5 text-muted-foreground">按冻结信号和留档开盘价模拟，收益已扣费。重排差为所选篮子减原排序篮子，美股动量突破使用三因子重排。严格不重叠先固定排期，窗口缺证时整组收益留空。单组样本有限，重叠期次不可连乘，不重叠期也可能处于同一市场阶段。</p>
  </Section>
}

export default function OpsHealth() {
  const [summary, setSummary] = useState<OpsSummary | null>(null)
  const [loading, setLoading] = useState(true)
  const [request, setRequest] = useState(0)

  useEffect(() => {
    let active = true
    const controller = new AbortController()
    const timeout = window.setTimeout(() => controller.abort(), 15_000)
    setLoading(true)
    void Promise.allSettled(Object.entries(OPS_SOURCES).map(async ([key, file]) => {
      const response = await fetch(dataUrl(file), { cache: 'no-cache', signal: controller.signal })
      if (!response.ok) throw new Error('Public snapshot unavailable')
      const value: unknown = await response.json()
      if (key === 'tracking') {
        if (!isTrackingData(value)) throw new Error('Malformed tracking report')
        return [key, auditTracking(value)] as const
      }
      return [key, value] as const
    })).then(results => {
      if (!active) return
      setSummary(buildOpsSummary(Object.fromEntries(results.flatMap(result =>
        result.status === 'fulfilled' ? [result.value] : [])), Date.now()))
      setLoading(false)
    }).finally(() => window.clearTimeout(timeout))
    return () => { active = false; window.clearTimeout(timeout); controller.abort() }
  }, [request])

  return <AppShell title="运行闭环" subtitle="云端数据健康 · 实验室检查点 · 前向追踪">
    <LabTabs />
    <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
      <p className="text-xs text-muted-foreground tnum">巡检基准日 {summary?.referenceDay ?? '—'} · 香港时间</p>
      <Button variant="outline" size="sm" disabled={loading} onClick={() => setRequest(value => value + 1)}>
        <RefreshCw aria-hidden="true" className={loading ? 'motion-safe:animate-spin' : undefined} />{loading ? '正在读取快照' : '刷新公开快照'}
      </Button>
    </div>
    {loading && !summary && <p role="status" className="py-8 text-sm text-muted-foreground">正在读取七份公开快照…</p>}
    {summary && <div className="space-y-6">
      <Alerts triggers={summary.triggers} />
      <section id="scan-health" aria-labelledby="scan-health-title" className="space-y-3 border-t pt-4">
        <h2 id="scan-health-title" tabIndex={-1} className={`${FOCUS} w-fit text-base font-semibold`}>扫描与基本面</h2>
        <div className="grid gap-3 lg:grid-cols-3">
          <div className="min-w-0 rounded-md border bg-card p-4">
            <h3 className="text-sm font-semibold">本次扫描覆盖</h3>
            <dl className="mt-3 flex flex-wrap gap-x-5 gap-y-2 text-xs tnum">
              <div><dt className="text-muted-foreground">报价覆盖</dt><dd className="mt-1 text-sm font-semibold">{value(summary.scan.coveragePct, '%')}
                <span className="ml-1 text-xs font-normal text-muted-foreground">({number(summary.scan.received)} / {number(summary.scan.requested)})</span></dd></div>
              <div><dt className="text-muted-foreground">基础过滤后</dt><dd className="mt-1 text-sm">{number(summary.scan.afterFilter)}</dd></div>
              <div><dt className="text-muted-foreground">失败批次</dt><dd className="mt-1 text-sm">{number(summary.scan.failedBatches)}</dd></div>
            </dl>
          </div>
          {summary.scan.fundamentals.map(health => <FundamentalsHealth key={health.market} health={health} />)}
        </div>
        <dl aria-label="公开快照状态" className="grid grid-cols-2 gap-3 rounded-md border px-3 py-2 text-xs tnum sm:grid-cols-4 xl:grid-cols-7">
          {summary.sources.map(source => <div key={source.source}><dt className="font-medium">{source.label}</dt>
            <dd className={source.state === 'current' ? 'text-muted-foreground' : 'text-amber-800'}>
              {time(source.generatedAt)}<span className="block">{SOURCE_STATES[source.state]}</span>
            </dd></div>)}
        </dl>
      </section>
      <PoolSection pool={summary.pool} />
      <Section id="experimental-progress" title="两地跟踪进度" action={<Jump to="/lab/evolution">查看策略进化</Jump>}>
        <p className="text-xs text-muted-foreground">选股、结算和研究分开更新。扫描未完成时，旧名单仍会继续跟踪。</p>
        <div className="grid gap-3 sm:grid-cols-2">
          {summary.experiments.marketStatus.map(x=><article className="rounded-md border bg-card p-4 text-xs leading-6 tnum" key={x.m}>
            <h3 className="font-semibold text-sm">{x.label} <span className={x.missing?'text-amber-800':'text-muted-foreground'}>
              · {x.missing?'扫描缺失':x.state==='current'?'扫描通过':x.state==='retained'?'沿用已确认的名单':'待核查'}</span></h3>
            <p>上次成功扫描　{time(x.lastSuccess)}</p>
            <p>轮换实验　{x.stage??'暂无可信记录'}{x.ready!==null && <> · 已结算 {x.ready} / {x.decisions} 期</>}</p>
            <p>新公式　{x.generation && <>第 {x.generation} 代 · </>}{x.paid!==null && <>已结算 {x.paid} / 4 期 · </>}{x.formula??'尚未进入测试'}</p>
          </article>)}
        </div>
        <div className="flex flex-wrap justify-between gap-2 text-xs leading-5">
          <p>{summary.experiments.forward ? <>美股超跌模拟 · 结算至 {dateLabel(summary.experiments.forward.through)} · {summary.experiments.forward.signals} 份名单 · {summary.experiments.forward.last}</>:'美股超跌模拟暂时无法核验'}</p>
          <Jump to="/tracking/oversold">查看超跌模拟</Jump>
        </div>
      </Section>
      <Section id="lab-countdown" title="实验室检查点" action={<Jump to="/lab">查看参数分支</Jump>}>
        <p className="text-xs text-muted-foreground">按到期窗口推进 20／40／60 期检查点。已配对数反映可比较的窗口。</p>
        {summary.labCountdowns.length === 0 ? <p className="text-sm text-muted-foreground">当前快照暂无验证中的分支。</p>
          : <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{summary.labCountdowns.map(branch =>
            <article key={branch.id} className="space-y-2 rounded-md border bg-card p-3">
              <h3 className="break-words text-sm font-semibold">{marketName(branch.market)} · {branch.name}</h3>
              <p className="text-xs text-muted-foreground tnum">已配对 / 已到期 {number(branch.paired)} / {number(branch.due)} · 最差单期 {value(branch.worstPct, '%')}</p>
              <LabCountdown name={`${marketName(branch.market)} ${branch.name}`} countdown={branch} />
            </article>)}</div>}
      </Section>
      <Section id="long-horizon" title="长期 21 日验证" action={<Jump to="/lab/long-horizon">查看长期验证</Jump>}>
        <p className="text-xs text-muted-foreground tnum">{summary.longHorizon.cohorts} 个留档窗口 · {summary.longHorizon.due} 个到期 · {summary.longHorizon.blockers.length} 个缺证</p>
        {!summary.longHorizon.blockers.length ? <p className="text-sm text-muted-foreground">
          {summary.longHorizon.due ? '已到期窗口的数据齐全。' : '当前快照暂无到期窗口。'}
        </p> : <ul className="grid gap-3 sm:grid-cols-2">
          {summary.longHorizon.blockers.map((block, index) => <li key={block.id ?? index} className="space-y-1 rounded-md border border-rose-200 bg-rose-50/50 p-3 text-sm">
            <p className="font-semibold tnum">{marketName(block.market)} · 到期 {block.exit ? dateLabel(block.exit) : '—'}</p>
            <p className="break-words text-rose-900">{block.codes.length ? block.codes.join('、') : '快照未提供缺价代码'}</p>
            <p className="text-xs text-muted-foreground">{[...block.incomplete.map(key => BASKETS[key]), ...(block.benchmarkMissing ? ['基准'] : [])].join('、')}缺证
              {block.id && <code className="mt-1 block break-all">{block.id}</code>}</p>
          </li>)}
        </ul>}
      </Section>
      <Section id="factor-research" title="因子研究与 DeepSeek" action={<Jump to="/lab/research">查看因子研究</Jump>}>
        {!summary.researchStatus.parents.length ? <p className="text-sm text-muted-foreground">当前快照暂无因子父式。</p>
          : <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">{summary.researchStatus.parents.map(parent =>
            <li key={parent.id} className="space-y-1 rounded-md border bg-card p-3 text-xs tnum">
              <h3 className="text-sm font-semibold">{marketName(parent.market)} · {parent.name}</h3>
              <p className={parent.signalBlocked ? 'font-medium text-amber-800' : 'text-muted-foreground'}>
                触发率 {parent.signalRate === null ? '—' : value(parent.signalRate * 100, '%')}{parent.signalBlocked && ' · 低于 50% 门槛'}
              </p>
              <p className="text-muted-foreground">平均增量 <Signed amount={parent.meanDelta} /> · 下界 <Signed amount={parent.lowerDelta} /></p>
            </li>)}</ul>}
        <details className="rounded-md border bg-muted/30 p-3 text-xs">
          <summary className={`${FOCUS} cursor-pointer font-medium`}>DeepSeek · {CALL_LABELS[summary.researchStatus.deepSeek.connection]} · {summary.researchStatus.deepSeek.calls.length} 次留档调用</summary>
          <p className="mt-2 text-muted-foreground">连接核验 {time(summary.researchStatus.deepSeek.checkedAt)} · 调用额度 {number(summary.researchStatus.deepSeek.maxCalls)}</p>
          <ul className="mt-1 divide-y">{summary.researchStatus.deepSeek.calls.map((call, index) => {
            const details = [
              call.providerStatus && `服务端 ${CALL_LABELS[call.providerStatus]}`,
              call.abortReason && `中止原因 ${CALL_LABELS[call.abortReason]}`,
              call.attempts !== null && `尝试 ${call.attempts} 次`,
              call.maxOutputTokens !== null && `输出上限 ${number(call.maxOutputTokens)} tokens`,
              call.usage.inputTokens !== null && `输入 ${number(call.usage.inputTokens)} tokens`,
              call.usage.outputTokens !== null && `输出 ${number(call.usage.outputTokens)} tokens`,
              call.usage.totalTokens !== null && `总用量 ${number(call.usage.totalTokens)} tokens`,
            ].filter(Boolean)
            return <li key={index} className="flex flex-wrap gap-x-3 gap-y-1 py-2 tnum">
              <span>{time(call.at)}</span><strong>{CALL_LABELS[call.status]}</strong>
              <span className="text-muted-foreground">{details.join(' · ') || '暂无公开诊断'}</span>
            </li>
          })}</ul>
        </details>
      </Section>
      <TrackingSection data={summary.trackingOverview} />
    </div>}
  </AppShell>
}
