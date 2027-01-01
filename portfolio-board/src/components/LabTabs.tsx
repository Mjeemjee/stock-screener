import { Link, useLocation, useSearchParams } from 'react-router'
import { Activity, CalendarRange, FlaskConical, GitBranch, Microscope } from 'lucide-react'
import '@/pages/LabNav.css'

const sections = [
  { to: '/lab/evolution', label: '策略进化', icon: FlaskConical },
  { to: '/lab', label: '参数分支', icon: GitBranch },
  { to: '/lab/research', label: '因子研究', icon: Microscope },
  { to: '/lab/long-horizon', label: '长期验证', icon: CalendarRange },
  { to: '/lab/ops', label: '运行闭环', icon: Activity },
]

const singleMarket = (path: string) => path === '/lab/evolution' || path === '/lab/long-horizon'
type LabMarket = 'US' | 'HK' | 'ALL'
type ChangeMarket = (value: string) => void

// Keep the market on the history entry, never as a global preference shared with another tab.
export function useLabMarket(fallback: 'US'): ['US' | 'HK', ChangeMarket]
export function useLabMarket(fallback: 'ALL'): [LabMarket, ChangeMarket]
export function useLabMarket(fallback: LabMarket): [LabMarket, ChangeMarket] {
  const [params, setParams] = useSearchParams()
  const value = params.get('market')
  const market = value === 'US' || value === 'HK' ? value : fallback
  return [market, next => {
    if (next !== 'US' && next !== 'HK' && !(fallback === 'ALL' && next === 'ALL')) return
    const search = new URLSearchParams(params)
    search.set('market', next)
    search.delete('section')
    setParams(search, { replace: true, preventScrollReset: true })
  }]
}

export function labLink(to: string, market: LabMarket) {
  if (market === 'ALL') return singleMarket(to) ? to + '?market=US' : to
  return to + '?market=' + market
}

export default function LabTabs() {
  const { pathname, search } = useLocation()
  const requested = new URLSearchParams(search).get('market')
  const market = requested === 'US' || requested === 'HK' ? requested : singleMarket(pathname) ? 'US' : 'ALL'
  return <nav aria-label="实验室分类" className="research-tabs">
    {sections.map(({ to, label, icon: Icon }) => <Link key={to}
      to={pathname === to ? pathname + search : labLink(to, market)}
      aria-current={pathname === to ? 'page' : undefined}>
      <Icon aria-hidden="true"/>{label}
    </Link>)}
  </nav>
}
