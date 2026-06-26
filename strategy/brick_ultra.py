"""
砖型图超短策略 — 瑜伽裤战法 (brick_ultra.py)
==============================================
核心信号：绿转红 + 强红(>2/3) + 价在黄线上方
操作周期：1-6天超短

    from strategy.brick_ultra import brick_scan
    result = brick_scan(df)
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd
from typing import Dict
from core.indicators import calc_brick, yellow_line, white_line, calc_kdj
from config import BRICK_STRONG_RATIO


def brick_scan(df: pd.DataFrame) -> Dict:
    """
    砖型图超短信号扫描

    Returns
    -------
    dict: signal, strong, tag, details...
    """
    c, h, l = df["close"], df["high"], df["low"]
    yl_v = float(yellow_line(c).iloc[-1])
    wl_v = float(white_line(c).iloc[-1])
    close_v = float(c.iloc[-1])

    bc = calc_brick(h, l, c)
    last = bc.iloc[-1]
    bv    = float(last["brick_val"])
    red   = bool(last["is_red"])
    g2r   = bool(last["green_to_red"])
    r2g   = bool(last["red_to_green"])
    rc    = int(last["red_count"])
    gc    = int(last["green_count"])
    st    = float(last["strength"])
    strong = st > BRICK_STRONG_RATIO

    # 信号标签
    if g2r:
        tag = f"绿转{'强' if strong else '弱'}红({st:.0%}){'🔥' if strong else '⚠️'}"
    elif r2g:
        tag = "红转绿❌"
    elif red:
        tag = f"红砖×{rc}{'🔥' if rc >= 3 else ''}"
    else:
        tag = f"绿砖×{gc}"

    above_yl = close_v > yl_v  # 铁律：收盘必须站稳黄线，零容差
    above_wl = close_v > wl_v

    # J值(辅助判断安全度)
    kdj = calc_kdj(h, l, c)
    j_val = float(kdj["J"].iloc[-1])

    # 量比
    v = df["volume"]
    avg5 = float(v.tail(5).mean()) if len(v) >= 5 else float(v.mean())
    vol_ratio = round(float(v.iloc[-1]) / avg5, 2) if avg5 > 0 else 1.0

    # 涨跌幅
    chg = round((close_v - float(c.iloc[-2])) / float(c.iloc[-2]) * 100, 2) if len(c) >= 2 else 0

    return {
        "signal":  g2r and above_yl,
        "strong":  g2r and above_yl and strong,
        "g2r": g2r, "r2g": r2g, "red": red,
        "strong_red": strong,
        "above_yl": above_yl, "above_wl": above_wl,
        "val": round(bv, 2), "strength": round(st, 4),
        "red_n": rc, "green_n": gc,
        "tag": tag,
        "j": round(j_val, 1),
        "vol_ratio": vol_ratio,
        "chg_pct": chg,
        "wl": round(wl_v, 2), "yl": round(yl_v, 2),
        "close": round(close_v, 2),
        "stop": round(float(l.iloc[-1]), 2),
    }
