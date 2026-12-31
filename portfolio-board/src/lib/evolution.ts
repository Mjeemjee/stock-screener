/** Display only. Accepted data has already been replayed from the sealed source on the runner. */
import { validPrice, type CashProof } from './priceAudit'
export const roots = ['lower_tail', 'red_pressure', 'gap_restore', 'resilience'] as const
export const pairs = ['tail_pressure', 'tail_restore', 'restore_stable', 'pressure_stable'] as const
export const names = {
  control: '维持对照', lower_tail: '下影回升', red_pressure: '卖压减轻', gap_restore: '低开回补', resilience: '盘中抗跌',
  tail_pressure: '下影回升 × 卖压减轻', tail_restore: '下影回升 × 低开回补',
  restore_stable: '低开回补 × 盘中抗跌', pressure_stable: '卖压减轻 × 盘中抗跌',
}
export const meanings = {
  control: '没有新规则通过筛选。本期按对照持有，仍然记录结果。',
  lower_tail: '近 5 天里，价格从日内低点拉回来的幅度有多大？',
  red_pressure: '与前 15 天相比，最近 5 天放量下跌的压力有没有减轻？',
  gap_restore: '近 20 天低开的缺口，到收盘时收复了多少？',
  resilience: '近 20 天考虑成交量后，从开盘到收盘的下跌有多重？越轻越好。',
  tail_pressure: '同时看价格从低位拉回和放量下跌是否缓和。',
  tail_restore: '同时看低位拉回和低开后回补缺口的能力。',
  restore_stable: '同时看低开回补和考虑成交量后的抗跌能力。',
  pressure_stable: '同时看卖压减轻和考虑成交量后的抗跌能力。',
}
export const reasons = {
  unchanged: '实际换股不足 10 期', duplicate: '名单与其他分支重复', similar: '排序太相似',
  weak_rank: '排序对后来涨跌的解释力不足', no_gain: '扣费后没改善', weaker_pair: '未超过两个单项',
}
export const stages = {
  settle: '只补结算', failed: '本次扫描未完成', unavailable: '本市场本次缺少可靠名单',
  suspect: '行情或信号待核', stale: '行情日期未对齐', retained: '沿用上一份研究',
  training: '等待训练样本', holding: '跟踪中，跳过重叠期', coverage: '行情不足，暂不开新期',
  duplicate: '同一日已有记录', frozen: '已锁定新名单', control: '本期与对照一致',
}
export const gates = {
  coverage: '价格完整', signal: '至少半数期名单有变', execution: '至少半数期有新增股票成交', risk: '最差一期亏损不超过 10%',
  control: '胜过同数量对照', original: '胜过原筛选', index: '胜过指数', stress_index: '费用翻倍后胜过指数',
}
export type Market = 'HK' | 'US'
export type Signal = keyof typeof names
export type Candidate = {
  key: Exclude<Signal,'control'>, changed: number, delta: number, ic: number | null, similarity: number | null,
  blockers: (keyof typeof reasons)[],
}
export type Cycle = {
  id: string, at: string, pick: Signal, start: number, end: number, session: number, independent: number,
  inputs: string[], generation: 1|2, candidates: Candidate[],
  diagnostic?: {
    delta: number, code: string|null, contribution: number|null, share: number|null,
    without: number|null, worst: number|null, remaining: number, entry: number|null, exit: number|null,
  },
}
export type Decision = {
  id: string, at: string, entry: number, exit: number, session: number, pick: Signal, cycle: string, source: string,
  selected: string[], control: string[], original: string[], changed: boolean,
}
type Fill = { price_evidence?: CashProof, status: 'no_trade' | 'matured', entry_price?: number, exit_price?: number, return_pct: number }
export type Result = {
  net: number, original: number, control: number, index: number, pool: number, stress: number,
  fills: Record<string,Fill>, index_prices: number[], returns: Record<string,number>,
}
export type Check = {
  n: number, paired: number, changed: number, executed:number, verdict: 'review'|'observe',
  checks: Record<keyof typeof gates,boolean>, lower: Record<string,number>,
}
export const formulaNames = {
  money_flow: '放量收高', volume_tilt: '上涨量占优', range_ease: '振幅收窄',
  low_reclaim: '脱离低点', high_hold: '守住高位', overnight: '隔夜强度',
  loss_shape: '单日下跌较轻', vwap_discount: '低于量价均值',
}
export const operators = { solo:'单项', mean:'平均排名', both:'取较弱一项', either:'取较强一项' }
export const mineReasons = {
  unchanged: '实际换股不足 10 期', duplicate: '选出的股票重复', weak_rank: '排序依据不够',
  similar: '排名与已有方法太像', no_gain: '改善不足 0.05 个百分点', weaker_parent: '没有超过上一代',
}
export const mineStages = {
  idle:'等待下一份合格名单', locked:'已锁定新一期', duplicate:'沿用已锁定名单', late:'错过锁定时间',
  pending:'等待完整结算', training:'等待新的训练数据', embargo:'结果隔离期或筛选间隔未满',
  rejected:'本轮没有合格公式', exhausted:'已试完可用公式', retained:'沿用上次记录，本次挖掘待核查',
}
type Term = { name:keyof typeof formulaNames, days:number }
export type Formula = { op:keyof typeof operators, terms:Term[] }
export type Proposal = Omit<Candidate,'key'|'blockers'> & { key:string, spec:Formula, blockers:(keyof typeof mineReasons)[] }
export type FormulaTrade = { id:string, round:string, decision:string, at:string, selected:string[], changed:boolean, entry:number, exit:number }
type Score = { net:number, vs_control:number, vs_index:number, stress_index:number }
type Feedback = Score & { changed:number, executed:number, worst:number, keep:boolean, evidence:string }
export type Generation = {
  id:string, generation:number, decision:string, session:number, at:string, source:string, start:number, end:number,
  inputs:string[], parent:string|null, feedback:Feedback|null, candidates:Proposal[], pick:string|null,
  basis?:{entry:number,exit:number,evidence:string,frame:string}[],
}
type Unresolved = {
  id:string, round:string, decision:string, session:number, at:string, deadline:number,
  trials:string[], missing:string[], evidence:string,
}
export type Mining = { definition:string, rounds:Generation[], trials:FormulaTrade[], unresolved?:Unresolved[] }
export type Ledger = {
  mining?:Mining, mining_status?:keyof typeof mineStages,
  train_after?: number, stage: keyof typeof stages, through: number, session: number, valid: number, total: number,
  decisions: Decision[], results: Record<string,Result>, cycles: Cycle[], missing: Record<string,string[]>, checks: Check[],
}
export type Evolution = {
  schema: 1, definition: string, replay_hash?: string, source: string, scan_at: string, generated_at: string, tracking_at: string,
  mode: 'scan'|'settle'|'failed', markets: Record<Market,Ledger>,
  studies: Record<'lab'|'research'|'long_research',{ at:string, status:'updated'|'retained' }>,
  audit: { market:Market, formulas:number, periods:number, changed:number }[],
}
const hash = (v:string) => typeof v === 'string' && /^[0-9a-f]{64}$/.test(v)
const stamp = (v:string) => typeof v === 'string' && Number.isFinite(Date.parse(v)) && /(?:Z|[+-]\d{2}:\d{2})$/.test(v)
const count = (n:number,max:number) => Number.isInteger(n) && n >= 0 && n <= max
const close = (a:number,b:number) => Math.abs(a-b)<1e-6
const date = (n:number) => Number.isInteger(n) && /^20\d{6}$/.test(String(n)) &&
  new Date(day(n)+'T00:00:00Z').toISOString().slice(0,10)===day(n)
const mean = (v:number[]) => v.length ? v.reduce((s,n)=>s+n,0)/v.length : 0
export const day = (d:number) => String(d).replace(/^(....)(..)(..)$/, '$1-$2-$3')
export const pct = (v:number|null, unit='%') => v == null ? '待结算' : (v>=0.005 ? '+' : '')+(Math.abs(v)<.005 ? '0.00':v.toFixed(2))+unit
const symbol = (v:string, m:Market) => typeof v==='string' && (m==='HK'? /^HK\.\d{5}$/:/^US\.[A-Z0-9][A-Z0-9.-]{0,29}$/).test(v)
const list = (v:string[],m:Market) => Array.isArray(v) && new Set(v).size===v.length && v.length<=10 && v.every(x=>symbol(x,m))
const owns = (obj:object, key:string) => Object.hasOwn(obj,key)
const correlation = (n:number|null) => n===null || (Number.isFinite(n) && Math.abs(n)<=1.000001)

function isResult(r:Result,d:Decision,m:Market) {
  if (![r.net,r.control,r.original,r.index,r.stress,r.pool].every(Number.isFinite)) return false
  const codes = Object.keys(r.returns)
  if (codes.length<32 || codes.length>40 || Object.keys(r.fills).length!==codes.length) return false
  const stress:Record<string,number> = {}
  for (const c of codes) {
    const h = r.fills[c]
    if (!symbol(c,m) || !h || !validPrice(h,c,d.entry,d.exit,15) || !Number.isFinite(h.return_pct) || h.return_pct!==r.returns[c]) return false
    if (h.status==='no_trade' && h.return_pct===0 && h.entry_price===undefined && h.exit_price===undefined) stress[c]=0
    else if (h.status==='matured' && h.entry_price && h.exit_price && h.entry_price>0 && h.exit_price>0 &&
      Number.isFinite(h.entry_price) && Number.isFinite(h.exit_price)) {
      const ratio = h.exit_price/h.entry_price
      if (!close((ratio*.9985/1.0015-1)*100,h.return_pct)) return false
      stress[c]=(ratio*.997/1.003-1)*100
    } else return false
  }
  const avg = (keys:string[]) => mean(keys.map(c=>r.returns[c]))
  return close(r.net,avg(d.selected)) && close(r.control,avg(d.control)) && close(r.original,avg(d.original))
    && close(r.pool,avg(codes)) && close(r.stress,mean(d.selected.map(c=>stress[c])))
    && Array.isArray(r.index_prices) && r.index_prices.length===2 && r.index_prices.every(v=>Number.isFinite(v)&&v>0)
    && close(r.index,(r.index_prices[1]/r.index_prices[0]-1)*100)
}

export function formulaLabel(spec:Formula) {
  const title=spec.terms.map(t=>formulaNames[t.name]+' '+t.days+'日').join(' + ')
  return spec.op==='solo' ? title : title+' · '+operators[spec.op]
}

export function formulaResult(t:FormulaTrade,r?:Result): Score|null {
  if (!r) return null
  const net=mean(t.selected.map(code=>r.returns[code]))
  const stress=mean(t.selected.map(code=>{
    const h=r.fills[code]
    return h.status==='matured'?((h.exit_price! / h.entry_price!)*.997/1.003-1)*100:0
  }))
  return {net,vs_control:net-r.control,vs_index:net-r.index,stress_index:stress-r.index}
}

function boughtChange(t:Pick<Decision,'selected'|'changed'>,r:Result,d:Decision) {
  return t.changed && t.selected?.some(c=>!d.control.includes(c) && r.fills[c].status==='matured')
}

export function formulaReview(trials:FormulaTrade[],results:Ledger['results'],decisions:Decision[]) {
  if (trials.length!==4 || trials.some(t=>!results[t.decision])) return null
  const scores=trials.map(t=>formulaResult(t,results[t.decision])!)
  const avg=(k:keyof Score)=>mean(scores.map(v=>v[k]))
  const vs_control=avg('vs_control'), vs_index=avg('vs_index'), stress_index=avg('stress_index')
  const worst=Math.min(...scores.map(v=>v.net)), changed=trials.filter(t=>t.changed).length
  const controls=new Map(decisions.map(d=>[d.id,d]))
  const executed=trials.filter(t=>boughtChange(t,results[t.decision],controls.get(t.decision)!)).length
  return {net:avg('net'),vs_control,vs_index,stress_index,worst,changed,executed,
          keep:changed>=2 && executed>=2 && worst>=-10 && vs_control>0 && vs_index>0 && stress_index>0}
}

function validFormula(s:Formula) {
  return owns(operators,s.op) && Object.keys(s).length===2 && Array.isArray(s.terms)
    && s.terms.length===(s.op==='solo'?1:2)
    && s.terms.every((t,i)=>Object.keys(t).length===2 && owns(formulaNames,t.name)
         && [3,5,8,12,20,30].includes(t.days) && (!i || s.terms[i-1].name<t.name))
}

function isMining(b:Ledger,m:Market,now:number) {
  if (b.mining_status!==undefined && !owns(mineStages,b.mining_status)) return false
  const lab=b.mining
  if (lab===undefined) return b.mining_status===undefined || ['idle','retained'].includes(b.mining_status)
  if (!hash(lab.definition) || !Array.isArray(lab.rounds) || !Array.isArray(lab.trials)
      || Math.max(lab.trials.length,lab.rounds.length)>b.decisions.length) return false
  const decisions=new Map(b.decisions.map(d=>[d.id,d]))
  const byRound=new Map<string,FormulaTrade[]>()
  let last=0
  for (const t of lab.trials) {
    const d=decisions.get(t.decision)
    if (!d || !hash(t.id) || !hash(t.round) || !stamp(t.at) || Date.parse(t.at)>now || Date.parse(t.at)<Date.parse(d.at)
        || t.entry!==d.entry || t.exit!==d.exit || t.entry<last || !list(t.selected,m) || t.selected.length!==10
        || t.changed!==t.selected.some(code=>!d.control.includes(code))
        || (b.results[d.id] && t.selected.some(code=>!owns(b.results[d.id].returns,code)))) return false
    last=t.exit
    byRound.set(t.round,[...byRound.get(t.round)??[],t])
  }
  const holds = new Map<string,Unresolved>()
  if (lab.unresolved!==undefined && !Array.isArray(lab.unresolved)) return false
  let holdAt = 0
  const receiptIds = new Set<string>()
  for (const u of lab.unresolved??[]) {
    const d=decisions.get(u.decision), tested=byRound.get(u.round)??[]
    if (!d || !hash(u.id) || receiptIds.has(u.id) || !hash(u.evidence) || holds.has(u.round)
      || tested.length!==4 || !Array.isArray(u.trials) || u.trials.length!==4
      || !stamp(u.at) || Date.parse(u.at)<=holdAt || Date.parse(u.at)>now || Date.parse(u.at)<Date.parse(d.at)
      || u.session!==d.session || !date(u.deadline) || u.session<=u.deadline || u.deadline<=tested[3].exit
      || !Array.isArray(u.missing) || !u.missing.length
      || tested.some((t,i)=>t.id!==u.trials[i] || Date.parse(t.at)>Date.parse(u.at)
         || (!b.results[t.decision] && !u.missing.includes(t.decision)))) return false
    const missing=tested.filter(t=>u.missing.includes(t.decision))
    if (missing.length!==u.missing.length || missing.some((t,i)=>u.missing[i]!==t.decision)) return false
    holds.set(u.round,u)
    receiptIds.add(u.id)
    holdAt=Date.parse(u.at)
  }
  const skipped:FormulaTrade[]=[]
  const keys=new Set<string>(), ids=new Set<string>()
  let previous:Generation|undefined
  last=0
  for (const r of lab.rounds) {
    const d=decisions.get(r.decision)
    if (!d || !hash(r.id) || ids.has(r.id) || !hash(r.source) || !stamp(r.at) || Date.parse(r.at)>now
        || Date.parse(r.at)<Date.parse(d.at) || r.generation!==ids.size+1 || r.session!==d.session
        || !date(r.start) || !date(r.end) || r.start>=r.end || r.end>=r.session || d.entry<=last
        || !Array.isArray(r.inputs) || r.inputs.length!==20 || new Set(r.inputs).size!==20
        || r.inputs.some(x=>!x.startsWith(m+'_') || x.length!==11 || !date(Number(x.slice(3))) || Number(x.slice(3))>=r.end)
        || !Array.isArray(r.candidates) || !r.candidates.length || r.candidates.length>4) return false
    if (previous && (r.end<=previous.end || Date.parse(r.at)-Date.parse(previous.at)<7*86400000)) return false
    const hold=previous && holds.get(previous.id)
    if (previous && hold) {
      const locked=byRound.get(previous.id)!
      if (Date.parse(hold.at)>Date.parse(r.at) || hold.session>r.session || r.end<=locked[3].exit
          || r.parent!==null || r.feedback!==null) return false
      skipped.push(...locked)
    } else if (previous?.pick) {
      const q=formulaReview(byRound.get(previous.id)??[],b.results,b.decisions), f=r.feedback
      if (!q || !f || !hash(f.evidence) || q.keep!==f.keep || q.changed!==f.changed || q.executed!==f.executed
          || r.parent!==(q.keep?previous.pick:null)
          || (['net','vs_control','vs_index','stress_index','worst'] as const).some(k=>!Number.isFinite(f[k]) || !close(q[k],f[k]))) return false
    } else if (r.parent!==null || r.feedback!==null) return false
    if (skipped.length) {
      const basis=r.basis
      if (!Array.isArray(basis) || basis.length!==20 || basis[0].entry!==r.start || basis[19].exit!==r.end
        || basis.some((v,i)=>!date(v.entry) || !date(v.exit) || v.entry>=v.exit || !hash(v.frame) || !hash(v.evidence)
          || Number(r.inputs[i].slice(3))>=v.entry || (i>0 && v.entry<=basis[i-1].entry)
          || skipped.some(t=>v.exit>t.entry && v.entry<t.exit))) return false
    } else if (r.basis!==undefined) return false
    for (const c of r.candidates) {
      if (!hash(c.key) || keys.has(c.key) || !validFormula(c.spec) || !count(c.changed,20) || !Number.isFinite(c.delta)
          || !correlation(c.ic) || !correlation(c.similarity) || (c.similarity!==null && c.similarity<0)
          || !Array.isArray(c.blockers) || new Set(c.blockers).size!==c.blockers.length || c.blockers.some(k=>!owns(mineReasons,k))
          || (c.changed<10)!==c.blockers.includes('unchanged') || (c.delta<.05)!==c.blockers.includes('no_gain')
          || (c.similarity===null || c.similarity>=.85)!==c.blockers.includes('similar')
          || ((c.ic===null || c.ic<=.02) && !c.blockers.includes('weak_rank'))) return false
      keys.add(c.key)
    }
    const best=r.candidates.filter(c=>!c.blockers.length).sort((a,b)=>b.delta-a.delta || (b.ic??0)-(a.ic??0))[0]
    const tested=byRound.get(r.id)??[]
    if (r.pick!==(best?.key??null) || tested.length>4 || (r.pick?tested[0]?.decision!==d.id:tested.length>0)
        || tested.some(t=>Date.parse(t.at)<Date.parse(r.at))) return false
    ids.add(r.id)
    previous=r
    last=tested.at(-1)?.entry??d.entry
  }
  if ([...byRound.keys()].some(id=>!ids.has(id))) return false
  if (b.mining_status==='locked' && (!lab.trials.length || lab.trials.at(-1)?.decision!==b.decisions.at(-1)?.id)) return false
  if (b.mining_status==='rejected' && (!previous || previous.pick || previous.decision!==b.decisions.at(-1)?.id)) return false
  return true
}

function isLedger(b:Ledger,m:Market,now:number) {
  if (!owns(stages,b.stage) || b.total!==40 || !count(b.valid,b.total) || !date(b.session) || !date(b.through)
      || !Array.isArray(b.cycles) || !Array.isArray(b.decisions) || !Array.isArray(b.checks)) return false
  if (b.train_after!==undefined && (!b.decisions.length || !date(b.train_after)
      || b.train_after<=b.decisions[b.decisions.length-1].exit)) return false
  const known = new Map<string,Cycle>()
  for (const c of b.cycles) {
    if (!hash(c.id) || known.has(c.id) || !stamp(c.at) || Date.parse(c.at)>now || ![1,2].includes(c.generation)
       || ![c.start,c.end,c.session].every(date) || c.start>=c.end || c.end>=c.session
       || !count(c.independent,20) || !c.independent || !Array.isArray(c.inputs) || new Set(c.inputs).size!==20
       || c.inputs.length!==20 || !c.inputs.every(v=>v.startsWith(m+'_')&&date(Number(v.slice(3))))
       || !Array.isArray(c.candidates) || !owns(names,c.pick)) return false
    const keys = c.generation===1 ? roots : [...roots,...pairs]
    if (c.candidates.length!==keys.length || c.candidates.some((v,i)=>v.key!==keys[i] || !count(v.changed,20)
       || !Number.isFinite(v.delta) || !correlation(v.ic) || !correlation(v.similarity) || (v.similarity!==null && v.similarity<0) || !Array.isArray(v.blockers)
       || v.blockers.some(k=>!owns(reasons,k)) || (!v.blockers.length && (v.changed<10 || v.delta<=.000001 ||
        v.ic===null || v.ic<=.02 || v.similarity===null || v.similarity>=.85)))) return false
    const best = c.candidates.filter(v=>!v.blockers.length).sort((a,b)=>b.delta-a.delta || (b.ic??0)-(a.ic??0))[0]
    if (c.pick!==(best?.key??'control')) return false
    if (c.diagnostic!==undefined) {
      const x = c.diagnostic
      if (!x || !close(x.delta,best?.delta??0) || !Number.isFinite(x.delta)
        || !count(x.remaining,19) || ![x.contribution,x.share,x.without,x.worst].every(n=>n===null||Number.isFinite(n))) return false
      if (x.code===null ? !!best || x.contribution!==null || x.share!==null || x.without!==null :
        !best || !symbol(x.code,m) || x.contribution===null || x.contribution<=0 || x.without===null ||
        x.share===null || !close(x.delta-x.contribution,x.without) || !close(x.contribution/x.delta,x.share)) return false
      if (x.remaining ? x.entry===null || x.exit===null || !date(x.entry) || !date(x.exit) ||
          x.entry<c.start || x.entry>=x.exit || x.exit>c.end || x.worst===null :
          x.entry!==null || x.exit!==null || x.worst!==null) return false
    }
    known.set(c.id,c)
  }
  const ids = new Set<string>()
  let prev = 0
  for (const d of b.decisions) {
    const c = known.get(d.cycle)
    if (!c || d.pick!==c.pick || !hash(d.id) || ids.has(d.id) || !stamp(d.at) || Date.parse(d.at)>now
        || Date.parse(d.at)<Date.parse(c.at) || !/^[a-f0-9]{24}$/.test(d.source)
        || ![d.session,d.entry,d.exit].every(date) || d.session<c.session || d.entry<=d.session || d.entry<prev
        || d.entry>=d.exit || ![d.selected,d.control,d.original].every(v=>list(v,m))
        || d.selected.length!==10 || d.control.length!==10 || d.changed!==d.selected.some(v=>!d.control.includes(v))
        || (d.pick==='control' && d.changed)) return false
    const gaps = b.missing[d.id], result = b.results[d.id]
    if (d.exit>b.through ? !!(result||gaps) : (!!result===!!gaps)) return false
    if (result && !isResult(result,d,m)) return false
    if (gaps && (!Array.isArray(gaps) || !gaps.length || gaps.some(x=>!symbol(x,m)&&x!==(m==='US'?'SPX':'HSI')))) return false
    ids.add(d.id)
    prev = d.exit
  }
  if ([...Object.keys(b.results),...Object.keys(b.missing)].some(k=>!ids.has(k))) return false
  return isMining(b,m,now) && b.checks.every((v,i)=>v.n===[20,40,60][i] && v.paired===v.n && b.decisions.length>=v.n &&
    b.decisions.slice(0,v.n).every(d=>!!b.results[d.id]) && count(v.changed,v.n)
    && v.changed===b.decisions.slice(0,v.n).filter(d=>d.changed).length
    && v.executed===b.decisions.slice(0,v.n).filter(d=>boughtChange(d,b.results[d.id],d)).length
    && v.checks.execution===(v.executed>=v.n/2) && v.checks.signal===(v.changed>=v.n/2)
    && Object.keys(gates).every(k=>typeof v.checks[k as keyof typeof gates]==='boolean')
    && v.verdict===(Object.values(v.checks).every(Boolean)?'review':'observe'))
}

export function isEvolution(input:unknown):input is Evolution {
  try {
    const r = input as Evolution
    const now = Date.parse(r.generated_at)
    return r.schema===1 && hash(r.definition) && (r.replay_hash===undefined || hash(r.replay_hash)) && /^[a-f0-9]{24}$/.test(r.source) &&
      [r.scan_at,r.generated_at,r.tracking_at].every(stamp) && Date.parse(r.scan_at)<=Date.parse(r.tracking_at)
      && Date.parse(r.tracking_at)<=now && ['scan','settle','failed'].includes(r.mode)
      && (['HK','US'] as const).every(m=>isLedger(r.markets[m],m,now))
      && (['lab','research','long_research'] as const).every(k=>stamp(r.studies[k].at)
        && Date.parse(r.studies[k].at)<=now && ['updated','retained'].includes(r.studies[k].status))
      && Array.isArray(r.audit) && r.audit.every(a=>['US','HK'].includes(a.market) && count(a.formulas,20)
        && count(a.periods,20) && count(a.changed,a.formulas*a.periods))
  } catch { return false }
}

export function progress(b:Ledger) {
  const due = b.decisions.filter(d=>d.exit<=b.through)
  const complete = due.filter(d=>b.results[d.id])
  const changed = complete.filter(d=>d.changed).length
  const executed = complete.filter(d=>boughtChange(d,b.results[d.id],d)).length
  const review = b.checks.some(c=>c.verdict==='review')
  const target = review ? undefined : [20,40,60].find(n=>!b.checks.some(c=>c.n===n))
  const ready = target ? due.slice(0,target).filter(d=>!!b.results[d.id]).length : complete.length
  const average = (key:'net'|'index'|'control'|'original'|'pool'|'stress') =>
    complete.length && complete.length===due.length ? mean(complete.map(d=>b.results[d.id][key])) : null
  return { target, ready, changed, executed, due:due.length, review, complete:complete.length, gaps:due.length-complete.length,
    net:average('net'), control:average('control'), original:average('original'), index:average('index'),
    stress:average('stress'), pool:average('pool') }
}
