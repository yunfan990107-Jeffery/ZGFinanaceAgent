"""
砖型图信号检测 (brick_signals.py)
=================================
逐日检测绿转强红信号。

信号条件（全部满足）:
  1. 绿转红 (green_to_red)
  2. 强红 (strength > BRICK_STRONG_RATIO = 0.67)
  3. 价在黄线上 (close > yellow_line)
  4. 白线 > 黄线 (双线多头)
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd
import numpy as np
from core.indicators import calc_brick, yellow_line, white_line
from config import BRICK_STRONG_RATIO


WARMUP_BARS = 120  # 需要黄线（114日）预热


def detect_brick_signals(df: pd.DataFrame) -> pd.DataFrame:
    """
    对全量 K-line 逐日检测砖型图信号。

    Parameters
    ----------
    df : DataFrame with [date, open, high, low, close, volume]

    Returns
    -------
    DataFrame with columns:
        date, close, g2r, strength, strong, above_yl, wl_gt_yl, signal
    """
    if df is None or len(df) < WARMUP_BARS:
        return pd.DataFrame()

    c = df["close"]
    h = df["high"]
    l = df["low"]

    # 预计算全部指标
    bc = calc_brick(h, l, c)
    yl = yellow_line(c)
    wl = white_line(c)

    g2r = bc["green_to_red"].values
    strength = bc["strength"].values
    c_arr = c.values
    yl_arr = yl.values
    wl_arr = wl.values

    n = len(df)
    records = []

    for i in range(WARMUP_BARS, n):
        # 绿转红
        if not bool(g2r[i]):
            continue
        # 强红
        if float(strength[i]) <= BRICK_STRONG_RATIO:
            continue
        # 价在黄线上
        if float(c_arr[i]) <= float(yl_arr[i]):
            continue
        # 白线 > 黄线
        if float(wl_arr[i]) <= float(yl_arr[i]):
            continue

        records.append({
            "idx": i,  # 原始K线索引，engine需要用它定位数据
            "date": df["date"].iloc[i],
            "close": round(float(c_arr[i]), 2),
            "g2r": True,
            "strength": round(float(strength[i]), 4),
            "above_yl": True,
            "wl_gt_yl": True,
            "signal": True,
        })

    if not records:
        return pd.DataFrame()

    return pd.DataFrame(records)
