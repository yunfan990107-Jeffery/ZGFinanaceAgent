"""
绩效指标 (metrics.py)
====================
基于 Z 哥出场规则的回测结果多维度分析。
"""
import sys, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd
import numpy as np
from typing import Dict, List


def compute_metrics(results: pd.DataFrame) -> Dict:
    """
    核心绩效指标计算。

    Returns
    -------
    dict: { summary, by_dims, by_j_range, by_wave_pass, by_exit_reason, dim_importance }
    """
    if results is None or len(results) == 0:
        return {"summary": {"total_signals": 0}}

    return {
        "summary": _summary_stats(results),
        "by_dims": _groupby_dims(results),
        "by_j_range": _groupby_j(results),
        "by_wave_pass": _groupby_dual30(results),
        "by_exit_reason": _groupby_exit_reason(results),
        "dim_importance": _dim_importance(results),
    }


def _summary_stats(df: pd.DataFrame) -> Dict:
    """总体统计"""
    total = len(df)
    wins = (df["result"] == "win").sum()
    losses = (df["result"] == "loss").sum()
    draws = (df["result"] == "draw").sum()
    strong_signals = df["signal"].sum()

    win_rate = round(wins / total * 100, 1) if total > 0 else 0
    avg_pnl = round(float(df["pnl_pct"].mean()), 2)
    avg_win = round(float(df[df["result"] == "win"]["pnl_pct"].mean()), 2) if wins > 0 else 0
    avg_loss = round(float(df[df["result"] == "loss"]["pnl_pct"].mean()), 2) if losses > 0 else 0
    avg_days = round(float(df["days_held"].mean()), 1)
    avg_max_runup = round(float(df["max_runup"].mean()), 2)
    avg_dims = round(float(df["dims"].mean()), 1)
    avg_j = round(float(df["j_val"].mean()), 1)

    return {
        "total_signals": total,
        "wins": int(wins),
        "losses": int(losses),
        "draws": int(draws),
        "win_rate": win_rate,
        "strong_signals": int(strong_signals),
        "avg_pnl_pct": avg_pnl,
        "avg_win_pct": avg_win,
        "avg_loss_pct": avg_loss,
        "profit_loss_ratio": round(abs(avg_win / avg_loss), 2) if avg_loss != 0 else 0,
        "avg_days_held": avg_days,
        "avg_max_runup": avg_max_runup,
        "avg_dims": avg_dims,
        "avg_j": avg_j,
    }


def _groupby_dims(df: pd.DataFrame) -> List[Dict]:
    """按维度数分组"""
    groups = []
    for dims in sorted(df["dims"].unique(), reverse=True):
        g = df[df["dims"] == dims]
        n = len(g)
        if n == 0:
            continue
        wins = (g["result"] == "win").sum()
        groups.append({
            "dims": int(dims),
            "count": n,
            "win_rate": round(wins / n * 100, 1),
            "avg_pnl": round(float(g["pnl_pct"].mean()), 2),
            "avg_days": round(float(g["days_held"].mean()), 1),
            "avg_max_runup": round(float(g["max_runup"].mean()), 2),
        })
    return groups


def _groupby_j(df: pd.DataFrame) -> List[Dict]:
    """按J值区间分组"""
    ranges = [
        ("J<6 (四线归零)", 0, 6),
        ("J<13 (大负值)", 6, 13),
        ("J<16 (标准超卖)", 13, 16),
        ("J≥16 (非超卖)", 16, 999),
    ]
    groups = []
    for label, lo, hi in ranges:
        g = df[(df["j_val"] >= lo) & (df["j_val"] < hi)]
        if len(g) == 0:
            continue
        n = len(g)
        wins = (g["result"] == "win").sum()
        groups.append({
            "j_range": label,
            "count": n,
            "win_rate": round(wins / n * 100, 1),
            "avg_pnl": round(float(g["pnl_pct"].mean()), 2),
            "avg_days": round(float(g["days_held"].mean()), 1),
            "avg_max_runup": round(float(g["max_runup"].mean()), 2),
        })
    return groups


def _groupby_dual30(df: pd.DataFrame) -> List[Dict]:
    """按双30法则分组"""
    groups = []
    for label, mask in [("双30通过", True), ("双30未通过", False)]:
        g = df[df["wave_pass"] == mask]
        if len(g) == 0:
            continue
        n = len(g)
        wins = (g["result"] == "win").sum()
        groups.append({
            "group": label,
            "count": n,
            "win_rate": round(wins / n * 100, 1),
            "avg_pnl": round(float(g["pnl_pct"].mean()), 2),
            "avg_wave_pct": round(float(g["wave_pct"].mean()), 1),
        })
    return groups


def _groupby_exit_reason(df: pd.DataFrame) -> List[Dict]:
    """按出场原因分组"""
    groups = []
    for reason in df["exit_reason"].unique():
        g = df[df["exit_reason"] == reason]
        n = len(g)
        wins = (g["result"] == "win").sum()
        groups.append({
            "exit_reason": reason,
            "count": n,
            "pct": round(n / len(df) * 100, 1),
            "win_rate": round(wins / n * 100, 1),
            "avg_pnl": round(float(g["pnl_pct"].mean()), 2),
            "avg_days": round(float(g["days_held"].mean()), 1),
        })
    return groups


def _dim_importance(df: pd.DataFrame) -> List[Dict]:
    """各维度区分度分析"""
    results = []
    for d in range(1, 13):
        col = f"p{d}"
        if col not in df.columns:
            continue
        passed = df[df[col] == True]
        failed = df[df[col] == False]
        if len(passed) == 0 or len(failed) == 0:
            continue

        p_win_rate = round((passed["result"] == "win").sum() / len(passed) * 100, 1)
        f_win_rate = round((failed["result"] == "win").sum() / len(failed) * 100, 1)
        diff = round(p_win_rate - f_win_rate, 1)

        results.append({
            "dim": d,
            "pass_count": len(passed),
            "fail_count": len(failed),
            "pass_win_rate": p_win_rate,
            "fail_win_rate": f_win_rate,
            "diff": diff,
            "abs_diff": abs(diff),
        })
    results.sort(key=lambda x: x["abs_diff"], reverse=True)
    return results


def format_text(metrics: Dict) -> str:
    """格式化为可读文本报告"""
    s = metrics.get("summary", {})
    lines = []
    lines.append("=" * 60)
    lines.append("  B1 12维回测 · 按Z哥出场规则")
    lines.append("=" * 60)

    total = s.get("total_signals", 0)
    if total == 0:
        lines.append("  (无信号)")
        return "\n".join(lines)

    lines.append(f"  总信号: {total}")
    lines.append(f"  强信号(≥11维): {s.get('strong_signals', 0)}")
    lines.append(f"  平均维度: {s.get('avg_dims', '-')}  |  平均J值: {s.get('avg_j', '-')}")
    lines.append("")
    lines.append(f"  ── 交易结果 ──")
    lines.append(f"  胜: {s.get('wins', 0)}  平: {s.get('draws', 0)}  负: {s.get('losses', 0)}")
    lines.append(f"  胜率: {s.get('win_rate', 0)}%")
    lines.append(f"  平均盈亏: {s.get('avg_pnl_pct', 0)}%  (赢均 {s.get('avg_win_pct', 0)}% / 输均 {s.get('avg_loss_pct', 0)}%)")
    lines.append(f"  盈亏比: {s.get('profit_loss_ratio', 0)}")
    lines.append(f"  平均持有天数: {s.get('avg_days_held', 0)} 天")
    lines.append(f"  平均最高涨幅: {s.get('avg_max_runup', 0)}%")
    lines.append("")

    # 出场原因分布
    by_exit = metrics.get("by_exit_reason", [])
    if by_exit:
        lines.append("  ── 出场原因分布 ──")
        lines.append(f"  {'原因':<12} {'次数':>6} {'占比':>6} {'胜率':>6} {'均盈亏':>8} {'均天数':>6}")
        for g in sorted(by_exit, key=lambda x: x["count"], reverse=True):
            lines.append(f"  {g['exit_reason']:<12} {g['count']:>6} {g['pct']:>5}% {g['win_rate']:>5}% {g['avg_pnl']:>7}% {g['avg_days']:>5}天")
        lines.append("")

    # 按维度分组
    by_dims = metrics.get("by_dims", [])
    if by_dims:
        lines.append("  ── 按维度数分组 ──")
        lines.append(f"  {'维度':>4} {'数量':>7} {'胜率':>6} {'均盈亏':>8} {'均天数':>6} {'均最高':>8}")
        for g in by_dims:
            lines.append(f"  {g['dims']:>4} {g['count']:>7} {g['win_rate']:>5}% {g['avg_pnl']:>7}% {g['avg_days']:>5}天 {g['avg_max_runup']:>7}%")
        lines.append("")

    # 按J值
    by_j = metrics.get("by_j_range", [])
    if by_j:
        lines.append("  ── 按J值区间 ──")
        lines.append(f"  {'区间':<20} {'数量':>7} {'胜率':>6} {'均盈亏':>8} {'均天数':>6} {'均最高':>8}")
        for g in by_j:
            lines.append(f"  {g['j_range']:<20} {g['count']:>7} {g['win_rate']:>5}% {g['avg_pnl']:>7}% {g['avg_days']:>5}天 {g['avg_max_runup']:>7}%")
        lines.append("")

    # 双30
    by30 = metrics.get("by_wave_pass", [])
    if by30:
        lines.append("  ── 双30%法则 ──")
        for g in by30:
            lines.append(f"  {g['group']}: {g['count']}次 胜率{g['win_rate']}% 均盈亏{g['avg_pnl']}% 均波幅{g['avg_wave_pct']}%")
        lines.append("")

    return "\n".join(lines)
