import { useState } from 'react'
import { LockKeyhole, ArrowRight } from 'lucide-react'
import { usingExternalData } from '@/lib/dataSource'
import { Link } from 'react-router'
import { Button } from '@/components/ui/button'
import AppShell from '@/components/AppShell'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { fmt, toHKD, usePortfolio } from '@/hooks/usePortfolio'

function PnlText({ value, suffix = '' }: { value: number; suffix?: string }) {
  const cls = value > 0 ? 'text-red-600' : value < 0 ? 'text-emerald-600' : 'text-muted-foreground'
  const sign = value > 0 ? '+' : ''
  return (
    <span className={cls}>
      {sign}
      {fmt(value)}
      {suffix}
    </span>
  )
}

export default function Holdings() {
  const local = /^(?:localhost|127\.0\.0\.1|\[::1\]|(?:10\.|192\.168\.|172\.(?:1[6-9]|2\d|3[01])\.)[\d.]+)$/.test(window.location.hostname)
  const [readLocal, setReadLocal] = useState(false)
  if (usingExternalData() || (local && readLocal)) {
    return <ConnectedHoldings />
  }
  return <AppShell title="我的持仓">
    <section className="mx-auto mt-5 max-w-2xl rounded-lg border bg-white px-6 py-8 sm:mt-12 sm:p-10">
      <LockKeyhole aria-hidden="true" className="mb-5 text-primary" size={30} />
      <h2 className="text-xl font-semibold">持仓仅在本机显示</h2>
      <p className="mt-3 text-sm leading-7 text-muted-foreground">公开站只提供市场扫描和研究记录。你的账户余额、持股数量和盈亏不会随网站发布。</p>
      <div className="mt-6 border-y py-5 text-sm leading-6">
        <p className="font-semibold">在自己的设备上查看</p>
        <p className="mt-2 text-muted-foreground">在装有富途 OpenD 的电脑上更新本机数据，再打开本机选股台。已配置私人数据源的设备会读取该来源。</p>
        <Link to="/guide?chapter=private" className="mt-3 inline-flex items-center gap-1 text-primary hover:underline">查看数据源说明 <ArrowRight size={15}/></Link>
      </div>
      <div className="mt-6 flex flex-wrap gap-3">
        {local && <Button onClick={() => setReadLocal(true)}>读取本机持仓</Button>}
        <Button asChild variant={local ? 'outline' : 'default'}><Link to="/watchlist">查看自选</Link></Button>
        <Button asChild variant="outline"><Link to="/">返回选股首页</Link></Button>
      </div>
    </section>
  </AppShell>
}

function ConnectedHoldings() {
  const { loading, error, positions, rows, retry } = usePortfolio()

  if (loading || error || !positions)
    return (
      <AppShell title="我的持仓">
        <div className="px-4 py-10 text-center">
          {loading ? <p role="status" className="text-muted-foreground">数据加载中…</p> : <>
            <p role="alert" className="text-red-600 mb-2">持仓数据加载失败：{error}</p>
            <p className="text-muted-foreground text-sm max-w-md mx-auto">
              持仓页只在本机版可用（需富途 OpenD 运行并在项目根目录执行 <code>refresh_data.py</code>）。
              云端部署的网页不含持仓数据——这是刻意的：持仓是隐私，不该上公网。
            </p>
          </>}
          {!loading && <Button className="mt-5 mr-2" onClick={retry}>重试加载持仓</Button>}
          <Button asChild variant="outline" className="mt-5"><Link to="/">返回选股首页</Link></Button>
        </div>
      </AppShell>
    )

  const funds = positions.funds?.[0]
  const totalHKD = rows.reduce((s, r) => s + toHKD(r.market_val, r.currency), 0)
  const dayPlHKD = rows.reduce((s, r) => s + toHKD(r.day_pl, r.currency), 0)
  const dayPlUSD = rows.filter((r) => r.currency === 'USD').reduce((s, r) => s + r.day_pl, 0)
  const usHKD = rows.filter((r) => r.market === 'US').reduce((s, r) => s + toHKD(r.market_val, r.currency), 0)
  const usPct = totalHKD > 0 ? (usHKD / totalHKD) * 100 : 0

  return (
    <AppShell
      title="我的持仓"
      subtitle={`数据更新于 ${positions.fetched_at}（本地数据，刷新请运行 refresh_data.py）`}
    >
      <div className="space-y-6 tabular-nums">
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          <Card>
            <CardHeader className="pb-2"><CardTitle className="text-sm text-muted-foreground">总资产</CardTitle></CardHeader>
            <CardContent><p className="text-2xl font-bold">{funds ? fmt(funds.total_assets) : '-'} <span className="text-sm font-normal text-muted-foreground">{funds?.currency}</span></p></CardContent>
          </Card>
          <Card>
            <CardHeader className="pb-2"><CardTitle className="text-sm text-muted-foreground">持仓市值</CardTitle></CardHeader>
            <CardContent><p className="text-2xl font-bold">{funds ? fmt(funds.market_val) : '-'} <span className="text-sm font-normal text-muted-foreground">{funds?.currency}</span></p></CardContent>
          </Card>
          <Card>
            <CardHeader className="pb-2"><CardTitle className="text-sm text-muted-foreground">可用现金</CardTitle></CardHeader>
            <CardContent><p className="text-2xl font-bold">{funds ? fmt(funds.cash) : '-'} <span className="text-sm font-normal text-muted-foreground">{funds?.currency}</span></p></CardContent>
          </Card>
          <Card>
            <CardHeader className="pb-2"><CardTitle className="text-sm text-muted-foreground">当日参考盈亏（按昨收估算）</CardTitle></CardHeader>
            <CardContent>
              <p className="text-2xl font-bold"><PnlText value={dayPlHKD} /> <span className="text-sm font-normal text-muted-foreground">HKD 折算</span></p>
              <p className="text-xs text-muted-foreground mt-1">其中美股部分 <PnlText value={dayPlUSD} suffix=" USD" /></p>
            </CardContent>
          </Card>
        </div>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm text-muted-foreground">市场分布（按市值折算港币）</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="flex h-3 w-full overflow-hidden rounded-full bg-muted">
              <div className="bg-blue-500" style={{ width: `${usPct}%` }} />
              <div className="bg-amber-500" style={{ width: `${100 - usPct}%` }} />
            </div>
            <div className="mt-2 flex gap-6 text-xs text-muted-foreground">
              <span><span className="inline-block w-2 h-2 rounded-full bg-blue-500 mr-1" />美股 {fmt(usPct, 1)}%</span>
              <span><span className="inline-block w-2 h-2 rounded-full bg-amber-500 mr-1" />港股 {fmt(100 - usPct, 1)}%</span>
              <span className="ml-auto">汇率按 1 USD ≈ 7.8 HKD 估算</span>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader><CardTitle className="text-base">持仓明细</CardTitle></CardHeader>
          <CardContent>
            <Table className="tabular-nums">
              <TableHeader>
                <TableRow>
                  <TableHead>标的</TableHead>
                  <TableHead className="text-right">数量</TableHead>
                  <TableHead className="text-right">成本价</TableHead>
                  <TableHead className="text-right">最新价</TableHead>
                  <TableHead className="text-right">市值</TableHead>
                  <TableHead className="text-right">浮动盈亏</TableHead>
                  <TableHead className="text-right">权重</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((r) => (
                  <TableRow key={r.code}>
                    <TableCell>
                      <div className="flex items-center gap-2">
                        <Badge variant={r.market === 'US' ? 'default' : 'secondary'}>{r.market}</Badge>
                        <div>
                          <div className="font-medium">{r.stock_name}</div>
                          <div className="text-xs text-muted-foreground">{r.code}</div>
                        </div>
                      </div>
                    </TableCell>
                    <TableCell className="text-right">{r.qty}</TableCell>
                    <TableCell className="text-right">{fmt(r.cost_price)}</TableCell>
                    <TableCell className="text-right">{fmt(r.last_price)}</TableCell>
                    <TableCell className="text-right">{fmt(r.market_val)} <span className="text-xs text-muted-foreground">{r.currency}</span></TableCell>
                    <TableCell className="text-right">
                      <PnlText value={r.pl_val} />
                      <div className="text-xs"><PnlText value={r.pl_ratio} suffix="%" /></div>
                    </TableCell>
                    <TableCell className="text-right">{totalHKD > 0 ? fmt((toHKD(r.market_val, r.currency) / totalHKD) * 100, 1) : '-'}%</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>

        <p className="text-center text-xs text-muted-foreground pb-6">
          本看板仅为个人持仓信息展示，不构成投资建议。红涨绿跌。
        </p>
      </div>
    </AppShell>
  )
}
