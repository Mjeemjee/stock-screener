import { Component, lazy, Suspense, type ReactNode } from 'react'
import { Link, Routes, Route, useLocation } from 'react-router'
import Screener from './pages/Screener'
import AppShell from './components/AppShell'

const Holdings = lazy(() => import('./pages/Holdings'))
const Guide = lazy(() => import('./pages/Guide'))
const Backtest = lazy(() => import('./pages/Backtest'))
const Learn = lazy(() => import('./pages/Learn'))
const Tracking = lazy(() => import('./pages/Tracking'))
const OversoldForward = lazy(() => import('./pages/OversoldForward'))
const Validation = lazy(() => import('./pages/Validation'))
const StockDetail = lazy(() => import('./pages/StockDetail'))
const Watchlist = lazy(() => import('./pages/Watchlist'))
const InvestmentMethods = lazy(() => import('./pages/InvestmentMethods'))
const StrategyLab = lazy(() => import('./pages/StrategyLab'))
const Evolution = lazy(() => import('./pages/Evolution'))
const FactorResearch = lazy(() => import('./pages/FactorResearch'))
const LongHorizon = lazy(() => import('./pages/LongHorizon'))
const OpsHealth = lazy(() => import('./pages/OpsHealth'))

// A failed dynamic import is cached for the lifetime of this document.
// Keep the other routes usable. A user-initiated refresh retries the exact same URL.
class PageBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }
  static getDerivedStateFromError() { return { failed: true } }
  render() {
    if (!this.state.failed) return this.props.children
    return <AppShell title="页面未能显示">
      <section className="desk-retry" role="alert">
        <h2>这页暂时打不开</h2>
        <p>可能有文件未能载入，或网站刚更新。可以重新加载当前链接，也可以先查看其他页面。</p>
        <div>
          <button type="button" onClick={() => window.location.reload()}>重新加载当前页</button>
          <a href="./">返回选股台</a>
        </div>
      </section>
    </AppShell>
  }
}

export default function App() {
  const location = useLocation()
  return (
    <PageBoundary key={location.pathname}>
    <Suspense fallback={<div className="p-8 text-center text-muted-foreground" role="status">正在加载页面...</div>}>
      <Routes>
      <Route path="/" element={<Screener />} />
      <Route path="/backtest" element={<Backtest />} />
      <Route path="/methods" element={<InvestmentMethods />} />
      <Route path="/methods/:id" element={<InvestmentMethods />} />
      <Route path="/learn" element={<Learn />} />
      <Route path="/holdings" element={<Holdings />} />
      <Route path="/guide" element={<Guide />} />
      <Route path="/tracking" element={<Tracking />} />
      <Route path="/tracking/oversold" element={<OversoldForward />} />
      <Route path="/validation" element={<Validation />} />
      <Route path="/lab" element={<StrategyLab />} />
      <Route path="/lab/evolution" element={<Evolution />} />
      <Route path="/lab/research" element={<FactorResearch />} />
      <Route path="/lab/long-horizon" element={<LongHorizon />} />
      <Route path="/lab/ops" element={<OpsHealth />} />
      <Route path="/stock/:code" element={<StockDetail />} />
      <Route path="/watchlist" element={<Watchlist />} />
      <Route path="*" element={<AppShell title="未找到页面">
        <div className="s-empty">
          <p>此链接已变更。可从选股台重新查找股票或策略。</p>
          <Link to="/" className="s-btn primary">返回选股台</Link>
        </div>
      </AppShell>}/>
      </Routes>
    </Suspense>
    </PageBoundary>
  )
}
