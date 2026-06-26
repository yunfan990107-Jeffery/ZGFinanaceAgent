"""
信号检测 (signals.py)
=====================
在历史数据上逐日检测 B1 信号，与 b1_swing.py 逻辑保持一致。
核心差异：b1_scan() 只检查最后一天，这里检查每一天。

所有函数输入：标准的 K-line DataFrame，包含 date/close/open/high/low/volume
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd
import numpy as np
from typing import Dict, List, Optional
from core.indicators import white_line, yellow_line, calc_kdj
from config import B1_J_THRESHOLD, B1_LOOKBACK, B1_MIN_DIMS


def detect_b1_on_series(df: pd.DataFrame, min_dims: int = 8,
                        exclude_dims: Optional[List[int]] = None) -> pd.DataFrame:
    """
    对 DataFrame 中每一天（从 warmup 之后）运行 B1 12维检测。

    Parameters
    ----------
    df : DataFrame with columns [date, open, high, low, close, volume]
    min_dims : 最低维度数才记录信号（默认8，可调）
    exclude_dims : 从计分中排除的维度列表（如排除KDJ金叉=[4]）

    Returns
    -------
    DataFrame with columns:
        date, dims, j_val, k_val, d_val, wl, yl, signal (True if dims >= 11)
        及各维度明细 passed_1 ~ passed_12
    """
    c = df["close"]
    o = df["open"]
    h = df["high"]
    l = df["low"]
    v = df["volume"]

    n_total = len(c)
    lb = min(B1_LOOKBACK, n_total - 1)

    # ── 预计算所有指标序列 ──
    wl = white_line(c)
    yl = yellow_line(c)
    kdj = calc_kdj(h, l, c)
    k_s = kdj["K"]
    d_s = kdj["D"]
    j_s = kdj["J"]
    vol_ma10 = v.rolling(10, min_periods=1).mean()

    # ── 逐日检测 ──
    records = []
    # 需要至少 60 根 K 线才有足够 warmup
    start = max(60, lb + 5)

    for i in range(start, n_total):
        # 切片到当前日（含）
        c_i = c.iloc[:i+1]
        o_i = o.iloc[:i+1]
        h_i = h.iloc[:i+1]
        l_i = l.iloc[:i+1]
        v_i = v.iloc[:i+1]
        wl_i = wl.iloc[:i+1]
        yl_i = yl.iloc[:i+1]
        k_i = k_s.iloc[:i+1]
        d_i = d_s.iloc[:i+1]
        j_i = j_s.iloc[:i+1]
        vma_i = vol_ma10.iloc[:i+1]

        cl = float(c_i.iloc[-1])
        op = float(o_i.iloc[-1])
        j_val = float(j_i.iloc[-1])
        k_val = float(k_i.iloc[-1])
        d_val = float(d_i.iloc[-1])

        passed = {}

        # 1. 趋势起点(近30日存在KDJ金叉)
        cross = False
        lo = max(0, i - lb)
        for t in range(lo + 1, i + 1):
            if float(k_i.iloc[t]) > float(d_i.iloc[t]) and float(k_i.iloc[t-1]) <= float(d_i.iloc[t-1]):
                cross = True
                break
        passed[1] = cross

        # 2. 双线多头
        passed[2] = float(wl_i.iloc[-1]) > float(yl_i.iloc[-1])

        # 3. 价在黄线上方
        passed[3] = cl > float(yl_i.iloc[-1])

        # 4. KDJ金叉确认
        passed[4] = k_val > d_val

        # 5. 肌肉特征(30日内≥2次倍量阳)
        mc = 0
        for t in range(lo, i + 1):
            if float(c_i.iloc[t]) > float(o_i.iloc[t]) and float(v_i.iloc[t]) > float(vma_i.iloc[t]) * 1.9:
                mc += 1
        passed[5] = mc >= 2

        # 6. 能量守恒(阴量<倍量阳)
        max_yang = 0.0
        for t in range(lo, i + 1):
            if float(c_i.iloc[t]) > float(o_i.iloc[t]) and float(v_i.iloc[t]) > float(vma_i.iloc[t]) * 1.5:
                max_yang = max(max_yang, float(v_i.iloc[t]))
        yin_vols = [float(v_i.iloc[t]) for t in range(max(i-4, lo), i + 1) if float(c_i.iloc[t]) < float(o_i.iloc[t])]
        recent_yin = max(yin_vols) if yin_vols else 0
        passed[6] = recent_yin < max_yang if max_yang > 0 else False

        # 7. 抛压监控(近5日放量阴≤1次)
        big_yin = sum(1 for t in range(max(i-4, lo), i + 1)
                      if float(c_i.iloc[t]) < float(o_i.iloc[t]) and float(v_i.iloc[t]) > float(vma_i.iloc[t]) * 1.3)
        passed[7] = big_yin <= 1

        # 8. 量王阳线(20日内存在)
        has_king = False
        v_max20 = float(v_i.tail(20).max()) if len(v_i) >= 20 else float(v_i.max())
        for t in range(max(i-19, 0), i + 1):
            if float(c_i.iloc[t]) > float(o_i.iloc[t]) and float(v_i.iloc[t]) >= v_max20 * 0.8:
                has_king = True
                break
        passed[8] = has_king

        # 9. 换手合理(近3日均量 < 近10日均量的2倍)
        avg3 = float(v_i.tail(3).mean())
        avg10 = float(v_i.tail(10).mean())
        passed[9] = avg3 < avg10 * 2

        # 10. 阳线收盘
        passed[10] = cl >= op

        # 11. 冰点确认(3日均量<10日均量)
        passed[11] = avg3 < avg10

        # 12. J值超卖
        passed[12] = j_val < B1_J_THRESHOLD

        exclude_set = set(exclude_dims or [])
        dims = sum(1 for d, v in passed.items() if v and d not in exclude_set)
        max_dims = 12 - len(exclude_set)
        signal_threshold = max_dims - 1  # 强信号: max-1 (如11/12 或 10/11)

        if dims >= min_dims:
            record = {
                "date": df["date"].iloc[i] if "date" in df.columns else i,
                "dims": dims,
                "j_val": round(j_val, 1),
                "k_val": round(k_val, 1),
                "d_val": round(d_val, 1),
                "wl": round(float(wl_i.iloc[-1]), 2),
                "yl": round(float(yl_i.iloc[-1]), 2),
                "close": round(cl, 2),
                "signal": dims >= signal_threshold,
            }
            for d in range(1, 13):
                record[f"p{d}"] = passed[d]
            records.append(record)

    if not records:
        return pd.DataFrame()

    result = pd.DataFrame(records)
    return result


def check_dual_30(df: pd.DataFrame, signal_idx: int, lookback: int = 30) -> Dict:
    """
    检查双30%法则。

    建仓波涨幅: (收盘价 - 30日内最低价) / 30日内最低价
    建仓期换手: 用30日累计换手率估算（近3日均量/流通股本 * 100）

    返回: {"wave_pct": float, "turnover_pct": float, "pass": bool}
    """
    c = df["close"]
    lo = max(0, signal_idx - lookback)

    lowest = float(c.iloc[lo:signal_idx+1].min())
    cl = float(c.iloc[signal_idx])
    wave_pct = (cl - lowest) / lowest * 100 if lowest > 0 else 999

    # 换手估算: volume 单位为"手"(100股)，近似于股份数×100
    # 需要流通股本。没有准确数据时，用 30日累计量做相对判断
    v = df["volume"]
    avg3 = float(v.iloc[max(0, signal_idx-2):signal_idx+1].mean())
    avg30 = float(v.iloc[lo:signal_idx+1].mean()) if signal_idx >= lookback else float(v.iloc[:signal_idx+1].mean())
    turnover_ratio = avg3 / avg30 if avg30 > 0 else 0

    return {
        "wave_pct": round(wave_pct, 2),
        "turnover_ratio": round(turnover_ratio, 4),
        "wave_pass": wave_pct <= 30,
    }
