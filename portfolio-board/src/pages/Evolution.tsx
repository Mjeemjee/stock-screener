import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { ArrowUpRight, ArrowUp, ChevronDown, Check, RefreshCw, ArrowDownToLine } from 'lucide-react'
import AppShell from '@/components/AppShell'
import FormulaMining from '@/components/FormulaMining'
import LabTabs, { labLink, useLabMarket } from '@/components/LabTabs'
import { dataUrl } from '@/lib/dataSource'
import { formatFetchError } from '@/lib/tracking'
import { scanTimeInfo } from '@/lib/screener'
import {
  day, gates, isEvolution, meanings, names, pct, progress, reasons, stages,
  type Cycle, type Decision, type Evolution as Report, type Ledger, type Market, type Result,
} from '@/lib/evolution'
import './Evolution.css'

const file='evolution.json'
const actions='https://github.com/Mjeemjee/stock-screener/actions/workflows/daily.yml'
const marketName = { HK:'港股', US:'美股' }
const indexName = { HK:'恒生指数', US:'标普 500' }
const time = (at:string) => scanTimeInfo(at).display
const brief = (d:number) => day(d).slice(5).replace('-','/')
const delta = (n:number) => pct(n,' 个百分点')
const price = (n?:number) => n===undefined ? '—' : Number(n.toFixed(4)).toString()
const fields = {lab:'参数分支', research:'固定池研究', long_research:'长期验证'} as const
const alerts = ['failed','retained','unavailable','suspect','stale','coverage']
const explanations: Partial<Record<Ledger['stage'],string>> = {
  coverage:'至少 32 只股票要有连续 61 个交易日的可用行情。缺口会在下一次更新时重查。',
  failed:'本轮选股失败。仅更新能核实的过往成绩，不补造名单。',
  unavailable:'本市场未通过名录或快照检查。固定股票池可以独立查价，本次不新增模拟名单。',
  suspect:'这次信号未通过核验。保留旧名单，等待检查原始记录。',
  stale:'选股与结算使用的交易日不一致。本轮只保留已有记录。',
  retained:'固定池更新中断，沿用已验证的历史记录，等待下一次刷新。',
  duplicate:'本交易日已经记录过。同一天多跑几次也不会多算成绩。',
  settle:'本次仅更新已有记录。下一份新名单需要等正式扫描。',
  training:'至少要有 20 期完整的旧成绩，最新一笔还要多等 5 个交易日。',
  holding:'同一市场只模拟一笔持仓。等这期结束后才允许下一次入场。',
}

const anchors = {
  overview: '进度概览', training: '因子筛选', basket: '锁定名单',
  results: '模拟成绩', formulas: '看新公式怎么产生', records: '运行记录',
}
type Anchor = keyof typeof anchors
type Jump = (target: Anchor) => void
const compact: Record<Anchor, string> = {
  overview:'进度', training:'因子', basket:'名单', results:'成绩', formulas:'公式', records:'记录',
}
const sections=Object.keys(anchors) as Anchor[]
const reveal=(section:Anchor)=>{
  const destination=document.getElementById('ev-'+section)
  if(!destination) return
  destination.focus({preventScroll:true})
  if(section==='overview') window.scrollTo(0,0)
  else destination.scrollIntoView({block:'start'})
}

function ExperimentNav({jump}:{jump:Jump}) {
  const [active,mark]=useState<Anchor>('overview')
  useEffect(()=>{
    const nav=document.querySelector<HTMLElement>('.ev-jump')
    if(!nav) return
    const targets=sections.map(key=>({key,node:document.getElementById('ev-'+key)}))
    let frame=0
    const measure=()=>{
      frame=0
      const limit=(document.querySelector('.desk-mast')?.getBoundingClientRect().bottom ?? 0)+nav.offsetHeight+28
      const current=targets.filter(t=>t.node && t.node.getBoundingClientRect().top<=limit).at(-1)
      const end=window.scrollY+window.innerHeight>=document.documentElement.scrollHeight-4
      mark(end?'records':current?.key??'overview')
    }
    const schedule=()=>{ if(!frame) frame=requestAnimationFrame(measure) }
    measure()
    window.addEventListener('scroll',schedule,{passive:true})
    window.addEventListener('resize',schedule)
    return ()=>{
      window.removeEventListener('scroll',schedule)
      window.removeEventListener('resize',schedule)
      cancelAnimationFrame(frame)
    }
  },[])
  return <nav className="ev-jump" aria-label="实验导航">
    {sections.map(target=><button key={target} type="button" aria-label={anchors[target]}
      aria-current={active===target?'location':undefined} onClick={()=>jump(target)}>
      <span className="ev-long">{anchors[target]}</span><span className="ev-compact">{compact[target]}</span>
      {target==='formulas'&&<ChevronDown aria-hidden="true" size={14}/>}
    </button>)}
  </nav>
}

function Calendar({b,d}:{b:Ledger,d:Decision}) {
  const gaps = b.missing[d.id] ?? []
  const finished = !!b.results[d.id]
  const eligible = b.train_after && b.through >= b.train_after
  const step = !finished ? b.through < d.entry ? 0 : 1 : eligible ? -1 : 2
  const dates = [
    ['模拟买入',day(d.entry),'按当天开盘价记账'],
    ['到期核对',day(d.exit),finished?'已配齐股票和指数':gaps.length?'还缺 '+gaps.length+' 项行情':'扣除双边费用再比较'],
    ['最早用于选规则',b.train_after?day(b.train_after):'再等 5 个交易日',
      eligible?(finished?'有资格参与后续筛选':'仍须补齐本期价格'):'留出 5 个交易日间隔'],
  ]
  return <aside className="ev-calendar" aria-label="最近一份模拟名单的时间表">
    <div><b>第 {b.decisions.length} 期</b><span>按当地交易日排期，收齐行情后更新</span></div>
    <ol>{dates.map(([title,date,help],i)=><li key={title} aria-current={i===step?'step':undefined}>
      <span>{title}</span><strong>{date}</strong><small>{help}</small>
    </li>)}</ol>
    {gaps.length>0&&<p>缺少 {gaps.slice(0,5).join('、')}{gaps.length>5?' 等':''}。继续补查原定日期，保留整期记录。</p>}
  </aside>
}

function Picture({b,m,jump}:{b:Ledger,m:Market,jump:Jump}) {
  const p = progress(b), c = b.cycles.at(-1), d = b.decisions.at(-1)
  const focus = alerts.includes(b.stage) ? 0 : !c ? 1 : !d ? 2 : b.results[d.id] ? 4 : b.through<d.entry ? 2 : 3
  const steps: [string,string,Anchor][] = [
    ['检查行情',b.valid+' / '+b.total+' 只','records'],
    ['挑选因子',c ? '已比较 '+c.candidates.length+' 项':'等待样本','training'],
    ['锁定名单',d?d.selected.length+' 只等权':'等待新扫描','basket'],
    ['模拟持有',d ? brief(d.entry)+' → '+brief(d.exit):'5 个交易日','basket'],
    ['复盘再选',p.complete?p.complete+' 期已结算':'等待新成绩','results'],
  ]
  return <section className="ev-lead" aria-label="研究进展" id="ev-overview" tabIndex={-1}>
    <div className="ev-heading">
      <div>
        <p className="ev-eyebrow">{marketName[m]}研究池　·　{c?'第 '+b.cycles.length+' 轮筛选':'准备中'}</p>
        <h2>{c ? names[c.pick]:'收集历史样本'}</h2>
        <p>{c ? meanings[c.pick]:'先收集可核实的价格，再比较新线索。'}</p>
      </div>
      <div className="ev-meter">
        <span>{p.review?'待人工复核':p.target?'已结算期数':'三次预定复核已结束'}</span>
        <div><strong>{p.ready}</strong>{p.target && <> / {p.target}</>} 期</div>
        {p.target && <progress aria-label="复核所需的已结算期数" max={p.target} value={p.ready}/>}
        <small>{p.gaps?'另有 '+p.gaps+' 期缺价，暂缓判断':p.review?'只提出复核，不会自动改规则':p.target?'满 '+p.target+' 期复核，同账户持仓期不重叠':'继续记账，保留原有结论'}</small>
      </div>
    </div>
    <ol className="ev-flow" aria-label="进化步骤">
      {steps.map(([title,desc,target],i)=><li key={title} aria-current={i===focus?'step':undefined} className={i<focus?'ev-past':''}>
        <button type="button" aria-label={title+' · '+desc} onClick={()=>jump(target)} title={'查看'+anchors[target]}>
          <i aria-hidden="true">{i<focus?<Check size={13}/>:i+1}</i>
          <span><strong>{title}</strong><small>{desc}</small></span>
        </button>
      </li>)}
    </ol>
    <div className="ev-step-detail">{steps[focus][0]}　{steps[focus][1]}</div>
    {d&&<Calendar b={b} d={d}/>}
    <div className={alerts.includes(b.stage)?'ev-note ev-warn':'ev-note'}>
      <strong>{stages[b.stage]}</strong>
      <span>{explanations[b.stage]??(d?.changed?'名单已固定。每边扣 0.15% 费用，到期再与同期对照比较。':'本期没有改变持仓，记入整体成绩，不算新因子的独立胜利。')}</span>
    </div>
  </section>
}

function Training({b}:{b:Ledger}) {
  const [pin,choose]=useState('')
  const c=b.cycles.find(v=>v.id===pin)??b.cycles.at(-1)
  if (!c) return <section className="ev-block" id="ev-training" tabIndex={-1}><h2>还没有满足要求的训练窗口</h2><p>会继续积累结果，缺价和未到期的记录不能用于挑选因子。</p></section>
  return <section className="ev-block" id="ev-training" tabIndex={-1}>
    <div className="ev-row"><h2>因子筛选依据</h2>
      {b.cycles.length>1 && <label>筛选记录 <select value={c.id} onChange={e=>choose(e.target.value)}>
        {b.cycles.map((item,i)=><option key={item.id} value={item.id}>第 {i+1} 轮 · {day(item.session)}</option>).reverse()}
      </select></label>}
    </div>
    <p>{day(c.start)} 至 {day(c.end)} 共 20 期历史样本，其中 <b>{c.independent} 期</b>持仓区间互不重叠。下表用于筛选，后续模拟成绩单独计算。</p>
    <Candidates c={c}/>
    <Sensitivity c={c}/>
    <details><summary>怎么算入选，下一轮又怎么变</summary>
      <ol className="ev-list">
        <li>按原超跌研究的连续评分选出 10 只作对照。新线索与原评分各占一半，也选 10 只。用同一天、同样费用比较两份名单。</li>
        <li>20 期中至少 10 期真的换股。新线索要有正改善，排序与未来收益的平均相关性要高于 0.02，与已有排序的相似度要低于 0.85。重复名单只留一份。</li>
        <li>挑选通过检查且平均改善最大的方案。没有合适的就维持对照。首期新成绩结算后再隔 5 个交易日，才可加入 4 个双因子组合。组合还要超过各自两个单项。</li>
        <li>两次筛选至少相隔 7 个自然日，还要有更新的完整结果。每轮重新取最近 20 期，最新结果再隔 5 个交易日才用。旧名单保持不变。</li>
      </ol>
      <p>本轮锁定于 {time(c.at)}。{c.generation===1?'当前比较 4 个单因子。':'当前比较 4 个单因子和 4 个组合。'} 这里评估的是整套轮换方法，某个因子被选中一次还不能说明它长期有效。</p>
    </details>
  </section>
}

function Sensitivity({c}:{c:Cycle}) {
  const x=c.diagnostic
  if (!x || c.pick==='control' || x.code===null || x.share===null || x.without===null) return null
  const fragile = x.without <= 0 || (x.worst!==null && x.worst<=0)
  return <div className="ev-sensitivity">
    <h3>历史优势对个股和时段的依赖</h3>
    <p>训练时每期平均比同数量对照多 {x.delta.toFixed(2)} 个百分点。下表分别去掉影响最大的股票和时段，检查历史优势还能保留多少。</p>
    <div className="ev-split">
      <div><span>去掉一只股票的影响</span><b>{delta(x.without)}</b>
        <small>{x.code} 贡献了 {(x.share*100).toFixed(1)}% 的优势。两边对应资金都保留为现金，避开下跌也算贡献。</small></div>
      {x.entry!==null && x.exit!==null && x.worst!==null && <div>
        <span>去掉最敏感的一段时间</span><b>{delta(x.worst)}</b>
        <small>剔除与 {day(x.entry)} 至 {day(x.exit)} 重叠的持仓期。余下 {x.remaining} 期之间仍可能重叠。</small>
      </div>}
    </div>
    <p className={fragile?'ev-note ev-warn':''}>{fragile?'至少有一种情况下，优势消失了。':'两项试算只用旧数据。'} 这项检查只提示风险，能否持续还要看新名单。</p>
  </div>
}

function Candidates({c}:{c:Cycle}) {
  const scale=Math.max(.01,...c.candidates.map(x=>Math.abs(x.delta)))
  return <div className="ev-candidates">
    <div className="ev-caption"><span>候选因子 / 换股期数</span><span>平均每期收益差 · 相对同数量对照</span><span>本轮结论</span></div>
    {c.candidates.map(v=><details key={v.key} className={v.key===c.pick?'ev-selected':''}>
      <summary>
        <span><b>{names[v.key]}</b> <small>{v.changed} / 20 期</small></span>
        <span className="ev-change"><i aria-hidden="true"><em className={v.delta<0?'ev-negative':''} style={{width:Math.abs(v.delta)/scale*50+'%'}}/></i>
          <b>{delta(v.delta)}</b></span>
        <span>{v.key===c.pick?'本轮入选':v.blockers.length?reasons[v.blockers[0]]:'通过，改善较小'}</span>
      </summary>
      <p>{meanings[v.key]} {v.blockers.length>0 && '未通过的原因包括'+v.blockers.map(k=>reasons[k]).join('、')+'。'}</p>
      <p>排序与后续涨跌的相关性 {v.ic?.toFixed(3)??'缺少有效排序'}　·　与旧排序的最高平均相似度 {v.similarity?.toFixed(3)??'未知'}</p>
    </details>)}
  </div>
}

function Fills({r,d,m}:{r:Result,d:Decision,m:Market}) {
  const order=[...new Set([...d.selected,...d.control,...d.original,...Object.keys(r.fills)])]
  return <details>
    <summary>核对全部 {order.length} 只股票的模拟买卖价和费用</summary>
    <p>{m==='US'?'美元':'港元'}计价。收益按卖出价乘 0.9985，再除以买入价乘 1.0015 的结果，减 1。入场日确认无成交的部分保留现金。</p>
    {order.some(c=>r.fills[c].price_evidence?.dividends.length) && <p>遇到分红时，先显示原始开盘价，再附上折算后的等值卖价。等值价只用于算收益。</p>}
    <div className="ev-scroll" tabIndex={0} role="region" aria-label="模拟成交明细"><table>
      <thead><tr><th>代码</th><th>组合</th><th>买入价</th><th>卖出价</th><th>扣费后</th></tr></thead>
      <tbody>{order.map(c=>{
        const h=r.fills[c]
        return <tr key={c}><td>{c}</td><td>{[d.selected.includes(c)&&'进化',d.control.includes(c)&&'对照',d.original.includes(c)&&'原筛选'].filter(Boolean).join(' / ')||'仅研究池'}</td>
          <td>{price(h.entry_price)}</td><td>{price(h.price_evidence?.raw_exit_price ?? h.exit_price)}{h.price_evidence?.basis==='cash_adjusted_to_entry' && <small>含分红折算 {price(h.exit_price)}</small>}</td><td>{h.status==='no_trade'?'未成交':pct(h.return_pct)}</td></tr>
      })}</tbody>
    </table></div>
    <p>{indexName[m]} 同期开盘点位 {price(r.index_prices[0])} → {price(r.index_prices[1])}。</p>
  </details>
}

function Period({b,m}:{b:Ledger,m:Market}) {
  const [pin,set]=useState('')
  const [differences,setDifferences]=useState(false)
  const d=b.decisions.find(item=>item.id===pin)??b.decisions.at(-1)
  const r=d && b.results[d.id], gaps=d && b.missing[d.id]
  const changedOnly=!!d?.changed && differences
  return <section className="ev-block" id="ev-basket" tabIndex={-1}>
    <div className="ev-row"><h2>锁定名单与换股对照</h2>
      {b.decisions.length>1 && d && <label>入场日 <select value={d.id} onChange={e=>{set(e.target.value);setDifferences(false)}}>
        {b.decisions.map((item,i)=><option key={item.id} value={item.id}>第 {i+1} 期 · {day(item.entry)}</option>).reverse()}
      </select></label>}
    </div>
    {!d ? <p>尚无锁定名单。等到有合格的新扫描才开始模拟，旧数据不能填成新成绩。</p> : <>
      <p>{time(d.at)} 锁定「{names[d.pick]}」，使用 {day(d.session)} 及此前的收盘数据。下一场开盘 {day(d.entry)} 模拟买入，{day(d.exit)} 开盘模拟卖出。</p>
      {d.changed && <div role="group" aria-label="名单比较方式" className="ev-switch">
        <button type="button" aria-pressed={!changedOnly} onClick={()=>setDifferences(false)}>完整名单</button>
        <button type="button" aria-pressed={changedOnly} onClick={()=>setDifferences(true)}>只看差异</button>
      </div>}
      <div className={'ev-baskets'+(changedOnly?' ev-pair':'')}>
        {(['selected','control','original'] as const).map((key,i)=>{
          if (changedOnly && key==='original') return null
          const difference=(c:string)=>key!=='original' && !d[key==='control'?'selected':'control'].includes(c)
          const visible=changedOnly?d[key].filter(difference):d[key]
          return <div key={key}>
            <h3>{changedOnly?['换入','移出'][i]:['进化名单','同数量对照','原超跌研究筛选'][i]}
              <span>{changedOnly?visible.length+' 只':r?pct(key==='selected'?r.net:r[key]):gaps?'缺价':'待结算'}</span></h3>
            <div>{visible.map(c=><span key={c} className={difference(c)?'ev-chip ev-new':'ev-chip'}>{c.slice(3)}</span>)}
              {!visible.length&&<small>没有符合条件的股票，保留现金</small>}</div>
          </div>
        })}
      </div>
      <p>{d.changed?'进化名单相对同数量对照更换了 '+d.selected.filter(c=>!d.control.includes(c)).length+' 只。'+(changedOnly?'本视图隐藏两份名单共有的股票。':'加深标出了两份名单的差异。'):'进化名单与同数量对照持仓相同。'}
        {r && <> 同期{indexName[m]} {pct(r.index)}，进化名单相差 {delta(r.net-r.index)}。</>}</p>
      {gaps && <p className="ev-warn">还缺 {gaps.join('、')} 的可靠价格。本期暂不计分，排期仍保留。</p>}
      {r && <Fills r={r} d={d} m={m}/>}
    </>}
  </section>
}

function Outcomes({b,m}:{b:Ledger,m:Market}) {
  const p=progress(b)
  return <section className="ev-block" id="ev-results" tabIndex={-1}>
    <div className="ev-row"><h2>模拟成绩与基准</h2><small>单期平均收益 · 只看新成绩</small></div>
    {p.due===0 ? <p>尚无可评估的新成绩。{b.decisions.length?'已锁定的名单还未到期，结算后将与同数量对照、原筛选和指数比较。':'等待首期名单锁定和结算。'}</p> :
    <p>已到期 {p.due} 期，价格齐全 {p.complete} 期，其中 {p.changed} 期名单有变，{p.executed} 期有新选股票成交。{p.gaps?'到期记录仍有缺价，暂不报告整体平均。':!p.complete?'尚无可评估的新成绩。':'所有排期一起比较，不把收益直接连乘。'}</p>}
    {p.due>0&&<dl className="ev-totals">{([['进化名单',p.net],['同数量对照',p.control],['原研究筛选',p.original],[indexName[m],p.index],['研究池等权',p.pool],['进化名单费用翻倍',p.stress]] as const).map(([label,value])=>
      <div key={label}><dt>{label}</dt><dd>{value===null?'—':pct(value)}</dd></div>)}</dl>}
    <p>股票买卖每边各扣 0.15%，费用翻倍时各扣 0.30%。指数按同期点位涨跌计算，不扣费用。原筛选可能持有现金。</p>
    {b.checks.map(a=><details key={a.n}><summary>第 {a.n} 期 · 新选股票成交 {a.executed} 期 · {a.verdict==='review'?'值得人工复核':'继续观察'}</summary>
      <ul className="ev-list">{(Object.keys(gates) as (keyof typeof gates)[]).map(k=><li key={k}>{a.checks[k]?'通过':'未通过'} · {gates[k]}</li>)}</ul></details>)}
    <details><summary>为什么要等 20、40、60 期</summary>
      <p>先确定检查时间，减少反复挑好日子报喜。每期持有 5 个交易日，首轮 20 期至少需要 100 个持仓交易日。停牌、假期、行情缺失都可能延后。</p>
      <p>每次都要收齐排期内的全部价格，至少一半的期数里有对照名单以外的股票实际成交，单期最大亏损不超过 10%。还要成组重复抽取历史成绩，给多次比较留出余量。正常费用下相对三种对照、费用加倍后相对指数，保守估计均需为正。</p>
      <p>首次达标后交给人复核。到 60 期仍未通过，保留结论并继续记账。小样本有误差，相对领先也可能亏钱。整个过程只做模拟。</p>
    </details>
  </section>
}

function Records({r,m}:{r:Report,m:Market}) {
  const formulas=r.audit.reduce((s,x)=>s+x.formulas,0), pairs=r.audit.reduce((s,x)=>s+x.formulas*x.periods,0)
  const changed=r.audit.reduce((s,x)=>s+x.changed,0)
  return <section className="ev-block ev-records" id="ev-records" tabIndex={-1}>
    <h2>数据和运行记录</h2>
    <p>最新名单在 {time(r.scan_at)} 锁定，跟踪在 {time(r.tracking_at)} 更新。以下时间均为香港时间。</p>
    <ul>{(Object.keys(fields) as (keyof typeof fields)[]).map(k=><li key={k}><b>{fields[k]}</b><span>{r.studies[k].status==='updated'?'本轮已复算':'沿用旧记录'} · {time(r.studies[k].at)}</span></li>)}</ul>
    {pairs>0&&<p>旧的 {formulas} 个公式共比较 {pairs} 次，实际换股 {changed} 次。现在会直接检查股票名单有没有变化。日常筛选使用预先写好并可复算的因子，DeepSeek 提案仍由人工单独启动。</p>}
    {r.replay_hash && <details><summary>怎样确认旧成绩没有改写过去的选择</summary>
      <p>每轮保留当时用过的 20 期数据和顺序。后来补齐的价格可以用于今后的研究。重算旧决策仍用旧输入，算法或证据有变化时重新逐轮核对。</p>
      <p>本次复算记录编号　<code>{r.replay_hash.slice(0,16)}</code>。下载文件可查完整编号和每轮输入。</p>
    </details>}
    <nav aria-label="核查记录">
      <a href={dataUrl(file)} download="evolution.json">下载核对数据 <ArrowDownToLine size={14}/></a>
      <a href={actions} target="_blank" rel="noreferrer">查看运行日志 <ArrowUpRight size={14}/></a>
      <Link to={labLink('/lab/ops', m)}>运行状态 →</Link>
      <Link to="/tracking/oversold">另看 20 日与 60 日超跌模拟 →</Link>
    </nav>
  </section>
}

export default function Evolution() {
  const [m,setMarket]=useLabMarket('US')
  const [params,setParams]=useSearchParams()
  const selectedSection=params.get('section')
  const section=sections.find(name=>name===selectedSection)??'overview'
  const [r,setReport]=useState<Report>()
  const [attempt,retry]=useState(0)
  const [loading,setLoading]=useState(true)
  const [error,setError]=useState('')
  useEffect(()=>{
    const controller=new AbortController()
    let stopped=false
    setLoading(true)
    setError('')
    const timer=window.setTimeout(()=>controller.abort(),20000)
    fetch(dataUrl(file),{cache:'no-store',signal:controller.signal}).then(async response=>{
      if (!response.ok) throw Error(response.status===404?'进化记录尚未发布。原选股和跟踪仍可单独查看。':'进化数据暂时无法读取。')
      const value:unknown=await response.json()
      if (!isEvolution(value)) throw Error('记录未通过完整性检查，已暂停显示本轮结果。')
      if (!stopped) setReport(value)
    }).catch(e=>{
      if (!stopped) setError(formatFetchError(e,{timedOut:controller.signal.aborted,fallback:'暂时无法获取进化记录。'}))
    }).finally(()=>{
      window.clearTimeout(timer)
      if (!stopped) setLoading(false)
    })
    return ()=>{stopped=true;window.clearTimeout(timer);controller.abort()}
  },[attempt])
  const b=r?.markets[m]
  const jump:Jump=target=>{
    if(section===target) {reveal(target);return}
    const next=new URLSearchParams(params)
    if(target==='overview') next.delete('section')
    else next.set('section',target)
    setParams(next,{preventScrollReset:true})
  }
  const ready=!!b
  useEffect(()=>{
    if(ready && (section!=='overview' || window.scrollY>0)) reveal(section)
  },[ready,section])
  const age=r&&scanTimeInfo(r.generated_at), last=r&&scanTimeInfo(r.scan_at)
  return <AppShell title="策略进化" subtitle="独立模拟 · 不改变正式选股 · 不自动交易">
    <LabTabs/>
    <div className="ev-page tnum">
      <div className="ev-row ev-toolbar">
        <div role="group" aria-label="进化市场">{(['US','HK'] as const).map(code=>
          <button key={code} aria-pressed={m===code} onClick={()=>setMarket(code)}>{marketName[code]}</button>)}</div>
        <span>{r && '香港时间 '+time(r.generated_at)}
          <button disabled={loading} onClick={()=>retry(n=>n+1)}><RefreshCw size={14} aria-hidden="true"/>{loading?'读取中':'刷新'}</button></span>
      </div>
      {error&&<p role="alert" className="ev-note ev-warn">{error} {r&&'下方保留上次通过核验的结果。'}<Link to="/tracking">查看追踪 →</Link></p>}
      {loading&&!r&&<p role="status">正在读取模拟账本…</p>}
      {(age?.stale||last?.stale||age?.future)&&<p role="status" className="ev-note ev-warn">{age?.future?'报告时间异常。':'研究或最新名单已超过 72 小时没有更新。'}请先确认运行状态。<a href={actions}>查看日志 ↗</a></p>}
      {r&&b&&<div key={m} className="ev-body">
        <Picture b={b} m={m} jump={jump}/>
        <ExperimentNav jump={jump}/>
        <Training b={b}/>
        <Period b={b} m={m}/>
        <Outcomes b={b} m={m}/>
        <div id="ev-formulas" tabIndex={-1}><FormulaMining b={b} m={m}/></div>
        <Records r={r} m={m}/>
        <button className="ev-top" type="button" onClick={()=>jump('overview')}><ArrowUp size={15} aria-hidden="true"/>返回进度概览</button>
      </div>}
    </div>
  </AppShell>
}
