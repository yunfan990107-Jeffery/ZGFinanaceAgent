"""
砖型图绩效指标 (brick_metrics.py)
=================================
"""
import sys, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd
import numpy as np
from typing import Dict


def compute_metrics(results: pd.DataFrame) -> Dict:
    """核心绩效指标"""
    if results is None or len(results) == 0:
        return {"summary": {"total_trades": 0}}

    return {
        "summary": _summary_stats(results),
    }


def _summary_stats(df: pd.DataFrame) -> Dict:
    total = len(df)
    wins = int((df["result"] == "win").sum())
    losses = int((df["result"] == "loss").sum())
    draws = int((df["result"] == "draw").sum())

    win_rate = round(wins / total * 100, 1) if total > 0 else 0
    avg_pnl = round(float(df["pnl_pct"].mean()), 2)
    avg_win = round(float(df[df["result"] == "win"]["pnl_pct"].mean()), 2) if wins > 0 else 0
    avg_loss = round(float(df[df["result"] == "loss"]["pnl_pct"].mean()), 2) if losses > 0 else 0
    med_pnl = round(float(df["pnl_pct"].median()), 2)

    # 盈亏分布
    pnl_col = df["pnl_pct"]
    p50 = round(float(pnl_col.quantile(0.50)), 2)
    p25 = round(float(pnl_col.quantile(0.25)), 2)
    p75 = round(float(pnl_col.quantile(0.75)), 2)
    p90 = round(float(pnl_col.quantile(0.90)), 2)
    p10 = round(float(pnl_col.quantile(0.10)), 2)

    # 最大连续盈亏
    results_arr = df["result"].values
    max_cons_wins = _max_consecutive(results_arr, "win")
    max_cons_losses = _max_consecutive(results_arr, "loss")

    return {
        "total_trades": total,
        "wins": wins,
        "losses": losses,
        "draws": draws,
        "win_rate": win_rate,
        "avg_pnl_pct": avg_pnl,
        "median_pnl_pct": med_pnl,
        "avg_win_pct": avg_win,
        "avg_loss_pct": avg_loss,
        "profit_loss_ratio": round(abs(avg_win / avg_loss), 2) if avg_loss != 0 else 0,
        "max_consecutive_wins": max_cons_wins,
        "max_consecutive_losses": max_cons_losses,
        "p10": p10,
        "p25": p25,
        "p50": p50,
        "p75": p75,
        "p90": p90,
    }


def _max_consecutive(arr, value: str) -> int:
    max_c = cur = 0
    for v in arr:
        if v == value:
            cur += 1
            max_c = max(max_c, cur)
        else:
            cur = 0
    return max_c


def format_text(metrics: Dict) -> str:
    """格式化为可读文本"""
    s = metrics.get("summary", {})
    lines = []
    lines.append("=" * 60)
    lines.append("  砖型图超短回测 · 绿转强红 + 双线多头")
    lines.append("  买入: 信号日收盘  |  卖出: 次日收盘")
    lines.append("=" * 60)

    total = s.get("total_trades", 0)
    if total == 0:
        lines.append("  (无交易)")
        return "\n".join(lines)

    lines.append(f"  总交易: {total}")
    lines.append(f"  胜: {s.get('wins', 0)}  |  平: {s.get('draws', 0)}  |  负: {s.get('losses', 0)}")
    lines.append(f"  胜率: {s.get('win_rate', 0)}%")
    lines.append(f"  平均盈亏: {s.get('avg_pnl_pct', 0)}%  (中位数: {s.get('median_pnl_pct', 0)}%)")
    lines.append(f"  赢均: {s.get('avg_win_pct', 0)}%  |  输均: {s.get('avg_loss_pct', 0)}%")
    lines.append(f"  盈亏比: {s.get('profit_loss_ratio', 0)}")
    lines.append("")
    lines.append("  ── 盈亏分布 ──")
    lines.append(f"  P10: {s.get('p10', 0)}%  |  P25: {s.get('p25', 0)}%  |  P50: {s.get('p50', 0)}%")
    lines.append(f"  P75: {s.get('p75', 0)}%  |  P90: {s.get('p90', 0)}%")
    lines.append("")
    lines.append(f"  最大连赢: {s.get('max_consecutive_wins', 0)} 次")
    lines.append(f"  最大连亏: {s.get('max_consecutive_losses', 0)} 次")

    return "\n".join(lines)
