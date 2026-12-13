import { Link } from 'react-router'
import AppShell from '@/components/AppShell'
import { Card, CardContent, CardHeader } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'

function Code({ children }: { children: string }) {
  return (
    <pre className="mt-2 rounded-md bg-muted px-3 py-2 text-xs overflow-x-auto select-all">{children}</pre>
  )
}

export default function Guide() {
  return (
    <AppShell title="策略进化指南" subtitle="策略库如何长大、回测拼图怎么玩、以及这个网站的边界">
      <div className="mx-auto max-w-3xl space-y-4">
        <Card>
          <CardHeader className="pb-2"><h2 data-slot="card-title" className="text-base font-semibold leading-none">这个网站的核心：策略库会不断长大</h2></CardHeader>
          <CardContent className="text-sm text-muted-foreground space-y-2">
            <p>选股不是一套死规则。每个策略是 <code>screener/strategies/</code> 下的一个独立文件，自带原理、来源、适用市场、参数和风险提示。看到任何有意思的策略——一篇文章、一个研报观点、甚至一句话思路——直接发给我，剩下的我来。</p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2"><h2 data-slot="card-title" className="text-base font-semibold leading-none">提出策略后，我会做的事</h2></CardHeader>
          <CardContent className="text-sm text-muted-foreground space-y-2">
            <p><b>① 识别与拆解</b>：把策略的核心逻辑提炼成可执行的筛选条件（什么算低估、什么算突破、阈值多少）。</p>
            <p><b>② 适用性分析</b>：对照美股/港股的市场结构逐条核对——数据拿不拿得到、流动性差异、做空机制、小盘股质量、策略在什么行情下会失效。</p>
            <p><b>③ 落地入库</b>：写成策略模块，状态先标 <Badge variant="secondary">观察中</Badge>，跑真实数据验证输出是否合理。</p>
            <p><b>④ 由你拍板</b>：网站策略库里能看到所有策略（含观察中），你认可后调为 <Badge>启用中</Badge>，不合适就 <Badge variant="outline">暂停</Badge>。</p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2"><h2 data-slot="card-title" className="text-base font-semibold leading-none">数据从哪里来（云端免挂机）</h2></CardHeader>
          <CardContent className="text-sm text-muted-foreground space-y-2">
            <p>GitHub Actions 计划每周一至周六北京时间 21:22 启动扫描。实际更新时间以页面显示为准。</p>
            <Code>{`港股宇宙：港交所官方证券列表（普通股 2,700+ 只）
美股宇宙：NASDAQ 官方 screener（NYSE/NASDAQ/AMEX 6,600+ 只）
行情快照：腾讯 qt.gtimg.cn 批量接口（价格/涨跌/PE/市值/52周高低）
港美股财务：东方财富（东财）F10 与腾讯快照免费双源核验
腾讯前复权 K 线路由：港股 hkfqkline、美股 usfqkline
历史日线：港股优先腾讯、东财补缺，美股优先东财，两个市场均由雅虎兜底
美股退市补缺：经价格核对后可用新浪补齐指定交易日
回测基准：标普500 / 恒生指数；股票池 = 当日成交额 Top 300/市场`}</Code>
            <p>在<Link to="/lab/ops" className="underline">运行闭环</Link>查看扫描状态、财务核验覆盖率、实验进度和追踪告警。</p>
            <p>行情和财务数据使用免费公开来源。本地扫描命令如下。</p>
            <Code>python -m screener.cloud_engine</Code>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2"><h2 data-slot="card-title" className="text-base font-semibold leading-none">回测拼图：多个策略组合着用</h2></CardHeader>
          <CardContent className="text-sm text-muted-foreground space-y-2">
            <p>回测页的策略不再是单选——点「＋」把多个策略块拼在一起，每块有自己的参数和权重：</p>
            <p><b>买入表决三选一</b>：全部同意才买（信号少而稳）/ 任一同意即买（信号多而杂）/ 加权投票（同意的块权重占比 ≥ 阈值才买，信任哪个策略就给它加大权重）。</p>
            <p><b>卖出</b>：默认任一块发出出场信号就卖（风控优先），也可切成全部块同意才卖。</p>
            <p><b>代码模式</b>：点「代码」切换到 JSON 视图，直接改数字、整块复制粘贴都行，点「应用代码」即生效——参数写超范围会自动收敛回合法区间，写错了会告诉你哪一行有问题。</p>
            <p>一个好用的起手组合：<Badge variant="secondary">均线交叉</Badge> + <Badge variant="secondary">N日新高突破</Badge> 加权投票 ≥50%——趋势与突破互相确认，比单用一个信号更耐震荡。</p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2"><h2 data-slot="card-title" className="text-base font-semibold leading-none">全天候本机部署（预留）</h2></CardHeader>
          <CardContent className="text-sm text-muted-foreground space-y-2">
            <p>云端由 GitHub Actions 扫描、Pages 托管。本机可通过富途 OpenD 按需刷新行情和持仓，数据覆盖范围取决于账户权限。</p>
            <p>标准拓扑为三段式：</p>
            <Code>{`① Futu OpenD 在该机常驻并保持登录（行情网关，不涉及交易）
② refresh_data.py 定时运行（如每小时），把最新快照写入本机数据目录
③ 本机静态服务对外提供该目录（如 http://192.168.x.x:8080/data）`}</Code>
            <p>随后在任何设备上打开本站，附加一次数据源参数即可改读本机数据，选择会被浏览器记住：</p>
            <Code>{`?data=http://192.168.x.x:8080/data   → 改从本机取数
?data=local                       → 恢复云端默认`}</Code>
            <p>说明：该参数只改变数据的来源，不改变网站本体；云端数据仍每日更新，可随时作为回退。持仓类隐私数据（positions / quotes）只应经此本机通道分发，不会、也不应出现在公网部署中。</p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2"><h2 data-slot="card-title" className="text-base font-semibold leading-none">常见问题</h2></CardHeader>
          <CardContent className="text-sm text-muted-foreground space-y-3">
            <div>
              <h3 className="font-medium text-foreground">某期某策略命中为 0，是坏了吗？</h3>
              <p>先看策略是否正常运行。核验覆盖不足或盘中仅供参考时，策略可能无法筛选。若数据齐全，零命中表示当期没有股票同时满足条件。</p>
            </div>
            <div>
              <h3 className="font-medium text-foreground">低波质量趋势观察策略怎么选股？</h3>
              <p>「低波稳健趋势 · 防高波回撤」（<code className="break-all">low_vol_quality_trend</code>）从接近 52 周高点的港美股中，筛选市盈率为正、市值和成交额达标的股票，再检查 20 日年化波动率和近 120 日最大回撤。缺少有效风险数据的股票会被排除。历史波动较小，仍可能遇到跳空或趋势反转。</p>
            </div>
            <div>
              <h3 className="font-medium text-foreground">筛出来的股票能直接买吗？</h3>
              <p>不能。这是量化初筛名单，每个策略卡片下方都写着它的失效场景，买入前务必人工复核基本面。</p>
            </div>
            <div>
              <h3 className="font-medium text-foreground">我想调整某个策略的参数/阈值？</h3>
              <p>选股策略的参数直接告诉我即可（如「把动量突破的市值门槛提到 50 亿」），我会改参数并重新扫描；回测策略的参数在<Link to="/backtest" className="underline">回测页</Link>自己拖数字就能实时重跑。</p>
            </div>
            <div>
              <h3 className="font-medium text-foreground">回测结果可信吗？</h3>
              <p>回测用于「快速排除明显没用的想法」，不是收益承诺。已知的系统性偏差都写在回测页底部：股票池按今日成交额选取（幸存者偏差，结果偏乐观）、前复权口径、T+1 成交、允许零碎股。策略真要用，先过回测、再过人工复核。</p>
            </div>
            <div>
              <h3 className="font-medium text-foreground">云端版和本机版有什么区别？</h3>
              <p>云端用东财 F10 与腾讯快照交叉核验港美股估值和股息数据，缺失值不按零处理。「低估值高股息」两项观察策略分开追踪，港股版（<code>value_dividend_hk</code>）按港股上市股份市值筛选，美股版（<code>value_dividend_us</code>）按美元总市值筛选。本机富途版按流通市值筛选，三者口径不同。</p>
            </div>
          </CardContent>
        </Card>

        <p className="text-center text-xs text-muted-foreground pb-6">本工具仅作研究筛选，不构成投资建议。</p>
      </div>
    </AppShell>
  )
}
