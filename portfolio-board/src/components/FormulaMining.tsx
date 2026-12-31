import { useState } from 'react'
import {
  day, formulaLabel, formulaResult, formulaReview, mineReasons, mineStages, pct,
  type Ledger, type Market, type Generation, type FormulaTrade, type Proposal,
} from '@/lib/evolution'
import { scanTimeInfo } from '@/lib/screener'

const explanations = {
  money_flow: '成交量大的日子，收盘更靠近当天的高点吗？',
  volume_tilt: '把上涨日和下跌日的成交量分别相加，哪一边更大？',
  range_ease: '与前一段同样长的时间相比，每天的高低价差有没有收窄？',
  low_reclaim: '今天的收盘价比这段时间的最低价高了多少？',
  high_hold: '平均收盘价离这段时间的最高价有多近？',
  overnight: '从前一天收盘到第二天开盘，平均表现如何？',
  loss_shape: '最重的一天下跌占所有涨跌幅度的比例有多小？',
  vwap_discount: '收盘价比按成交量加权的日均参考价低多少？参考价是当日高、低、收盘价的均值。',
}
const pp = (n:number) => pct(n,' 个百分点')
const stamp = (t:string) => scanTimeInfo(t).display
const title = (v?:Proposal) => v ? formulaLabel(v.spec) : '未选出公式'

function Tests({group,b,m}:{group:FormulaTrade[],b:Ledger,m:Market}) {
  const index = m==='US'?'标普 500':'恒生指数'
  return <ol className="ev-slots">
    {[0,1,2,3].map(i=>{
      const t=group[i], score=t && formulaResult(t,b.results[t.decision])
      const gaps=t && b.missing[t.decision]
      const before=t && b.decisions.find(x=>x.id===t.decision)
      const added=t?.selected.filter(x=>!before?.control.includes(x))
      return <li key={i} className={gaps?'ev-hole':score?'ev-scored':t?'ev-sealed':''}>
        <div><b>第 {i+1} 期</b><span>{!t?'待锁定':gaps?'缺价':score?'已结算':'已锁定'}</span></div>
        {t ? <>
          <small>{day(t.entry)} → {day(t.exit).slice(5)}</small>
          <strong>{score ? pct(score.net) : gaps?'暂不计分':'等待结算'}</strong>
          {score && <small>比对照 {pp(score.vs_control)}<br/>比{index} {pp(score.vs_index)}</small>}
          {gaps && <small>待查 {gaps.join('、')}</small>}
          <details><summary>{t.changed?'换入 '+added.length+' 只':'与对照相同'} · 看名单</summary>
            <small>锁定于 {stamp(t.at)}。绿色为对照没有的股票。</small>
            <div>{t.selected.map(code=><span className={added.includes(code)?'ev-chip ev-new':'ev-chip'} key={code}>{code.slice(3)}</span>)}</div>
            {score && <small>费用翻倍后比{index} {pp(score.stress_index)}</small>}
          </details>
        </> : <small>等前一期结束再入场</small>}
      </li>
    })}
  </ol>
}

function SearchTable({r}:{r:Generation}) {
  const max=Math.max(.01,...r.candidates.map(v=>Math.abs(v.delta)))
  return <details className="ev-proposals">
    <summary>查看这 {r.candidates.length} 个公式和选择理由</summary>
    <p>用于挑选的是 {day(r.start)} 至 {day(r.end)} 的 20 期旧名单，部分日期重叠。每行差值是与同数量对照相比的平均每期差距，只作筛选依据。</p>
    <div className="ev-candidates">
      <div className="ev-caption"><span>候选公式 / 实际换股期数</span><span>过去平均每期比对照多赚多少</span><span>筛选结果</span></div>
      {r.candidates.map(c=><details key={c.key} className={c.key===r.pick?'ev-selected':''}>
        <summary>
          <span><b>{title(c)}</b> <small>{c.changed} / 20 期</small></span>
          <span className="ev-change"><i aria-hidden="true"><em className={c.delta<0?'ev-negative':''} style={{width:Math.abs(c.delta)/max*50+'%'}}/></i>
            <b>{pp(c.delta)}</b></span>
          <span>{c.key===r.pick?'进入新名单验证':c.blockers.length ? mineReasons[c.blockers[0]] : '通过，未排第一'}</span>
        </summary>
        {c.spec.terms.map(t=><p key={t.name}>{t.days} 日 · {explanations[t.name]}</p>)}
        <p>排名与后续涨跌的相关性 {c.ic?.toFixed(3)??'未知'}　·　与已有排序的相似度 {c.similarity?.toFixed(3)??'未知'}</p>
        {c.blockers.length>0 && <p>没入选的原因包括{c.blockers.map(k=>mineReasons[k]).join('、')}。</p>}
      </details>)}
    </div>
  </details>
}

export default function FormulaMining({b,m}:{b:Ledger,m:Market}) {
  const [selected,choose]=useState('')
  const lab=b.mining, r=lab?.rounds.find(v=>v.id===selected)??lab?.rounds.at(-1)
  const stage=mineStages[b.mining_status??'idle']
  if (!lab || !r) return <section className="ev-block ev-mining">
    <h2>新公式挖掘</h2>
    <p>{stage}。将从成交量、价格和波动中组合新线索。首次需要一个合格的新交易日，另记一份模拟名单。</p>
  </section>
  const choice=r.candidates.find(x=>x.key===r.pick), group=lab.trials.filter(t=>t.round===r.id)
  const hold=lab.unresolved?.find(u=>u.round===r.id)
  const complete=group.filter(t=>b.results[t.decision]).length, review=hold?null:formulaReview(group,b.results,b.decisions)
  const priorHold=lab.unresolved?.find(u=>u.round===lab.rounds[r.generation-2]?.id)
  const parent=lab.rounds[r.generation-2]?.candidates.find(c=>c.key===r.parent)
  const active=r.id===lab.rounds.at(-1)?.id
  const gaps=group.filter(t=>b.missing[t.decision]).length
  const start=b.decisions.findIndex(d=>d.id===r.decision)
  const last=group.at(-1)
  const end=last && (group.length===4 || !active) ? b.decisions.findIndex(d=>d.id===last.decision) : b.decisions.length-1
  const missed=choice?b.decisions.slice(start,end+1).filter(d=>!group.some(t=>t.decision===d.id)):[]
  return <section className="ev-block ev-mining" aria-label="新公式挖掘">
    <div className="ev-row">
      <h2>新公式挖掘</h2>
      {lab.rounds.length>1 ? <label>历史实验 <select value={r.id} onChange={e=>choose(e.target.value)}>
        {lab.rounds.map(item=><option key={item.id} value={item.id}>第 {item.generation} 代 · {day(item.session)}</option>).reverse()}
      </select></label> : <small>第 1 代 · {day(r.session)}</small>}
    </div>
    <p>另一份模拟名单，专门测试新想法。每轮提出最多 4 个公式，至多选 1 个，依次验证 4 期成功锁定的新名单。两项实验用同一批股票和日期，成绩不能相加。</p>
    {!!lab.unresolved?.length && <p>共 {lab.unresolved.length} 代因长期缺价保留为未决，选历史实验可查看当时的缺口。</p>}
    <div className="ev-discovery">
      <div className="ev-row"><h3>{title(choice)}</h3>
        <b>{choice?complete+' / 4 期已结算':'本轮跳过'}</b></div>
      {choice ? <p>{choice.spec.terms.map(t=>explanations[t.name]).join(' ')}</p> :
        <p>这次没有公式通过检查。等到有更新的完整成绩再试，不用旧名单冒充新验证。</p>}
      {priorHold && <p>上一代因长期缺价而未决。本代从其他完整数据重新出发，没有继承上一代的公式。</p>}
      {hold && <p className="ev-hole"><b>本代未决，不判输赢。</b>在 {day(hold.session)} 检查时，四期中有 {hold.missing.length} 期缺价，目前还有 {4-complete} 期未齐。补齐后可以看成绩，整组仍不参与公式训练或继承。</p>}
      {r.feedback && <p>上代四期平均比对照 {pp(r.feedback.vs_control)}，比指数 {pp(r.feedback.vs_index)}。
        {parent?'本代保留「'+title(parent)+'」的部分条件，搭配新线索再试。':'本轮从新方向里选。'}</p>}
      {choice && <Tests group={group} b={b} m={m}/>}
      {!!missed.length && <p className="ev-hole">有 {missed.length} 次主实验锁定了名单，本代未同步锁定。对应交易日为 {missed.map(d=>day(d.session)).join('、')}。跳过的日期不补选。</p>}
      {review && <p>四期中有 {review.executed} 期的新选股票成交。扣费后平均 {pct(review.net)}，比同数量对照 {pp(review.vs_control)}，比指数 {pp(review.vs_index)}。<b>{review.keep?'可作为下一代的起点。':'未满足继承条件。'}</b>
        这只是一次探索，还不足以证明长期有效。</p>}
      <div className="ev-row ev-hint"><span>{hold?'本代未决':active ? stage:'已归档'}{gaps>0 && ' · '+gaps+' 期缺价，保留原名单'}</span>
        <span>本代锁定于 {stamp(r.at)}</span></div>
    </div>
    <SearchTable r={r}/>
    <details><summary>看懂公式怎么产生，为什么有些会留下</summary>
      <ol className="ev-list">
        <li>取 8 种量价线索，分别看 3、5、8、12、20、30 个交易日。可以单用，也可以把两种线索的排名取平均、取较弱项或取较强项。总共 3,072 种，试过的同一公式不重复。</li>
        <li>每次取出最多 4 个新公式，与原评分各占一半，仍选 10 只。历史上至少 10 期实际换股，扣费后平均提高至少 0.05 个百分点。还要排除重复名单和排名太相似的想法，检查排名与后来的收益是否相关。</li>
        <li>新名单买卖每边各扣 0.15%。四期至少两期有对照名单之外的新选股票成交，最差一期亏损不超过 10%，平均胜过对照和指数，费用翻倍后仍胜过指数，才允许继承。</li>
        <li>结算后再隔 5 个交易日，等下一次合格机会。符合条件时，最多留两个位置给上一代的变化，其他位置尝试新方向。派生公式还要在同一批旧数据里超过上一代。</li>
        <li>第四期结束超过 20 个交易日后，在下一次能锁定名单时复查。如果仍缺价，这四期一起保留为未决。有新完整结果后再从其他方向开始。</li>
      </ol>
      <p>只在固定的量价范围内探索。次数越多，越可能碰巧胜出。任何一代都不能自动改正式选股。</p>
    </details>
  </section>
}
