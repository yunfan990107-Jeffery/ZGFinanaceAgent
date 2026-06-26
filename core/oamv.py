"""
OAMV活跃市值 (oamv.py)
======================
0AMV(活筹指数/活跃市值) = SMA(全市场成交金额, 10, 1)

指南针专有指标，核心逻辑是对沪深两市总成交金额做10日加权移动平均。
通过0AMV日涨跌幅识别波段启动/结束窗口。

波段窗口规则:
  启动: 0AMV日涨幅 >= +4%（或2-3日累计）
  结束: 出现首个日跌幅 < -2.3%
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd
import numpy as np
from typing import List, Tuple, Optional

from core.data_engine import Engine
from config import OAMV_DANGER_PCT

# 沪深指数代码
SH_INDEX = "999999"    # 上证综合指数
SZ_INDEX = "399106"    # 深证综合指数
WINDOW_START_PCT = 4.0  # +4% 波段启动


def _sma_recursive(values: np.ndarray, n: int = 10) -> np.ndarray:
    """
    通达信 SMA 递归算法:
    SMA = (SMA_prev * (N - M) + Value * M) / N, 其中 M=1
    """
    result = np.full_like(values, np.nan, dtype=float)
    if len(values) < n:
        return result
    result[n - 1] = np.mean(values[:n])
    for i in range(n, len(values)):
        result[i] = (result[i - 1] * (n - 1) + values[i]) / n
    return result


def get_oamv_df(de: Engine, n: int = 600) -> Optional[pd.DataFrame]:
    """
    计算0AMV活跃市值序列。

    方法: 从沪深两市指数获取总成交金额 → SMA(总金额, 10, 1)
    返回DataFrame: date / oamv / oamv_pct
    """
    sh = de.klines(SH_INDEX, n)
    sz = de.klines(SZ_INDEX, n)
    if sh is None or sz is None:
        return None

    sh = sh[["date", "amount"]].rename(columns={"amount": "sh_amount"}).copy()
    sz = sz[["date", "amount"]].rename(columns={"amount": "sz_amount"}).copy()

    merged = pd.merge(sh, sz, on="date", how="inner").sort_values("date")
    if len(merged) == 0:
        return None

    merged["total_amount"] = merged["sh_amount"] + merged["sz_amount"]

    # 0AMV = SMA(总成交金额, 10, 1)
    oamv_vals = _sma_recursive(merged["total_amount"].values, 10)
    merged["oamv"] = oamv_vals

    # 日涨跌幅(%)
    merged["oamv_pct"] = np.where(
        pd.notna(merged["oamv"]),
        np.append(np.nan, np.diff(merged["oamv"].values) / merged["oamv"].values[:-1] * 100),
        np.nan,
    )

    return merged[["date", "oamv", "oamv_pct"]].reset_index(drop=True)


def compute_windows(df: pd.DataFrame) -> List[Tuple[str, str]]:
    """
    基于0AMV日涨跌幅计算可交易窗口。

    Returns
    -------
    list of (start_date_str, end_date_str)
    """
    valid = df.dropna(subset=["oamv_pct"]).reset_index(drop=True)
    if len(valid) == 0:
        return []

    pct = valid["oamv_pct"].values
    dates = valid["date"].values

    windows = []
    in_window = False
    start_date = None

    for i in range(len(pct)):
        if not in_window:
            # 窗口启动: 单日>=4% 或 连续2日累计>=4%
            if pct[i] >= WINDOW_START_PCT:
                in_window = True
                start_date = str(pd.Timestamp(dates[i]))[:10]
            elif i + 1 < len(pct):
                cum2 = pct[i] + pct[i + 1]
                if cum2 >= WINDOW_START_PCT:
                    in_window = True
                    start_date = str(pd.Timestamp(dates[i]))[:10]
        else:
            # 窗口结束: 首次跌破生死线
            if pct[i] < OAMV_DANGER_PCT:
                in_window = False
                windows.append((start_date, str(pd.Timestamp(dates[i]))[:10]))

    if in_window and start_date is not None:
        windows.append((start_date, str(pd.Timestamp(dates[-1]))[:10]))

    return windows


def is_in_window(date_str: str, windows: List[Tuple[str, str]]) -> bool:
    """判断日期是否在任意波段窗口内（含边界）"""
    for start, end in windows:
        if start <= date_str <= end:
            return True
    return False
