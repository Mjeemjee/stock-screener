import { useEffect, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'
import AppShell from '@/components/AppShell'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { ArrowLeft, ArrowRight, ChevronRight, Search, X } from 'lucide-react'
import './Reference.css'
import { INVESTMENT_METHODS } from '@/content/investmentMethods'
import { filterInvestmentMethods, getInvestmentMethod, REPRESENTATIONS } from '@/lib/investmentMethods'
import type { InvestmentMethod } from '@/types/investmentMethods'

const SOURCE_TYPES: Record<string, string> = {
  author_original: '作者原文', author_affiliated: '作者关联网站', book_introduction: '书目介绍',
  related_institution: '相关机构说明', participant_archive: '参与者历史档案',
}

function MethodDetail({ method, back }: { method: InvestmentMethod; back: string }) {
  const canBacktest = !!method.executionBinding.backtestId
  const screenerId = method.executionBinding.screenerId
  const capability = canBacktest ? '可回测简化版' : screenerId ? '选股观察 · 待前瞻验证' : '待补规则或数据'
  return <div className="method-details mx-auto max-w-4xl space-y-6" data-testid="method-detail">
    <Link className="inline-flex items-center gap-2 text-sm font-medium text-primary hover:underline" to={back}><ArrowLeft size={16}/>返回方法库</Link>
    <header className="space-y-3 border-b pb-5">
      <p className="text-sm text-muted-foreground">{method.people.join(' / ')} · {method.style}</p>
      <h2 className="font-display text-2xl font-semibold leading-snug">{method.name}</h2>
      <div className="flex flex-wrap gap-2"><Badge variant="secondary">{REPRESENTATIONS[method.representation]}</Badge><Badge variant="outline">{capability}</Badge></div>
      <p className="text-sm leading-7">{method.summary}</p>
      <p className="text-xs text-muted-foreground">研究市场 {method.targetMarkets.join(' / ')}。实际执行能力见下方工具。方法版本 {method.version}。</p>
    </header>
    <section className="space-y-3" aria-label="工具与结果">
      <h3 className="font-medium">工具与结果</h3>
      {canBacktest ? <><Button asChild><Link to={`/backtest?method=${encodeURIComponent(method.id)}`}>回测简化版</Link></Button><p className="text-sm leading-6 text-muted-foreground">复用现有突破模块，进入回测页后检查数据是否加载成功。改变参数或增加其他模块后，显示为自定义配置。组合权重代表信号票数。</p></>
        : !screenerId && <p className="rounded-md border bg-muted/30 p-4 text-sm leading-6 text-muted-foreground">尚未接入回测。完整规则与所需数据待核对。</p>}
      <div className="grid gap-3 text-sm sm:grid-cols-2">
        <div className="rounded-md border p-4"><p className="font-medium">选股结果</p>{screenerId ? <Link to={`/?strategy=${encodeURIComponent(screenerId)}`} className="mt-2 inline-block text-primary underline">查看此策略的最新扫描</Link> : <p className="mt-2 text-muted-foreground">暂无绑定的选股策略，不借用其他策略名单。</p>}</div>
        <div className="rounded-md border p-4"><p className="font-medium">验证与追踪</p>{screenerId ? <Link to={'/tracking?strategy=' + encodeURIComponent(screenerId)} className="mt-2 inline-block text-primary underline">查看该策略的追踪记录</Link> : <p className="mt-2 text-muted-foreground">暂无对应策略版本的收益验证记录。</p>}</div>
      </div>
      {method.validationEvidence.map(note => <p key={note} className="text-xs leading-6 text-muted-foreground">{note}</p>)}
    </section>
    <section className="space-y-3">
      <h3 className="font-medium">量化规则与原方法的差异</h3>
      {method.quantitativeRules.length ? <ul className="list-disc space-y-2 pl-5 text-sm leading-7">{method.quantitativeRules.map(rule => <li key={rule.rule}><span className="mr-2 text-xs text-muted-foreground">{rule.origin === 'project' ? '项目规则' : '原文规则'}</span>{rule.rule}</li>)}</ul>
        : <p className="text-sm leading-7 text-muted-foreground">尚未冻结可执行的数值规则。下方来源支持方法概念，不代表已经核对完整阈值或复现作者的投资过程。</p>}
      {method.initialParams && <p className="text-sm leading-7">项目初始参数使用突破窗口 {method.initialParams.lookback} 日、放量倍数 {method.initialParams.volMult}、退出窗口 {method.initialParams.exitLookback} 日。参数沿用站内模块，不称为完整原版配置。</p>}
      {method.projectAddedRules.length > 0 && <p className="text-sm leading-7 text-muted-foreground">项目另外采用了{method.projectAddedRules.join('、')}。</p>}
      <ul className="list-disc space-y-2 pl-5 text-sm leading-7 text-amber-800">{method.limitations.map(note => <li key={note}>{note}</li>)}</ul>
    </section>
    <section className="space-y-3"><h3 className="font-medium">需要的数据与判断</h3><ul className="list-disc space-y-2 pl-5 text-sm leading-6">{method.requiredData.map(field => <li key={field}>{field}</li>)}</ul><p className="text-xs leading-6 text-muted-foreground">这些是方法需求，不代表已经接入。历史财报应按公告可用时点和当时披露版本截断，报告期末不能代替公告日。</p></section>
    <section className="space-y-3"><h3 className="font-medium">可追溯的出处</h3>{method.sources.map(source => <article key={source.url} className="space-y-2 rounded-md border p-4 text-sm leading-6"><a className="break-words font-medium text-primary underline underline-offset-4" href={source.url} target="_blank" rel="noreferrer">{source.title}</a><p className="text-xs text-muted-foreground">{SOURCE_TYPES[source.sourceType] ?? source.sourceType} · 查阅 {source.checkedOn}</p><p>这份资料支持的内容为{source.supports}</p><p className="text-muted-foreground">资料限制　{source.limitations}</p></article>)}<p className="text-xs text-muted-foreground">查阅日期仅表示来源核对时间，不是财报发布或收益验证日期。</p></section>
  </div>
}

const styles = [...new Set(INVESTMENT_METHODS.map(method => method.style))]
const abilities = { ALL: '全部用途', backtest: '可回测简化版', screen: '选股观察', reference: '方法参考' }
function getPurpose(m: InvestmentMethod) {
  return m.executionBinding.backtestId ? 'backtest' : m.executionBinding.screenerId ? 'screen' : 'reference'
}

export default function InvestmentMethods() {
  const { id } = useParams()
  const [params, setParams] = useSearchParams()
  const [query, setQuery] = useState(params.get('q') ?? '')
  useEffect(() => { setQuery(params.get('q') ?? '') }, [params])
  const style = styles.find(value => params.get('style') === value) ?? 'ALL'
  const market = ['HK','US'].find(value => params.get('market') === value) ?? 'ALL'
  const capability = Object.keys(abilities).find(value => params.get('tool') === value) ?? 'ALL'
  const change = (key: string, value: string) => {
    const next = new URLSearchParams(params)
    if (value === 'ALL' || !value) next.delete(key)
    else next.set(key, value)
    setParams(next, { replace: true, preventScrollReset: true })
  }
  const method = id ? getInvestmentMethod(id) : null
  const matches = filterInvestmentMethods(query, style, market, 'ALL')
  const filtered = matches.filter(m => capability === 'ALL' || getPurpose(m) === capability)
  const suffix = params.size ? '?' + params.toString() : ''
  const back = '/methods' + suffix
  return <AppShell title="投资方法库">
    {id ? method ? <MethodDetail method={method} back={back}/> : <div className="py-12 text-center"><p role="alert">未找到该投资方法。</p><Link to={back} className="text-primary underline">返回方法库</Link></div> :
    <div className="method-page">
      <div className="method-top"><h2>方法索引 <span aria-live="polite">{filtered.length} / {INVESTMENT_METHODS.length}</span></h2>
        <Link to="/learn">学习策略原理 <ArrowRight size={15}/></Link>
      </div>
      <section className="method-browser" aria-label="查找投资方法">
        <div className="method-tabs" role="group" aria-label="方法用途">
          {(Object.keys(abilities) as (keyof typeof abilities)[]).map(key => <button key={key} type="button" aria-pressed={capability === key}
            onClick={() => change('tool', key)}>{abilities[key]}<span>{key === 'ALL' ? matches.length : matches.filter(m => getPurpose(m) === key).length}</span></button>)}
        </div>
        <div className="method-fields">
          <div className="guide-search">
            <Search size={16} aria-hidden="true"/>
            <input aria-label="搜索人物或投资方法" placeholder="搜索人物、方法或流派" value={query} maxLength={80} onChange={e => { setQuery(e.target.value); change('q', e.target.value) }}/>
            {query && <button type="button" aria-label="清空搜索" onClick={() => { setQuery(''); change('q', '') }}><X size={14}/></button>}
          </div>
          <select aria-label="方法流派" value={style} onChange={e => change('style',e.target.value)}>
            <option value="ALL">全部流派</option>{styles.map(s => <option key={s}>{s}</option>)}
          </select>
          <select aria-label="研究目标市场" value={market} onChange={e => change('market', e.target.value)}>
            <option value="ALL">全部研究市场</option><option value="US">美股</option><option value="HK">港股</option>
          </select>
          <select className="method-mobile-tools" aria-label="工具能力" value={capability} onChange={e => change('tool', e.target.value)}>
            {Object.entries(abilities).map(([id,label]) => <option key={id} value={id}>{label}</option>)}
          </select>
          <button type="button" className="method-reset" disabled={!params.size} onClick={() => { setQuery(''); setParams({}, { replace: true }) }}>清除筛选</button>
        </div>
        <div className="method-rail" aria-hidden="true"><span>方法与出处</span><span>研究重点</span><span>可用工具</span></div>
        {filtered.map(m => {
          const url = '/methods/' + encodeURIComponent(m.id) + suffix
          return <article key={m.id} data-testid="method-card" className="method-row">
            <header>
              <h3><Link to={url}>{m.name} <ChevronRight size={14}/></Link></h3>
              <p>{m.people.join(' / ')} · {m.style}</p>
            </header>
            <div className="method-brief"><p>{m.summary}</p>
              <details><summary>限制与出处</summary><p>{m.limitations[0]}</p>
                <Link to={url}>查看规则与出处 <ArrowRight size={14}/></Link>
              </details>
            </div>
            <div className="method-tool">
              {m.executionBinding.backtestId ? <Link to={'/backtest?method=' + encodeURIComponent(m.id)}>回测简化版 <ArrowRight size={14}/></Link>
                : m.executionBinding.screenerId ? <Link to={'/?strategy=' + encodeURIComponent(m.executionBinding.screenerId)}>查看当期名单 <ArrowRight size={14}/></Link>
                : <Link to={url}>规则与出处 <ArrowRight size={14}/></Link>}
              <small>{REPRESENTATIONS[m.representation]} · {m.executionBinding.screenerId ? '观察中' : m.targetMarkets.join(' / ')}</small>
            </div>
          </article>
        })}
        {!filtered.length && <p role="status" className="px-4 py-14 text-center text-sm text-muted-foreground">没有符合当前条件的方法，请调整或清除筛选。</p>}
      </section>
      <p className="method-tip">方法出处、可运行的规则和收益验证分别记录。标为“量化近似”的方法使用项目规则。</p>
    </div>}
  </AppShell>
}
