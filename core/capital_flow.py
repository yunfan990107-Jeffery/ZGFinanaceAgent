"""
资金流向数据获取 (capital_flow.py)
====================================
通过东方财富API获取个股资金流向（主力净流入/超大单/大单/中单/小单）。
当东方财富API不可用时，自动回退到基于TDX量价数据的代理估算。

用法:
    from core.capital_flow import fetch_capital_flow
    flow = fetch_capital_flow("601179", klines_df=df)
    # {"flows": [...], "total_5d": 2.1, "total_10d": 3.5, "trend": "inflow"}
"""

import logging
from typing import Optional

import numpy as np
import pandas as pd
import requests

log = logging.getLogger("capital-flow")

EAST_MONEY_URL = "https://push2.eastmoney.com/api/qt/stock/fflow/daykline/get"
TIMEOUT = 6


def _market(code: str) -> int:
    """Determine East Money market code: 1=SH, 0=SZ"""
    return 1 if code and code[0] in "56789" else 0


def _fetch_from_eastmoney(code: str, days: int = 10) -> Optional[list]:
    """尝试从东方财富API获取资金流向原始数据。"""
    try:
        secid = f"{_market(code)}.{code}"
        params = {
            "secid": secid,
            "fields1": "f1,f2,f3,f7",
            "fields2": "f51,f52,f53,f54,f55,f56,f57",
            "lmt": str(days),
        }
        headers = {"User-Agent": "Mozilla/5.0", "Referer": "https://data.eastmoney.com/"}
        r = requests.get(EAST_MONEY_URL, params=params, headers=headers, timeout=TIMEOUT)
        r.raise_for_status()
        data = r.json()
        klines = data.get("data", {}).get("klines", [])
        if not klines:
            return None

        flows = []
        for line in klines:
            parts = line.split(",")
            if len(parts) < 7:
                continue
            flows.append({
                "date": parts[0],
                "main_net": round(float(parts[1]) / 1e8, 2),
                "super_large": round(float(parts[5]) / 1e8, 2),
                "large": round(float(parts[4]) / 1e8, 2),
                "medium": round(float(parts[3]) / 1e8, 2),
                "small": round(float(parts[2]) / 1e8, 2),
            })
        return flows if flows else None
    except Exception:
        return None


def _proxy_from_tdx(klines_df: pd.DataFrame, days: int = 10) -> Optional[list]:
    """
    从TDX量价数据代理估算资金流向。

    方法:
      日净流量 = (close - open) / (high - low + ε) × amount × 系数
      (close - open)/(high - low) 反映当日多空力量对比
      amount = close × volume 为当日成交额
      系数0.618假设主力占比61.8%（黄金分割比例）
    """
    try:
        df = klines_df.tail(days + 5).copy()  # 多取一些用于计算
        if df is None or len(df) < 3:
            return None

        c = df["close"].values.astype(float)
        o = df["open"].values.astype(float)
        h = df["high"].values.astype(float)
        lv = df["low"].values.astype(float)
        v = df["volume"].values.astype(float)

        # 成交额(亿元) = close * volume
        amount = (c * v) / 1e8

        # 多空力量比，[-1, 1]区间
        hl_range = np.maximum(h - lv, 1e-10)
        force_ratio = (c - o) / hl_range
        force_ratio = np.clip(force_ratio, -1, 1)

        # 量价净流向 = 成交额 * 多空比
        # 注：这是价格驱动的总净流向，不区分主力/散户。
        # 方向性参考可用，数值精度不可用。
        net_flows = amount * force_ratio

        # 获取日期
        dates = []
        if "date" in df.columns:
            dates = [str(d)[:10] for d in df["date"].values]
        elif "datetime" in df.columns:
            dates = [str(d)[:10] for d in df["datetime"].values]
        else:
            dates = [f"day_{i}" for i in range(len(df))]

        flows = []
        for i in range(len(dates)):
            flows.append({
                "date": dates[i],
                "main_net": round(net_flows[i], 2),
                "super_large": None,
                "large": None,
                "medium": None,
                "small": None,
                "proxy": True,
            })

        # 只返回最后 days 天
        return flows[-days:]

    except Exception as e:
        log.warning("TDX代理估算失败: %s", e)
        return None


def fetch_capital_flow(code: str, days: int = 10,
                       klines_df: Optional[pd.DataFrame] = None) -> Optional[dict]:
    """
    获取个股资金流向数据。

    优先从东方财富API获取真实数据，失败则使用TDX量价代理估算。

    Args:
        code: 股票代码
        days: 获取天数
        klines_df: TDX K线DataFrame（用于代理估算回退），需含close/open/high/low/volume

    Returns:
        {
            "code": str, "flows": [...],
            "total_5d": float, "total_10d": float,
            "flow_5d_days": int, "trend": str,
            "source": "eastmoney" | "proxy"
        }
    """
    flows = _fetch_from_eastmoney(code, days)

    if flows is None and klines_df is not None:
        flows = _proxy_from_tdx(klines_df, days)
        if flows:
            log.info("%s: 使用TDX代理估算资金流向", code)

    if flows is None:
        return None

    source = "eastmoney" if not flows[0].get("proxy") else "proxy"
    main_nets = [f["main_net"] for f in flows if f["main_net"] is not None]

    if not main_nets:
        return None

    total_5d = round(sum(main_nets[:5]), 2) if len(main_nets) >= 5 else round(sum(main_nets), 2)
    total_10d = round(sum(main_nets), 2)
    flow_5d_days = sum(1 for v in main_nets[:5] if v > 0)

    if flow_5d_days >= 4:
        trend = "inflow"
    elif flow_5d_days <= 1:
        trend = "outflow"
    else:
        trend = "mixed"

    return {
        "code": code,
        "source": source,
        "flows": flows,
        "total_5d": total_5d,
        "total_10d": total_10d,
        "flow_5d_days": flow_5d_days,
        "trend": trend,
    }


def compute_sector_flow(stock_flows: list) -> dict:
    """
    汇总板块级别的资金流向。

    Args:
        stock_flows: list of fetch_capital_flow() 返回值

    Returns:
        {
            "total_5d": float, "avg_5d_per_stock": float,
            "inflow_stock_count": int, "total_stock_count": int,
            "inflow_ratio": float, "trend": str,
            "data_source": str
        }
    """
    valid = [f for f in stock_flows if f is not None]
    if not valid:
        return {
            "total_5d": 0, "avg_5d_per_stock": 0,
            "inflow_stock_count": 0, "total_stock_count": 0,
            "inflow_ratio": 0, "trend": "unknown",
            "data_source": "none",
        }

    total_5d = round(sum(f["total_5d"] for f in valid), 2)
    inflow_count = sum(1 for f in valid if f["total_5d"] > 0)
    sources = set(f.get("source", "") for f in valid)

    if inflow_count >= len(valid) * 0.7:
        trend = "inflow"
    elif inflow_count <= len(valid) * 0.3:
        trend = "outflow"
    else:
        trend = "mixed"

    return {
        "total_5d": total_5d,
        "avg_5d_per_stock": round(total_5d / len(valid), 2) if valid else 0,
        "inflow_stock_count": inflow_count,
        "total_stock_count": len(valid),
        "inflow_ratio": round(inflow_count / len(valid), 2) if valid else 0,
        "trend": trend,
        "data_source": "proxy" if "proxy" in sources and "eastmoney" not in sources else "eastmoney",
    }
