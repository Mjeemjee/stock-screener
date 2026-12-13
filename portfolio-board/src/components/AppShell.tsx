import type { ReactNode } from 'react'
import { Link, useLocation } from 'react-router'
import { currentDataBase, resetDataBase, usingExternalData } from '@/lib/dataSource'

function restoreDefaultData() {
  resetDataBase()
  const url = new URL(window.location.href)
  url.searchParams.delete('data')
  window.history.replaceState(window.history.state, '', url)
  window.location.reload()
}

const NAV = [
  { to: '/', label: '选股' },
  { to: '/methods', label: '方法库' },
  { to: '/tracking', label: '追踪' },
  { to: '/validation', label: '验证' },
  { to: '/lab', label: '实验室' },
  { to: '/watchlist', label: '自选' },
  { to: '/backtest', label: '回测' },
  { to: '/learn', label: '学习' },
  { to: '/holdings', label: '持仓' },
  { to: '/guide', label: '指南' },
]

/** 全站统一外壳：浅色机构风——白色吸顶导航 + 衬线品牌标识 + 页面副标题 */
export default function AppShell({
  title,
  subtitle,
  children,
}: {
  title: string
  subtitle?: ReactNode
  children: ReactNode
}) {
  const { pathname } = useLocation()
  return (
    <div className="min-h-screen bg-background">
      <header className="desk-mast">
        <div className="desk-mast-row">
          <div className="desk-brand">
            <i aria-hidden="true" />
            <h1>{title}</h1>
          </div>
          <a className="desk-library-link" href={`${import.meta.env.BASE_URL}research-progress/#results-section`}>
            策略库 <span aria-hidden="true">↗</span>
          </a>
        </div>
        <nav className="desk-navigation" aria-label="主导航">
          {NAV.map(({to, label}) => {
            const active = pathname === to || (to !== '/' && pathname.startsWith(to + '/'))
            return <Link key={to} to={to} aria-current={active ? 'page' : undefined}>{label}</Link>
          })}
        </nav>
      </header>
      {usingExternalData() && (
        <div className="border-b border-amber-300 bg-amber-50 text-xs text-amber-950">
          <div className="desk-mast-row gap-3">
            <span role="status" className="min-w-0 break-all">
              <strong>外部数据源</strong> <bdi>{currentDataBase()}</bdi>
            </span>
            <button type="button" onClick={restoreDefaultData}
              className="shrink-0 rounded-md border border-amber-600 px-2 py-1.5 font-medium hover:bg-amber-100">
              恢复默认数据
            </button>
          </div>
        </div>
      )}
      {subtitle != null && <div className="desk-subtitle">{subtitle}</div>}
      <main className="desk-content">{children}</main>
      <footer className="border-t border-border mt-6">
        <div className="mx-auto max-w-6xl px-4 sm:px-6 py-4 text-xs text-muted-foreground flex items-center justify-between gap-3 flex-wrap">
          <span className="font-display font-semibold text-foreground/80">港美股选股台</span>
          <span>数据每日自动更新 · 仅供研究筛选，不构成投资建议</span>
        </div>
      </footer>
    </div>
  )
}
