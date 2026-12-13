# 回测策略模块规范

一个文件 = 一个回测策略。放在本目录（`src/backtest/strategies/`）下，构建期自动发现（`import.meta.glob`），**新增策略不需要改动任何其他代码**。

## 最小模板

```ts
import { sma, crossUp, crossDown } from '../engine'
import type { StrategyModule } from '../types'

export const strategy: StrategyModule = {
  id: 'my-strategy',           // 唯一、小写连字符
  name: '我的策略',             // 网页下拉框显示名
  description: '原理、适用环境、主要风险，说人话。',
  params: [
    // 网页表单按此自动生成（数字输入框，带 min/max/step 约束）
    { key: 'period', label: '周期', default: 20, min: 5, max: 120, step: 1 },
  ],
  prepare(bars, p) {
    // bars: 单只股票的日K（前复权，升序），p: 用户调好的参数
    // 返回与 bars 等长的两个布尔数组：
    //   entries[i] = 第 i 根收盘出现买入信号（次一根开盘成交）
    //   exits[i]   = 第 i 根收盘出现卖出信号（次一根开盘成交）
    const closes = bars.map((b) => b.c)
    const m = sma(closes, Math.round(p.period))
    ...
    return { entries, exits }
  },
}
```

## 规则

1. **无未来函数**：`entries[i]`/`exits[i]` 只能用 ≤ i 的数据计算（用 `rollingMaxPrev` 等"不含当根"工具时自行注意口径）。
2. **纯函数**：prepare 不发起网络请求、不读全局状态；同一输入必须同一输出。
3. **参数取值**：`p[key]` 一律为 number；需要整数时自行 `Math.round`。
4. **工具函数**：`sma / ema / rsi / macd / rollingMaxPrev / rollingMinPrev / rollingStd / crossUp / crossDown` 由 `../engine` 提供，优先复用。
5. **共用交易规则**：收盘信号最早在下一次可成交开盘执行，先卖后买。单标的模式等权分仓，每笔买卖分别扣单边成本。止损、止盈用收盘判断，最大持有 K 线数包含建仓日，触发后等待可成交的开盘。交易表的持有天数仍为两次成交相隔的 K 线数。
6. 出场若只依赖策略信号不够，提示用户在高级参数里加止损——在 description 里写明。

日线成交量仅用于判定历史开盘是否存在可用的成交机会。零量、缺 K 线或开盘价无效时跳过该开盘。策略和因子只接收有效、有成交的 K 线。估值用有效收盘，缺失时沿用最近有效价格。回测终日如果有可用收盘，则按该收盘价独立做期末清算并扣卖出成本，其他持仓继续按最近有效价格估值。指标的最大回撤报正值 `0–100%`，图表回撤序列以 `0% 到 -100%` 绘制。

支撑阻力快照 `computeLevels(bars, end, opts)` 使用截至 `end` 的 K 线。ZigZag 极值需等反转收盘确认，盘中高低顺序不明时等待后续 K 线。滚动策略在刷新时传入信号根之前的收盘截点，当前 K 线只用于判断回踩、突破或失守。

## 横截面轮动（另一类引擎）

单标的策略模块（上面这一套）与横截面轮动是两类不同的回测结构：

- 单标的：`engine.ts`，每只股票独立出信号，等权分仓、最多持有 N 只。
- 横截面轮动：`rotation.ts`，固定池内打分排名，满仓持有单一标的，乘法换仓阈值（挑战者 > 持仓 × 阈值）才换仓。

轮动的两腿都能在同一开盘成交时才换仓并计数。遇到不可成交的轮动订单会用当日收盘重新排名，风控卖单保留到可成交开盘。提高阈值可以抑制同一持仓、同一横截面分数下的换仓；跨整段比较时，先前的决策会改变后续持仓，累计换仓次数可能不单调。

三因子的数学定义抽在 `threeFactors.ts`（biasScore / slopeR2Score / efficiencyScore），
单标的策略模块与轮动引擎共用同一份实现，保证口径一致。

轮动回归（含样本外验证）：
```bash
cd portfolio-board
node scripts/validate-rotation.cjs          # 数学自洽 / 满仓单标的 / 阈值与成本单调 / 样本外区间
node scripts/crosscheck-rotation.cjs <ref.json>   # 与原文 Python 参考实现逐日交叉验证
# 生成参考分：cd .. && python scripts/ref_rotation.py > ref.json
```

ETF 池数据由 `screener/etf_fetch.py` 生成（东财前复权），产出 `public/data/history/etf.json`。

## 入库流程

新策略文件 → `npm run build` 通过 → 回测页验证结果合理（对照已知行情段）→ 在 `releases/TEST_REPORT.md` 记录验证 → 完成。

回归验证（改动引擎或策略后建议跑）：

```bash
# 在仓库根目录运行，使用本地 TypeScript 和 Node，无需预编译
node --test portfolio-board/src/lib/*.test.cjs

cd portfolio-board
npx tsc src/backtest/engine.ts src/backtest/combo.ts src/backtest/srLevels.ts src/backtest/strategies/maCross.ts \
  src/backtest/strategies/breakout.ts src/backtest/strategies/rsiReversal.ts \
  src/backtest/strategies/bollingerRevert.ts src/backtest/strategies/macdCross.ts \
  src/backtest/strategies/srBounce.ts src/backtest/strategies/srBreakout.ts \
  src/backtest/strategies/biasMomentum.ts src/backtest/strategies/priceEfficiency.ts \
  src/backtest/strategies/slopeR2.ts src/backtest/rotation.ts \
  --outDir .bt-test --module commonjs --target es2020 --moduleResolution node --skipLibCheck
# 在 .bt-test/ 写入 {"type":"commonjs"} 的 package.json（项目根是 ESM，需要覆盖）
node scripts/validate-backtest.cjs                   # 在 portfolio-board 根目录运行
```

手工历史行情脚本用上述编译产物。编译列表排除 `strategies/index.ts`，其中的 `import.meta.glob` 由 Vite 处理。新增策略时同步更新两份回归的模块清单，历史行情脚本从各策略的参数定义读取默认值。
