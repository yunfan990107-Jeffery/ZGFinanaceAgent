"""
排雷模块 (risk_guard.py)
========================
7项红旗检测：5出货形态 + 2技术丑态
SAFE(0) / CAUTION(1-2) / DANGER(≥3)

统一使用 core.indicators 中的白线/黄线，零重复。
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd
import numpy as np
from typing import Dict
from core.indicators import white_line
from config import (RISK_S1_DROP_PCT, RISK_S1_VOL_RATIO,
                    RISK_UPPER_SHADOW, RISK_YIN_VOL_RATIO,
                    RISK_CONSEC_YIN, RISK_60D_GAIN_DANGER)


def risk_scan(df: pd.DataFrame) -> Dict:
    """
    排雷扫描 — 输入标准K线DataFrame(open/high/low/close/volume)
    返回: {level, flags, details}
    """
    c, o, h, l, v = df["close"], df["open"], df["high"], df["low"], df["volume"]
    flags = []
    vol_ma = v.rolling(10, min_periods=1).mean()
    n = len(c)

    # 1. S1放量大阴(近5日)
    for i in range(max(n-5, 1), n):
        chg = (float(c.iloc[i]) - float(c.iloc[i-1])) / float(c.iloc[i-1]) * 100
        if chg < RISK_S1_DROP_PCT and float(v.iloc[i]) > float(vol_ma.iloc[i]) * RISK_S1_VOL_RATIO:
            flags.append("S1放量大阴"); break

    # 2. 长上影阴线(近3日)
    for i in range(max(n-3, 0), n):
        body = abs(float(c.iloc[i]) - float(o.iloc[i]))
        shadow = float(h.iloc[i]) - max(float(c.iloc[i]), float(o.iloc[i]))
        if body > 0 and shadow > body * RISK_UPPER_SHADOW and float(c.iloc[i]) < float(o.iloc[i]):
            flags.append("长上影阴线"); break

    # 3. 阴量超阳量(近10日)
    yang_v = [float(v.iloc[i]) for i in range(max(n-10, 0), n) if float(c.iloc[i]) >= float(o.iloc[i])]
    yin_v  = [float(v.iloc[i]) for i in range(max(n-10, 0), n) if float(c.iloc[i]) < float(o.iloc[i])]
    if yang_v and yin_v and np.mean(yin_v) > np.mean(yang_v) * RISK_YIN_VOL_RATIO:
        flags.append("阴量超阳量")

    # 4. 连续阴线(近5日≥4阴)
    yin_cnt = sum(1 for i in range(max(n-5, 0), n) if float(c.iloc[i]) < float(o.iloc[i]))
    if yin_cnt >= RISK_CONSEC_YIN:
        flags.append(f"连续{yin_cnt}阴")

    # 5. 连续3日破白线
    wl = white_line(c)
    if n >= 3 and all(float(c.iloc[i]) < float(wl.iloc[i]) for i in range(-3, 0)):
        flags.append("连续3日破白线")

    # 6. 60日涨幅过大
    if n >= 60:
        low60 = float(c.tail(60).min())
        gain = (float(c.iloc[-1]) - low60) / low60 * 100
        if gain > RISK_60D_GAIN_DANGER:
            flags.append(f"60日涨{gain:.0f}%")

    # 7. 量价背离(价新高量萎缩)
    if n >= 20:
        if float(c.iloc[-1]) >= float(c.tail(20).max()) and float(v.iloc[-1]) < float(v.tail(20).mean()) * 0.6:
            flags.append("量价背离")

    nf = len(flags)
    level = "SAFE" if nf == 0 else ("CAUTION" if nf <= 2 else "DANGER")
    return {"level": level, "flags": nf, "details": flags}
