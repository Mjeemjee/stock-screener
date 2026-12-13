"""观察接近 52 周高点且近期日线波动与回撤较小的股票。"""

import numpy as np
import pandas as pd


META = {
    "id": "low_vol_quality_trend",
    "name": "低波稳健趋势 · 防高波回撤",
    "principle": "在接近 52 周高点的股票中，用已收盘日线的波动率和最大回撤过滤高波动候选，"
    "并以市值、历史成交额和正 PE 限定观察范围。",
    "source": "George & Hwang (2004), The 52-Week High and Momentum Investing；"
    "Baker, Bradley & Wurgler (2011), Benchmarks as Limits to Arbitrage: Understanding the Low-Volatility Anomaly。"
    "结合本库 M4 前向追踪中高波动能源股假突破回撤的归因设计。",
    "status": "watch",
    "markets": ["US", "HK"],
    "params": {
        "near_high_pct": 6.0,
        "max_volatility_20d_pct": 35.0,
        "max_drawdown_120d_pct": 18.0,
        "min_risk_sessions": 60,
        "min_market_val": 5e9,
        "min_median_turnover_20d": 2e7,
        "require_profitable": True,
    },
    "risk": "仅使用历史池内的有效风险观测。历史低波动和浅回撤仍可能遇到跳空或趋势反转，"
    "未来能否稳定盈利须由独立前瞻追踪验证。",
    "cloud_note": "仅覆盖 risk.py 历史池中 risk_status 为 available 的股票。"
    "风险指标缺失时排除该股，缺值保持原样。PE 优先用快照 TTM，缺失时用快照 PE。",
}

NUMERIC_FIELDS = (
    "off_52w_high_pct", "circular_market_val", "volatility_20d_pct",
    "drawdown_120d_pct", "risk_window_sessions", "median_turnover_20d",
)
PE_FIELDS = ("pe_ttm_ratio", "pe_ratio")


def required_fields(params):
    p = {**META["params"], **(params or {})}
    fields = ["code", "risk_status", *NUMERIC_FIELDS]
    if p["require_profitable"]:
        fields.append(PE_FIELDS)
    return fields


def run(df, params):
    p = {**META["params"], **(params or {})}
    fields = ["code", "risk_status", *NUMERIC_FIELDS]
    if df.empty or any(field not in df for field in fields):
        return df.iloc[:0].copy().assign(reason="")

    numeric = df[list(NUMERIC_FIELDS)].apply(pd.to_numeric, errors="coerce")
    numeric = numeric.replace([np.inf, -np.inf], np.nan)
    volatility = numeric["volatility_20d_pct"]
    mask = (
        df["code"].notna()
        & df["risk_status"].eq("available")
        & (numeric["risk_window_sessions"] >= p["min_risk_sessions"])
        & (volatility > 0)
        & (volatility <= p["max_volatility_20d_pct"])
        & numeric["drawdown_120d_pct"].between(-p["max_drawdown_120d_pct"], 0)
        & numeric["off_52w_high_pct"].between(-p["near_high_pct"], 0.5)
        & (numeric["circular_market_val"] >= p["min_market_val"])
        & (numeric["median_turnover_20d"] >= p["min_median_turnover_20d"])
    )
    if p["require_profitable"]:
        pe = df.reindex(columns=PE_FIELDS).apply(pd.to_numeric, errors="coerce")
        pe = pe.replace([np.inf, -np.inf], np.nan)
        mask &= pe["pe_ttm_ratio"].fillna(pe["pe_ratio"]).gt(0)

    hits = df.loc[mask].copy()
    hits[list(NUMERIC_FIELDS)] = numeric.loc[mask]
    hits["reason"] = [
        f"距52周高点 {high:+.2f}%，20日年化波动 {vol:.2f}%，"
        f"120日最大回撤 {drawdown:.2f}%，20日中位成交额 {turnover / 1e6:,.2f} 百万原币"
        for high, vol, drawdown, turnover in hits[[
            "off_52w_high_pct", "volatility_20d_pct", "drawdown_120d_pct", "median_turnover_20d"
        ]].itertuples(index=False, name=None)
    ]
    return hits.sort_values(
        ["volatility_20d_pct", "off_52w_high_pct", "code"], ascending=[True, False, True]
    )
