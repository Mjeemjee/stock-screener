import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'
import {
  ArrowUpRight, BookOpen, BriefcaseBusiness, ChartNoAxesCombined, ChevronRight, Command,
  Ellipsis, FlaskConical, GraduationCap, History, LibraryBig, ListFilter, Microscope,
  PanelLeftClose, PanelLeftOpen, ScanSearch, Search, Star, TableProperties, Waypoints,
  type LucideIcon,
} from 'lucide-react'
import { currentDataBase, resetDataBase, usingExternalData } from '@/lib/dataSource'
import { useWatchlist } from '@/hooks/useWatchlist'
import { useScreenerResults } from '@/hooks/useScreenerResults'
import { validCode } from '@/lib/candles'
import { workspaceRoute } from '@/lib/deskNav'
import DeskDialog from './DeskDialog'

type Item = { to: string; label: string; icon: LucideIcon; hint?: string }
const NAV: { name: string; links: Item[] }[] = [
  { name: '工作区', links: [
    { to: '/', label: '选股', icon: ListFilter, hint: '最新扫描与筛选条件' },
    { to: '/watchlist', label: '自选', icon: Star, hint: '观察名单与对比' },
    { to: '/holdings', label: '持仓', icon: BriefcaseBusiness, hint: '本机持仓记录' },
  ] },
  { name: '研究与验证', links: [
    { to: '/tracking', label: '追踪', icon: History, hint: '历史入选名单' },
    { to: '/validation', label: '验证', icon: TableProperties, hint: '策略证据与期数' },
    { to: '/backtest', label: '回测', icon: ChartNoAxesCombined, hint: '历史模拟' },
    { to: '/lab/evolution', label: '实验室', icon: FlaskConical, hint: '策略进化与因子研究' },
  ] },
  { name: '资料', links: [
    { to: '/methods', label: '方法库', icon: LibraryBig, hint: '人物与投资方法' },
    { to: '/learn', label: '学习', icon: GraduationCap, hint: '基础知识' },
    { to: '/guide', label: '指南', icon: BookOpen, hint: '数据来源与操作说明' },
  ] },
]
const ALL = NAV.flatMap(group => group.links)
const MOBILE = ['/', '/watchlist', '/tracking', '/backtest'].map(to => ALL.find(item => item.to === to)!)
const LIBRARY = import.meta.env.BASE_URL + 'research-progress/#results-section'
const SHORTCUTS: Item[] = [
  ...ALL,
  { to: LIBRARY, label: '策略库', icon: LibraryBig, hint: '历史研究与纸面账本' },
  { to: '/lab', label: '参数分支', icon: FlaskConical },
  { to: '/tracking/oversold', label: '超跌模拟跟踪', icon: History },
  { to: '/lab/research', label: '因子研究', icon: Microscope },
  { to: '/lab/long-horizon', label: '长期验证', icon: ChartNoAxesCombined },
  { to: '/lab/ops', label: '运行闭环', icon: Waypoints, hint: '扫描与数据健康' },
]

function restoreDefaultData() {
  resetDataBase()
  const url = new URL(window.location.href)
  url.searchParams.delete('data')
  window.history.replaceState(window.history.state, '', url)
  window.location.reload()
}

const SCREEN_KEY = 'desk.lastScreener.v1'
function lastScreen() {
  try {
    const last = sessionStorage.getItem(SCREEN_KEY)
    if (last?.startsWith('/?')) return last
  } catch { /* Private browsing can block sessionStorage. */ }
  return '/'
}

function Logo() {
  return <svg aria-hidden="true" width="28" height="28" viewBox="0 0 28 28" fill="none" className="desk-symbol">
    <path fill="currentColor" d="M2 17.5 8 12v12H2zm9-6.3L17 6v18h-6zm9-4.5L26 1v23h-6z"/>
    <path d="M1 8.6 7.6 3 12 5.8" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"/>
  </svg>
}

function Jump({ close, evidence }: { close: () => void; evidence?: URLSearchParams }) {
  const { data, loading, error } = useScreenerResults()
  const [text, setText] = useState('')
  const [index, setIndex] = useState(0)
  const results = useRef<HTMLDivElement>(null)
  const navigate = useNavigate()
  const location = useLocation()
  const query = text.trim().toUpperCase()
  const matches = useMemo(() => {
    const list = SHORTCUTS.filter(entry => [entry.label, entry.hint, entry.to].some(s => s?.toUpperCase().includes(query)))
    if (!query) return list
    const seen = new Set<string>()
    for (const strategy of data?.strategies ?? []) {
      if (strategy.meta.status === 'paused') continue
      if (strategy.meta.name.toUpperCase().includes(query)) {
        list.push({ to: '/?strategy=' + encodeURIComponent(strategy.meta.id), label: strategy.meta.name, icon: ScanSearch, hint: '筛选名单' })
      }
      for (const hit of strategy.hits) {
        if (seen.has(hit.code) || !validCode(hit.code)) continue
        if (!hit.code.includes(query) && !hit.name.toUpperCase().includes(query)) continue
        seen.add(hit.code)
        list.push({ to: '/stock/' + encodeURIComponent(hit.code), label: hit.name, icon: ChartNoAxesCombined, hint: hit.code })
      }
    }
    if (validCode(query) && !seen.has(query)) list.push({ to: '/stock/' + encodeURIComponent(query), label: query, icon: ChartNoAxesCombined, hint: '按代码查档案' })
    return list.slice(0, 40)
  }, [query, data])
  const current = Math.min(index, matches.length - 1)
  const go = (item?: Item) => {
    if (!item) return
    close()
    if (item.to === LIBRARY) { window.location.assign(LIBRARY); return }
    const fromScreen = location.pathname === '/' && item.to.startsWith('/stock/')
    navigate(item.to === '/' ? lastScreen() : workspaceRoute(item.to, location.pathname, location.search, evidence), {
      state: fromScreen ? { from: location.pathname + location.search, fromLabel: '选股台' } : null,
    })
  }
  useEffect(() => {
    results.current?.children[current]?.scrollIntoView({ block: 'nearest' })
  }, [current])
  return <DeskDialog title="快速查找" onClose={close} className="desk-command">
    <div className="desk-command-input"><Search size={18} aria-hidden="true"/>
      <input role="combobox" aria-label="查找页面、策略或股票" aria-autocomplete="list" aria-expanded="true" aria-controls="desk-options"
        aria-activedescendant={current >= 0 ? 'dest-' + current : undefined} data-initial-focus autoComplete="off" value={text}
        onChange={event => { setText(event.target.value); setIndex(0) }}
        onKeyDown={event => {
          if (event.nativeEvent.isComposing || !matches.length) return
          if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
            event.preventDefault()
            setIndex((current + (event.key === 'ArrowDown' ? 1 : -1) + matches.length) % matches.length)
          }
          if (event.key === 'Enter') { event.preventDefault(); go(matches[current]) }
        }}
        placeholder="输入页面名、策略名或股票代码" />
    </div>
    <div role="listbox" id="desk-options" aria-label="查找结果" className="desk-options" ref={results}>
      {matches.map((item, i) => <button type="button" role="option" key={item.to} tabIndex={-1} id={'dest-' + i}
        aria-selected={current === i} onClick={() => go(item)}>
        <item.icon size={17} aria-hidden="true"/><strong>{item.label}</strong><small>{item.hint}</small><ChevronRight size={15} aria-hidden="true"/>
      </button>)}
    </div>
    {!matches.length && <p role="status" className="desk-no-match">{loading ? '正在检索当期名单…' : error ? '暂时无法读取股票名单，仍可查找页面。' : '没有匹配项。可输入完整代码，如 HK.00941。'}</p>}
    <p className="desk-key-hints">↑ ↓ 选择　 Enter 打开　 Esc 关闭</p>
  </DeskDialog>
}

export default function AppShell({ title, subtitle, actions, children, evidence }: {
  evidence?: URLSearchParams
  title: string
  subtitle?: ReactNode
  actions?: ReactNode
  children: ReactNode
}) {
  const { pathname, search } = useLocation()
  const [modal, setModal] = useState<'jump' | 'menu' | null>(null)
  const { items } = useWatchlist()
  const [collapsed, setCollapsed] = useState(() => {
    try { return localStorage.getItem('desk.compactNav') === '1' } catch { return false }
  })
  const isHome = pathname === '/'
  const home = isHome ? '/' + search : lastScreen()
  useEffect(() => {
    document.title = isHome ? title : title + ' · 港美股选股台'
    if (isHome) {
      try { sessionStorage.setItem(SCREEN_KEY, '/' + search) } catch { /* Optional shortcut. */ }
    }
  }, [isHome, title, search])
  useEffect(() => {
    setModal(null)
    window.scrollTo(0, 0)
  }, [pathname])
  useEffect(() => {
    const onShortcut = (event: KeyboardEvent) => {
      if (event.isComposing || !(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== 'k') return
      if (document.querySelector('dialog[open]') && !modal) return
      event.preventDefault()
      setModal(current => current === 'jump' ? null : 'jump')
    }
    window.addEventListener('keydown', onShortcut)
    return () => window.removeEventListener('keydown', onShortcut)
  }, [modal])
  const toggleNav = () => {
    setCollapsed(!collapsed)
    try { localStorage.setItem('desk.compactNav', collapsed ? '0' : '1') } catch { /* Current view only. */ }
  }
  function navLink(item: Item) {
    const current = item.to === '/lab/evolution' ? pathname === '/lab' || pathname.startsWith('/lab/')
      : pathname === item.to || (item.to !== '/' && pathname.startsWith(item.to + '/'))
    return <Link key={item.to} aria-label={item.label} title={item.label} to={item.to === '/' ? home : workspaceRoute(item.to, pathname, search, evidence)}
      aria-current={current ? 'page' : undefined} onClick={() => setModal(null)}>
      <item.icon aria-hidden="true" /><span>{item.label}</span>
      {item.to === '/watchlist' && items.length > 0 && <small>{items.length}</small>}
    </Link>
  }
  const nav = NAV.map(group => <div className="desk-group" key={group.name}>
    <p>{group.name}</p>{group.links.map(navLink)}
  </div>)
  const library = <a className="desk-library-link" href={LIBRARY} title="策略库 · 历史研究与纸面账本" aria-label="策略库">
    <LibraryBig aria-hidden="true"/><span>策略库</span><ArrowUpRight aria-hidden="true"/>
  </a>
  return <div className={`desk-layout ${collapsed ? 'is-collapsed' : ''} ${isHome ? 'is-screen' : ''}`}>
    <a className="desk-skip" href="#desk-main" onClick={event => { event.preventDefault(); document.getElementById('desk-main')?.focus() }}>跳到主要内容</a>
    <aside className="desk-sidebar">
      <Link className="desk-logo" to={home} aria-label="港美量化首页"><Logo/><span>港美量化</span></Link>
      <nav aria-label="主导航" className="desk-navigation">{nav}</nav>
      <div className="desk-rail-bottom">
        <button type="button" onClick={toggleNav} aria-label={collapsed ? '展开导航' : '收起导航'} title={collapsed ? '展开导航' : '收起导航'}>
          {collapsed ? <PanelLeftOpen /> : <PanelLeftClose />}<span>收起导航</span>
        </button>
      </div>
    </aside>
    <div className="desk-body">
      <header className="desk-mast">
        <div className="desk-mast-row">
          <span className="desk-mini-logo"><Logo/></span>
          <h1 title={title}>{title}</h1>
          <div className="desk-header-tools">
            <button type="button" className="desk-open-search" onClick={() => setModal('jump')} aria-label="快速查找" title="快速查找 (Ctrl K)">
              <Search aria-hidden="true"/><span>查找股票、策略或页面</span><kbd>Ctrl K</kbd>
            </button>
            {library}
          </div>
        </div>
      </header>
      {usingExternalData() && <div className="desk-external">
        <span role="status"><strong>外部数据源</strong> <bdi>{currentDataBase()}</bdi></span>
        <button type="button" onClick={restoreDefaultData}>恢复默认数据</button>
      </div>}
      {(subtitle != null || actions != null) && <div className="desk-subtitle"><div>{subtitle}</div>{actions}</div>}
      <main className="desk-content" id="desk-main" tabIndex={-1}>{children}</main>
      <footer className="desk-footer"><span>港美量化 · 研究用途</span><span>每日扫描结果不构成投资建议</span></footer>
    </div>
    <nav aria-label="快捷导航" className="desk-bottom-nav">{MOBILE.map(navLink)}
      <button type="button" onClick={() => setModal('menu')} aria-expanded={modal === 'menu'} aria-haspopup="dialog" data-active={!MOBILE.some(item => item.to === pathname || pathname.startsWith(item.to + '/')) && !pathname.startsWith('/stock/')}>
        <Ellipsis aria-hidden="true" /><span>更多</span>
      </button>
    </nav>
    {modal === 'menu' && <DeskDialog title="全部页面" onClose={() => setModal(null)} className="desk-menu">
      <nav className="desk-navigation" aria-label="全部导航">{nav}</nav>
      <button type="button" onClick={() => setModal('jump')} className="desk-jump-mobile"><Command size={16}/> 查找页面或股票</button>
    </DeskDialog>}
    {modal === 'jump' && <Jump evidence={evidence} close={() => setModal(null)} />}
  </div>
}
