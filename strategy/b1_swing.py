"""
B1波段策略 — 少妇战法12维模型 (b1_swing.py)
=============================================
Z哥B1买点量化：J值超卖 + 双线多头 + 缩量 + 完美图形
12维全部通过 = 满分信号；≥8维 = 进入候选池。

    from strategy.b1_swing import b1_scan
    result = b1_scan(df)   # df = 标准K线DataFrame
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd
import numpy as np
from typing import Dict
from core.indicators import white_line, yellow_line, calc_kdj
from config import B1_J_THRESHOLD, B1_LOOKBACK


def b1_scan(df: pd.DataFrame) -> Dict:
    """
    B1波段12维扫描

    Parameters
    ----------
    df : DataFrame with columns [open, high, low, close, volume]

    Returns
    -------
    dict: signal(bool), dims(int), details(dict), kv(dict)
    """
    c, o, h, l, v = df["close"], df["open"], df["high"], df["low"], df["volume"]
    n = len(c)
    wl = white_line(c)
    yl = yellow_line(c)
    kdj = calc_kdj(h, l, c)
    j_val = float(kdj["J"].iloc[-1])
    k_val = float(kdj["K"].iloc[-1])
    vol_ma = v.rolling(10, min_periods=1).mean()
    lb = min(B1_LOOKBACK, n - 1)

    det = {}

    # 1. 趋势起点(近30日存在KDJ金叉)
    cross = False
    for i in range(max(n - lb, 1), n):
        if float(kdj["K"].iloc[i]) > float(kdj["D"].iloc[i]) and float(kdj["K"].iloc[i-1]) <= float(kdj["D"].iloc[i-1]):
            cross = True; break
    det["1.趋势起点(金叉≤30天)"] = cross

    # 2. 双线多头
    det["2.双线多头(白>黄)"] = float(wl.iloc[-1]) > float(yl.iloc[-1])

    # 3. 价在黄线上方(零容差 — 铁律：收盘必须站稳黄线)
    det["3.价在黄线上方"] = float(c.iloc[-1]) > float(yl.iloc[-1])

    # 4. KDJ金叉确认
    det["4.KDJ金叉确认"] = float(kdj["K"].iloc[-1]) > float(kdj["D"].iloc[-1])

    # 5. 肌肉特征(30日内≥2次倍量阳)
    mc = 0
    for i in range(max(n - lb, 0), n):
        if float(c.iloc[i]) > float(o.iloc[i]) and float(v.iloc[i]) > float(vol_ma.iloc[i]) * 1.9:
            mc += 1
    det["5.肌肉特征(≥2倍量阳)"] = mc >= 2

    # 6. 能量守恒(阴量<倍量阳)
    max_vol_yang = 0
    for i in range(max(n - lb, 0), n):
        if float(c.iloc[i]) > float(o.iloc[i]) and float(v.iloc[i]) > float(vol_ma.iloc[i]) * 1.5:
            max_vol_yang = max(max_vol_yang, float(v.iloc[i]))
    yin_vols = [float(v.iloc[i]) for i in range(max(n-5, 0), n) if float(c.iloc[i]) < float(o.iloc[i])]
    recent_yin = max(yin_vols) if yin_vols else 0
    det["6.能量守恒(阴量<倍量阳)"] = recent_yin < max_vol_yang if max_vol_yang > 0 else False

    # 7. 抛压监控(近5日放量阴≤1次)
    big_yin = sum(1 for i in range(max(n-5, 0), n)
                  if float(c.iloc[i]) < float(o.iloc[i]) and float(v.iloc[i]) > float(vol_ma.iloc[i]) * 1.3)
    det["7.抛压监控(放量阴≤1)"] = big_yin <= 1

    # 8. 量王阳线(20日内存在)
    has_king = False
    v_max20 = float(v.tail(20).max()) if n >= 20 else float(v.max())
    for i in range(max(n-20, 0), n):
        if float(c.iloc[i]) > float(o.iloc[i]) and float(v.iloc[i]) >= v_max20 * 0.8:
            has_king = True; break
    det["8.量王阳线"] = has_king

    # 9. 换手率不过高(近3日均量 < 近10日均量的2倍 — 简化版)
    avg3 = float(v.tail(3).mean())
    avg10 = float(v.tail(10).mean())
    det["9.换手合理"] = avg3 < avg10 * 2

    # 10. 阳线收盘
    det["10.阳线收盘"] = float(c.iloc[-1]) >= float(o.iloc[-1])

    # 11. 冰点确认(3日均量<10日均量)
    det["11.冰点(3日量<10日量)"] = avg3 < avg10

    # 12. J值超卖
    det["12.J值超卖(<16)"] = j_val < B1_J_THRESHOLD

    dims = sum(1 for v in det.values() if v)
    sig = dims >= 11

    return {
        "signal": sig, "dims": dims, "details": det,
        "kv": {
            "J": round(j_val, 1), "K": round(k_val, 1),
            "wl": round(float(wl.iloc[-1]), 2),
            "yl": round(float(yl.iloc[-1]), 2),
        },
    }
