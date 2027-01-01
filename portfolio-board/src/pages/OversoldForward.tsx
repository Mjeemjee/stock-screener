import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { ArrowLeft, ArrowRight, Download, RefreshCw } from 'lucide-react'
import AppShell from '@/components/AppShell'
import { dataUrl } from '@/lib/dataSource'
import { formatFetchError } from '@/lib/tracking'
import {
  attempts, day, isStudy, openingChecks, observationChanges, options, position, reasons, relative, signed, sources, variants,
  type Amount, type Book, type Candidate, type Key, type Leg, type Period, type Signal, type Study,
} from '@/lib/oversoldForward'
import './OversoldForward.css'

const file = 'oversold_forward.json'
const usd = new Intl.NumberFormat('zh-CN', { currency: 'USD', style: 'currency', currencyDisplay: 'narrowSymbol' })
const time = new Intl.DateTimeFormat('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false, timeZone: 'Asia/Hong_Kong' })
const cash = (n: Amount) => n === null ? '—' : usd.format(n)
const px = (n: Amount) => n === null ? '—' : n.toFixed(3)
const when = (s: string) => time.format(new Date(s))
const code = (s: string) => s.slice(3)
const chart = (s: string) => '/stock/' + encodeURIComponent(s) + '?from=oversold'
const states = { planned: '等待开盘', holding: '持有中 · 估算', missing: '缺价待核', closed: '已到期' }
function Gain({ value, points }: { value: Amount; points?: boolean }) {
  return <span className={value === null || Math.abs(value) < 0.005 ? '' : value > 0 ? 'of-positive' : 'of-negative'}>
    {signed(value, points ? ' 点' : '%')}</span>
}

function Names({ items, none = '没有符合条件的股票' }: { items: string[] | null; none?: string }) {
  if (!items?.length) return <span className="of-note">{items === null ? '缺资料，无法确定前十名' : none}</span>
  return <div className="of-names">{items.map(s => <Link key={s} to={chart(s)}>{code(s)}</Link>)}</div>
}

function why(s: Signal, key: Candidate) {
  const items = s[variants[key].field]
  if (!s.candidate_count) return '这次原版没有选出美股。'
  if (items === null) return '有些股票缺少资料，可能影响排名。这次不补选。'
  if (key !== 'S20' && s.draw_pct !== null && s.draw_pct < 3)
    return 'SPY 离近 21 日收盘高点只跌了 ' + s.draw_pct.toFixed(2) + '%，还没到 3% 的门槛。'
  if (!items.length) return key === 'S20' ? '还没有股票满足企稳条件。' : '没有股票同时通过企稳、跌幅和公告检查。'
  return '本次有 ' + (key === 'S20' ? s.steady_count : s.combo_count) + ' 只通过，按原排名取前 ' + items.length + ' 只。'
}

function Allocation({ r, id, onSelect }: { r: Study; id: Candidate; onSelect: () => void }) {
  const book = r.accounts[id]
  const { live, last, state, waiting, idle, missing, exposure, left } = position(r, id)
  const latest = r.signals.at(-1)
  const plan = (r.start ?? Infinity) > r.through || live?.state === 'planned'
  const blocked = !latest || missing
  const stocks = left.map(l => l.code)
  return <section className="of-lane">
    <div className="of-row"><h2>{variants[id].name}{id === 'SM60' && '组合'}</h2><span className="of-status">{state}</span></div>
    <p className="of-intro">{live ? (plan ? '预计 ' : '从 ') + day(live.entry) + ' 开盘买入 ' + stocks.length + ' 只，' + day(live.exit) + ' 开盘到期。' :
      waiting && last ? '最早 ' + day(last.eligible) + ' 再按新名单买入。' :
      latest ? why(latest, id) : '从下一份完整的美股超跌名单开始。'}</p>
    <div className="of-band" role="img" aria-label={blocked ? '本次未确定股票仓位' : '股票占 ' + exposure + '%，' + idle + ' 占 ' + (100 - exposure) + '%'}>
      {Array.from({ length: 10 }, (_, i) => <i key={i} className={blocked ? 'of-none' : i * 10 < exposure ? 'of-stock' : idle === 'SPY' ? 'of-index' : 'of-cash'} />)}
    </div>
    <p className="of-split">{blocked ? '没有可用的股票分配方案' : <>
      <b>{plan ? '计划' : '目标'}股票 {exposure}%</b><span>{idle} {100 - exposure}%</span></>}</p>
    {live ? <Names items={stocks} /> : <p className="of-note">{missing ? '资料不齐，本次不计成绩。' :
      !latest ? '仅做模拟，无真实订单。' : id === 'S20' ? '空档保留现金，不计利息。' :
      '未分给股票的钱放在 SPY，跟随大盘。'}</p>}
    <div className="of-foot">
      <span>完整到期 <b>{book.completed}</b> 期{book.unknown > 0 && ' · 缺价 ' + book.unknown + ' 期'}</span>
      <button type="button" onClick={onSelect} aria-label={'查看' + variants[id].name + '的账本'}>查看账本 <ArrowRight size={15} /></button>
    </div>
  </section>
}

function TradeTable({ rows, title, p }: { rows: Leg[]; title: string; p: Period }) {
  const done = p.as_of === p.exit
  return <div className="of-scroll" role="region" aria-label={title} tabIndex={0}>
    <table>
      <caption>{title}</caption>
      <thead><tr><th>代码</th><th>初始占比</th><th>买入开盘</th><th>{done ? '卖出开盘' : '估值开盘'}</th>
        <th>费前涨跌</th><th>价格来源</th></tr></thead>
      <tbody>{rows.map(row => <tr key={row.code}>
        <th scope="row">{row.code === 'US.SPY' ? 'SPY' : <Link to={chart(row.code)}>{code(row.code)}</Link>}</th>
        <td>{Number(row.weight_pct.toFixed(2))}%</td>
        <td>{px(row.entry)}{row.raw_entry !== null && row.entry !== row.raw_entry && <small>首次登记 {px(row.raw_entry)}</small>}</td>
        <td>{px(row.exit)}</td><td><Gain value={row.gross_pct} /></td>
        <td>{row.source ? row.source === 'yahoo_adjusted' ? 'Yahoo 复权' : '腾讯前复权' : '—'}</td>
      </tr>)}</tbody>
    </table>
  </div>
}

function Round({ p, name, wait }: { p: Period; name: string; wait: number }) {
  const pending = p.state === 'planned'
  const done = p.as_of === p.exit
  return <div className="of-round">
    <div className="of-rail">
      <div><span>计划买入</span><b>{day(p.entry)}</b></div>
      <div><span>{done ? '最后估值' : '最近估值'}</span><b>{p.as_of ? day(p.as_of) : '等待开盘'}</b></div>
      <div><span>计划卖出</span><b>{day(p.exit)}</b></div>
    </div>
    {wait > 0 && <p className="of-note">这笔到期后，最早 {day(p.eligible)} 才能按新名单再买。</p>}
    {!!p.missing.length && <p className="of-warn">缺少 {p.missing.map(code).join('、')} 的价格，暂不计入完整对照。没有用其他股票补位。</p>}
    {pending ? <p className="of-note">名单已经锁定。等买入日收盘后，才能用已确认的开盘价记账。</p> : <>
      <p className="of-note">单独拿 1 万美元做这笔模拟，买卖各算一次费用。{!done && '按最近已收盘交易日的开盘价估算卖出，未计入已到期成绩。'}</p>
      <div className="of-scroll" tabIndex={0} role="region" aria-label="同一笔资金的收益">
        <table><thead><tr><th>同期对照</th><th>净收益</th><th>费用</th><th>新版领先</th></tr></thead><tbody>
          <tr><th>{name}</th><td><Gain value={p.portfolio.return_pct} /></td><td>{cash(p.portfolio.fees)}</td><td>—</td></tr>
          <tr><th>同日原版</th><td><Gain value={p.original.return_pct} /></td><td>{cash(p.original.fees)}</td><td><Gain value={p.gap_base} points /></td></tr>
          <tr><th>SPY</th><td><Gain value={p.spy_pct} /></td><td>不扣费</td><td><Gain value={p.gap_spy} points /></td></tr>
        </tbody></table>
      </div>
      <p className="of-note">SPY 同期复权开盘价　{px(p.spy_entry)} → {px(p.spy_exit)} 美元。领先为负表示落后。</p>
    </>}
    <TradeTable rows={p.portfolio.legs} title={name + ' · 模拟持仓'} p={p} />
    <details><summary>对照的原版买了哪些股票</summary>
      <TradeTable rows={p.original.legs} title="同日、同只数、同仓位的原版" p={p} /></details>
    <p className="of-note">价格单位为美元。每只股票的买入价和卖出价取自同一份复权行情。首次登记的未调整价格另列。当天重跑只补缺价，换一天后才重新估值。点击代码可查看个股记录。</p>
  </div>
}


function TrackRecord({ r, id }: { r: Study; id: Candidate }) {
  const b = r.accounts[id]
  const all = b.periods
  const [picked, setPicked] = useState('')
  const p = all.find(p => p.snapshot === picked) ?? all.at(-1)
  const v = variants[id]
  const baseline = r.accounts[v.base]
  const total = b.completed
  const misses = b.log.filter(s => s === 'unknown').length
  const tickerCounts = new Map<string, number>()
  for (const period of all) for (const { code } of period.portfolio.legs)
    if (code !== 'US.SPY') tickerCounts.set(code, (tickerCounts.get(code) ?? 0) + 1)
  const repeated = [...tickerCounts].filter(([, n]) => n > 1).sort((a, b) => b[1] - a[1])
  return <div className="of-body">
    <div className="of-grid">
      <div>
        <h3>有几次同时跑赢了两边？</h3>
        {total ? <p className="of-score"><strong>{b.beat_both}</strong> / {total} 期同时胜过原版和 SPY</p>
          : <p className="of-score">还没有完整到期的对照</p>}
        <p className="of-note">{total > 0 && '胜原版 ' + b.beat_original + ' 期，胜 SPY ' + b.beat_spy + ' 期。'}
          {total < r.rules.paired_min ? '先积累 ' + r.rules.paired_min + ' 期不重叠的成绩，再检查表现。' : '已达到初步复核期数，还要检查不同年份、费用和回撤。'}
          期数达标也不能保证以后能赢。</p>
        <p className="of-note">同一个账户只在上一笔到期后才接下一笔。{v.wait > 0 && '这一版还要多等 5 个交易日。'}
          {all.length > 0 && '当前共 ' + all.length + ' 笔计划，其中缺价 ' + b.unknown + ' 笔。'}</p>
        {misses > 0 && <p className="of-warn">有 {misses} 次可开仓时资料不齐，跳过并维持{v.horizon === 20 ? '现金' : ' SPY'}。账户包含这些空档，不能当作完整选股结果。</p>}
        {!!repeated.length && <p className="of-note">重复入选最多的股票　{repeated.slice(0, 5).map(([s, n]) => code(s) + ' × ' + n).join('、')}。不同期仍可能受同一公司影响。</p>}
      </div>
      <div className="of-rule">
        <h3>{v.name}怎样挑股票？</h3>
        <p>从网站当次的全部美股超跌候选中，保留连续两天收盘高于各自 5 日均价、均价走高，最近 3 次收盘都高于此前 10 日低点的股票。</p>
        {id !== 'S20' && <p>还要看 SPY 从近 21 次收盘高点回落至少 3%，个股同期也跌，跌幅不超过 SPY 的两倍。再查财报和风险公告。</p>}
        <p>按原排名最多取 10 只。{id === 'S20' ? '资金平均分，没选中就保留现金。' : '买入时每只占 10%，剩下的放在 SPY，持有期间比例会变化。'}</p>
      </div>
    </div>
    <div className="of-row of-heading"><h3>逐笔看买入、卖出和费用</h3>
      {p && <label>选择买入日 <select value={p.snapshot} onChange={e => setPicked(e.target.value)}>
        {[...all].reverse().map(x => <option key={x.snapshot} value={x.snapshot}>{day(x.entry)} · {states[x.state]}</option>)}
      </select></label>}</div>
    {p ? <Round p={p} name={v.name} wait={v.wait} /> :
      <p className="of-note">{r.signals.length ? why(r.signals.at(-1)!, id) : '正在等待首份新名单。'}
        目前没有股票交易，{id === 'S20' ? '现金' : '单独持有 SPY'}的表现不会记作选股胜场。</p>}
    <Balances r={r} id={id} baseline={baseline} />
  </div>
}

function Balances({ r, id, baseline }: { r: Study; id: Candidate; baseline: Book }) {
  const v = variants[id]
  const b = r.accounts[id]
  const started = r.start !== null && r.through >= r.start
  const normal = b.normal.return_pct
  const lines: [string, Book['normal'], Key | undefined][] = [
    [v.name, b.normal, id], ['同日原版', b.matched, undefined], ['原版自行轮换', baseline.normal, v.base],
    ['费用翻倍的新版', b.stress, undefined],
  ]
  const missing = [...new Set(lines.flatMap(([, a]) => a.missing))]
  return <section className="of-accounts">
    <h3>从同一笔 1 万美元出发</h3>
    <p className="of-note">{!started ? r.start ? '最早从 ' + day(r.start) + ' 的开盘开始，尚无可用估值。' : '等首份名单确定起始日。'
      : '从 ' + day(r.start) + ' 到 ' + day(r.through) + '，按开盘价估算全部卖出，含未到期持仓和空档。'}
      每个账户单独计算，金额单位为美元。</p>
    <div className="of-scroll" role="region" aria-label="各账户累计表现" tabIndex={0}>
      <table><thead><tr><th>账户</th><th>估算余额</th><th>累计收益</th><th>已扣费用</th><th>预计卖出费</th><th>已观察最大回撤</th></tr></thead><tbody>
        {lines.map(([name, a, key]) => <tr key={name}><th scope="row">{name}</th>
          <td>{cash(a.balance)}</td><td><Gain value={a.return_pct} /></td><td>{cash(a.paid_fees ?? null)}</td><td>{cash(a.estimated_sale_fee ?? null)}</td>
          <td>{key ? signed(r.risk[key].drawdown_pct) : '—'}</td></tr>)}
        <tr><th>持有 SPY</th><td>{cash(r.spy_pct === null ? null : r.rules.capital * (1 + r.spy_pct / 100))}</td>
          <td><Gain value={r.spy_pct} /></td><td>不扣费</td><td>不扣费</td><td>{signed(r.risk.SPY.drawdown_pct)}</td></tr>
      </tbody></table>
    </div>
    {started && (missing.length > 0 || r.spy_pct === null) && <p className="of-warn">缺少 {[...new Set([...missing, ...(r.spy_pct === null ? ['US.SPY'] : [])])].map(code).join('、')} 的价格，相关数字留空。</p>}
    {started && <p className="of-note">新版相对同日原版 <Gain value={relative(normal, b.matched.return_pct)} points />，相对 SPY <Gain value={relative(normal, r.spy_pct)} points />。1 点就是 1 个百分点。</p>}
    {r.index_prices && <p className="of-note">SPY 复权开盘价　{day(r.start)} 为 {px(r.index_prices.entry)} 美元，{day(r.through)} 为 {px(r.index_prices.mark)} 美元。数据来自 {r.index_prices.source === 'yahoo_adjusted' ? 'Yahoo' : '腾讯'}。</p>}
    <p className="of-note">估算余额已减去预计卖出费。预估金额随价格变化，只有真正模拟卖出时才记入已扣费用。</p>
    <p className="of-note">同日原版只替换名单，买入日、卖出日、只数和初始比例相同。自行轮换的原版按自己的名单接续，已经完整到期 {baseline.completed} 期。</p>
    <p className="of-note">模拟买卖每边扣 {(r.rules.cost_bps / 100).toFixed(2)}%，费用翻倍时每边扣 {(r.rules.stress_bps / 100).toFixed(2)}%。{id !== 'S20' && '连续持有的 SPY 只对增减部分收费。'}大盘对照使用含分红的 SPY，不另扣交易费。</p>
    <p className="of-note">回撤是从此前最高余额跌下来的幅度。只用网站当天首次记录的开盘估值，缺少的日期不插值，可能低估中途跌幅。新版记录 {r.risk[id].observed} 天，缺 {r.risk[id].missing_days} 天。原版缺 {r.risk[v.base].missing_days} 天，SPY 缺 {r.risk.SPY.missing_days} 天。</p>
  </section>
}


function History({ r }: { r: Study }) {
  const [choice, setChoice] = useState('')
  const at = r.signals.findIndex(x => x.snapshot === choice)
  const index = at < 0 ? r.signals.length - 1 : at
  const s = r.signals[index]
  if (!s) return null
  const columns = [
    ['原版超跌', s.base, 'B20'],
    ['20 日企稳', s.steady, 'S20'],
    ['60 日限仓组合', s.combo, 'SM60'],
  ] as const
  return <section className="of-history">
    <div className="of-row"><h2>每次选出了谁</h2>
      <label>确认时间（香港） <select value={s.snapshot} onChange={e => setChoice(e.target.value)}>
        {[...r.signals].reverse().map((v, i) => <option key={v.snapshot} value={v.snapshot}>{when(v.decided_at)} · 第 {r.signals.length - i} 份</option>)}
      </select></label>
    </div>
    <p className="of-note">{sources[s.source]} · 参考 {day(s.signal)} 收盘，最早 {day(s.entry)} 开盘买入。名单按当时资料锁定，持仓期间仍然记录新名单。</p>
    <div className="of-flow">{columns.map(([label, list, key]) => <div key={key}>
      <p><span>{label}</span><b>{list === null ? '待核' : list.length + ' 只'}</b></p>
      <Names items={list} />
      <small>{key === 'B20' ? '原版 20 日 · ' : ''}{reasons[r.accounts[key].log[index]]}</small>
      {key === 'SM60' && <small>多等 5 日版 · {reasons[r.accounts.SM60W.log[index]]}</small>}
    </div>)}</div>
    <p className="of-note">超跌候选 {s.candidate_count} 只 → 确认企稳 {s.steady_count} 只 → 组合条件通过 {s.combo_count} 只。每条规则先从全部候选中检查，再按原排名取前十。</p>
    {s.gaps.length > 0 && <p className="of-warn">存在资料缺口　{s.gaps.map(code).join('、')}。如影响前十名，整份对应名单留空，后面有资料也不回头改名单。</p>}
    <details><summary>查看筛选依据和这份名单的编号</summary>
      <p>SPY 近 21 日收盘高点日期为 {day(s.peak)}，回落 {s.draw_pct === null ? '未知' : s.draw_pct.toFixed(2) + '%'}。原版名单锁定于香港时间 {when(s.frozen_at)}，两套规则确认于 {when(s.decided_at)}。</p>
      <p>原版从靠近一年低点、满足市值和盈利条件的美股中筛选。组合还要求近期有可用的美国季报或年报，排除指定风险公告，以及业绩公告附近单日落后大盘至少 3 个百分点的股票。</p>
      <p>公告核查使用 SEC 披露数据。公开副本由 ZipLime 整理，分别核对
        <a href="https://huggingface.co/datasets/ZipLime/security-master">公司编号</a>、
        <a href="https://huggingface.co/datasets/ZipLime/company-fundamentals">定期财报</a>和
        <a href="https://huggingface.co/datasets/ZipLime/sec-8k-events">近期公告</a>。资料有发布时差，无法核实时会标出缺口。</p>
      <p>缺股价 {s.missing_quotes} 只，缺 SPY 行情影响 {s.counts.missing_spy ?? 0} 只，无法核实发行人或公告 {(s.counts.no_issuer ?? 0) + (s.counts.filing_unknown ?? 0)} 只，风险公告或业绩跌幅触发 {(s.counts.warning_filing ?? 0) + (s.counts.earnings_drop ?? 0)} 只。</p>
      <p>档案编号 <code>{s.snapshot}</code></p>
    </details>
  </section>
}

function PriceReview({ r }: { r: Study }) {
  const checks = openingChecks(r)
  const changes = observationChanges(r)
  const names = { S20: '20 日企稳', SM60: '60 日限仓', SM60W: '60 日限仓等 5 日',
    B20: '原版 20 日', B60: '原版 60 日', B60W: '原版 60 日等 5 日', SPY: 'SPY' }
  if (!checks.length && !changes.length) return null
  return <details className="of-warn of-review">
    <summary>{checks.length ? '有 ' + new Set(checks.map(c => c.code)).size + ' 只证券的买入价待核' : '本次补价与当日首次记录有差异'}
      <span>查看原因和明细</span></summary>
    {checks.length > 0 && <>
      <p>同一次买入，后来查到的价格有差异。分红、拆股或行情修订都可能造成差异。
        持有中先显示估值，到了卖出日仍核不清，相关整组成绩留空。</p>
      <ul>{checks.map(c => <li key={[c.code, c.entry, c.end].join('/')}>
        {c.code === 'US.SPY' ? 'SPY' : <Link to={chart(c.code)}>{code(c.code)}</Link>} · {day(c.entry)} 买入，首次登记 {px(c.initial)} 美元。
        截至 {day(c.end)}，{c.source === 'tencent_qfq' ? '腾讯' : 'Yahoo'} 的买入日参考价为 {px(c.current)} 美元。
        <strong>{c.final ? '已到期，等待核对' : '持有中，暂不计胜负'}</strong>
      </li>)}</ul>
    </>}
    {changes.length > 0 && <>
      <p>以下是同一天的两次记录。回撤保留最初观察，当前余额可以纳入后来补齐的价格。缺价显示为横线。</p>
      <ul>{changes.map(c => <li key={c.key}>{names[c.key]}　首次 {signed(c.before)}，当前 {signed(c.now)}</li>)}</ul>
    </>}
  </details>
}

function Dashboard({ r }: { r: Study }) {
  const [id, select] = useState<Candidate>('S20')
  const last = r.attempts.at(-1)
  const s = r.signals.at(-1)
  const waiting = (r.start ?? Infinity) > r.through
  const selectBook = (next: Candidate) => {
    select(next)
    document.getElementById('forward-book')?.focus()
  }
  return <>
    {last && !['recorded', 'settle'].includes(last.status) && <p className="of-warn" role="status">{attempts[last.status]}。已有名单继续按原计划记录。</p>}
    <div className="of-head">
      <div><p className="of-tag">美股 · 仅模拟 · 每个账户单独计时</p>
        <h2>{!s ? '等待第一份新名单' : waiting ? '名单已锁定，等待下次开盘' :
          !r.accounts.S20.completed && !r.accounts.SM60.completed ? '跟踪中，尚无完整到期对照' : '按到期成绩比较两套策略'}</h2>
        <p className="of-dates"><span>{r.signals.length} 份新名单</span>{r.start && <span>起算日 {day(r.start)}</span>}<span>已核对到 {day(r.through)} 收盘</span></p>
      </div>
      <div className="of-clock"><b>{when(r.generated_at)}</b><span>最近更新 · 香港时间</span></div>
    </div>
    {s?.source === 'nasdaq_directory' && <p className="of-origin">这份名单使用 Nasdaq 备用交易目录，覆盖范围较主表小。比较本期成绩时，两边使用同一批股票。</p>}
    <PriceReview r={r} />
    <div className="of-lanes"><Allocation r={r} id="S20" onSelect={() => selectBook('S20')} />
      <Allocation r={r} id="SM60" onSelect={() => selectBook('SM60')} /></div>
    <p className="of-hint">每格代表起始资金的 10%。两套策略都用网站实际选出的新名单，交易日按美东日期显示。60 日组合另记到期后多等 5 个交易日的对照。</p>
    <section id="forward-book" tabIndex={-1} aria-label="模拟账户明细" className="of-ledger">
      <div className="of-tabs" role="group" aria-label="切换模拟账户">{options.map(k => <button type="button" key={k} aria-pressed={id === k}
        onClick={() => select(k)}>{variants[k].name}</button>)}</div>
      <TrackRecord r={r} key={id} id={id} />
    </section>
    <History r={r} />
    <details className="of-history"><summary>最近更新记录 · 只记录当时可见的数据</summary>
      <p>扫描失败时继续结算以前的名单，不补做过去的选股。正式网站的排名和原有追踪保持独立。策略没有真实下单权限。</p>
      <ol>{r.attempts.slice(-12).reverse().map(a => <li key={a.at}>{when(a.at)}（香港） · {attempts[a.status]}</li>)}</ol>
    </details>
  </>
}

export default function OversoldForward() {
  const [r, setReport] = useState<Study>()
  const [error, setError] = useState('')
  const [refresh, retry] = useState(0)
  const [loading, setLoading] = useState(true)
  useEffect(() => {
    const controller = new AbortController()
    let stop = false
    const timeout = window.setTimeout(() => controller.abort(), 20000)
    setLoading(true)
    setError('')
    fetch(dataUrl(file), { cache: 'no-store', signal: controller.signal }).then(async response => {
      if (!response.ok) throw Error(response.status === 404 ? '模拟记录暂未发布。请在下次网站更新后刷新。' : '读取模拟记录失败，请刷新重试。')
      const data: unknown = await response.json()
      if (!isStudy(data)) throw Error('模拟记录不完整，暂时无法核算。请刷新重试。')
      if (!stop) setReport(data)
    }).catch(e => {
      if (!stop) setError(formatFetchError(e, { timedOut: controller.signal.aborted, fallback: '模拟记录读取失败，请刷新重试。' }))
    }).finally(() => { window.clearTimeout(timeout); if (!stop) setLoading(false) })
    return () => { stop = true; window.clearTimeout(timeout); controller.abort() }
  }, [refresh])
  return <AppShell title="超跌模拟跟踪">
    <div className="of-page tnum">
      <div className="of-row of-tools">
        <Link to="/tracking"><ArrowLeft size={15} /> 返回追踪</Link>
        <div>{r && <a download={file} href={dataUrl(file)}><Download size={15} /> 下载记录</a>}
          <button type="button" onClick={() => retry(n => n + 1)} disabled={loading}>
            <RefreshCw size={14} /> 刷新</button></div>
      </div>
      {loading && <p role="status" className="of-note">正在读取模拟账本…</p>}
      {error && <p role="alert" className="of-warn">{error}{r && ' 下方保留上次读取的记录。'}</p>}
      {r && <Dashboard r={r} />}
    </div>
  </AppShell>
}
