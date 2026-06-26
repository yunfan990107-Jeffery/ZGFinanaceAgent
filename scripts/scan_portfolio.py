"""
组合扫描器 (scan_portfolio.py)
==============================
每交易日收盘后扫描持仓+观察清单，输出多时间框架（日/周/月）诊断报告。

用法:
    python scan_portfolio.py
    python scan_portfolio.py --watch 002241,002475,601899  # 加观察清单

输出:
    - 终端报告
    - portfolio/scan_result.json（供其他模块调取）
"""

import json
import sys
import io
import time
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

from core.data_engine import Engine
from core.indicators import white_line, yellow_line, calc_kdj, calc_brick
from core.capital_flow import fetch_capital_flow

BASE = Path(__file__).resolve().parent.parent
KLINE_DAYS = 500  # ≈ 2 年日线，足够算周/月


def resample_weekly(df: pd.DataFrame) -> pd.DataFrame:
    """日线→周线：取每周最后交易日"""
    df = df.copy()
    if 'date' in df.columns:
        df['_dt'] = pd.to_datetime(df['date'])
    else:
        df['_dt'] = pd.to_datetime(df['datetime'])
    df.set_index('_dt', inplace=True)
    w = df.resample('W').agg({
        'open': 'first', 'high': 'max', 'low': 'min',
        'close': 'last', 'volume': 'sum'
    }).dropna()
    # weekly KDJ
    hw, lw, cw = w['high'].values, w['low'].values, w['close'].values
    if len(w) < 9:
        return None
    kdj_w = _kdj_raw(hw, lw, cw, 9)
    w['K'] = kdj_w['K']
    w['D'] = kdj_w['D']
    w['J'] = kdj_w['J']
    w['WL'] = white_line(w['close']).values
    w['YL'] = yellow_line(w['close']).values
    return w


def resample_monthly(df: pd.DataFrame) -> pd.DataFrame:
    """日线→月线"""
    df = df.copy()
    if 'date' in df.columns:
        df['_dt'] = pd.to_datetime(df['date'])
    else:
        df['_dt'] = pd.to_datetime(df['datetime'])
    df.set_index('_dt', inplace=True)
    m = df.resample('ME').agg({
        'open': 'first', 'high': 'max', 'low': 'min',
        'close': 'last', 'volume': 'sum'
    }).dropna()
    if len(m) < 9:
        return None
    hm, lm, cm = m['high'].values, m['low'].values, m['close'].values
    kdj_m = _kdj_raw(hm, lm, cm, 9)
    m['K'] = kdj_m['K']
    m['D'] = kdj_m['D']
    m['J'] = kdj_m['J']
    m['WL'] = white_line(m['close']).values
    m['YL'] = yellow_line(m['close']).values
    return m


def _kdj_raw(h, l, c, n=9):
    """纯 numpy KDJ 计算"""
    k = np.zeros(len(c))
    d = np.zeros(len(c))
    for i in range(len(c)):
        if i < n - 1:
            k[i] = 50
            d[i] = 50
        else:
            lo = l[i - n + 1:i + 1].min()
            hi = h[i - n + 1:i + 1].max()
            rsv = (c[i] - lo) / (hi - lo + 1e-10) * 100
            k[i] = 2 / 3 * k[i - 1] + 1 / 3 * rsv
            d[i] = 2 / 3 * d[i - 1] + 1 / 3 * k[i]
    j = 3 * k - 2 * d
    return {'K': k, 'D': d, 'J': j}


def scan_single(eng: Engine, code: str, cost: float = None, stop: float = None) -> dict:
    """扫描单只股票，返回多时间框架诊断"""
    try:
        df = eng.klines(code, KLINE_DAYS)
        if df is None or len(df) < 30:
            return {"code": code, "error": "data insufficient"}

        c = df['close'].astype(float).values
        o = df['open'].astype(float).values
        h = df['high'].astype(float).values
        l = df['low'].astype(float).values
        v = df['volume'].astype(float).values

        wl = white_line(df['close'])
        yl = yellow_line(df['close'])
        kdj = calc_kdj(df['high'], df['low'], df['close'])
        brick = calc_brick(df['high'], df['low'], df['close'])

        n = len(df)
        last = n - 1
        cl, op = float(c[last]), float(o[last])
        hi, lo = float(h[last]), float(l[last])
        vo = float(v[last])
        wn, yn = float(wl.iloc[last]), float(yl.iloc[last])
        kn, dn = float(kdj['K'].iloc[last]), float(kdj['D'].iloc[last])
        jn = float(kdj['J'].iloc[last])
        brk = bool(brick['is_red'].iloc[last])

        # B1 dims
        vma10 = pd.Series(v).rolling(10, min_periods=1).mean().values
        lo_lb = max(0, last - 30)
        dims = {}
        dims['1_trend'] = any(
            kdj['K'].iloc[t] > kdj['D'].iloc[t] and kdj['K'].iloc[t - 1] <= kdj['D'].iloc[t - 1]
            for t in range(lo_lb + 1, last + 1) if t > 0)
        dims['2_dual'] = wn > yn
        dims['3_above'] = cl > yn
        dims['4_kdj'] = kn > dn
        mc = sum(1 for t in range(lo_lb, last + 1) if c[t] > o[t] and v[t] > vma10[t] * 1.9)
        dims['5_muscle'] = mc >= 2
        max_y = max([v[t] for t in range(lo_lb, last + 1) if c[t] > o[t] and v[t] > vma10[t] * 1.5],
                    default=0)
        yy = max([v[t] for t in range(max(last - 4, 0), last + 1) if c[t] < o[t]], default=0)
        dims['6_energy'] = yy < max_y if max_y > 0 else False
        dims['7_press'] = sum(1 for t in range(max(last - 4, 0), last + 1) if
                              c[t] < o[t] and v[t] > vma10[t] * 1.3) <= 1
        v20 = v[max(0, last - 19):last + 1]
        vmax = float(v20.max())
        dims['8_king'] = any(c[t] > o[t] and v[t] >= vmax * 0.8 for t in range(max(last - 19, 0), last + 1))
        a3 = v[max(0, last - 2):last + 1].mean()
        a10 = v[max(0, last - 9):last + 1].mean()
        dims['9_turn'] = a3 < a10 * 2
        dims['10_yang'] = cl >= op
        dims['11_ice'] = a3 < a10
        dims['12_j'] = jn < 16
        dim_count = sum(1 for vv in dims.values() if vv)

        # Changes
        chg5 = round((cl / float(c[max(0, n - 5)]) - 1) * 100, 1) if n >= 5 else None
        chg20 = round((cl / float(c[max(0, n - 20)]) - 1) * 100, 1) if n >= 20 else None

        # Volume
        v5a = float(v[max(0, last - 4):last + 1].mean()) if n >= 5 else vo
        vol_chg = round((vo / v5a - 1) * 100, 1) if v5a > 0 else None
        v_yest = float(v[last - 1]) if n >= 2 else 1
        v_ratio = round(vo / v_yest, 2) if v_yest > 0 else None

        # 20d range
        h20 = h[max(0, last - 19):last + 1]
        l20 = l[max(0, last - 19):last + 1]
        range_pct = round((cl - l20.min()) / (h20.max() - l20.min()) * 100) if h20.max() > l20.min() else 50

        # PE/MV
        fi = eng.finance(code)
        pe = None
        mv = None
        if fi:
            jlr = fi.get('jinglirun', 0) or 0
            zgb = fi.get('zongguben', 0) or 0
            if jlr > 0 and zgb > 0:
                mv = round(zgb * cl / 1e8, 1)
                pe = round(mv / (jlr / 1e8), 2)

        # ── MACD ──
        ema12 = pd.Series(c).ewm(span=12, adjust=False).mean().values
        ema26 = pd.Series(c).ewm(span=26, adjust=False).mean().values
        dif = ema12 - ema26
        dea = pd.Series(dif).ewm(span=9, adjust=False).mean().values
        macd_bar = 2 * (dif - dea)

        macd_dif = round(dif[last], 4)
        macd_dea = round(dea[last], 4)
        macd_bar_val = round(macd_bar[last], 4)
        macd_golden = dif[last] > dea[last]           # DIF > DEA = 金叉
        macd_bar_positive = macd_bar[last] > 0         # 柱 > 0

        # 最近金叉/死叉
        macd_last_golden = None
        macd_last_dead = None
        for i in range(last - 30, last):
            if dif[i-1] <= dea[i-1] and dif[i] > dea[i]:
                macd_last_golden = i
            if dif[i-1] >= dea[i-1] and dif[i] < dea[i]:
                macd_last_dead = i

        # DIF 120日分位
        dif_120 = dif[max(0, last-119):last+1]
        macd_dif_pct = round((dif[last] - dif_120.min()) / (dif_120.max() - dif_120.min() + 1e-10) * 100)

        # ── 背离检测（正确版本）──
        # 底背离: 60日内价格创新低但 DIF 拒绝创新低 → 看涨
        # 顶背离: 60日内价格创新高但 DIF 拒绝创新高 → 看跌
        win = 60
        c_win = c[max(0, last-win):last+1]
        dif_win = dif[max(0, last-win):last+1]

        c_min_idx = np.argmin(c_win)
        dif_min_idx = np.argmin(dif_win)
        c_max_idx = np.argmax(c_win)
        dif_max_idx = np.argmax(dif_win)

        # 底背离: 价格在最近5天创新低，但DIF低点出现在更早的位置
        macd_divergence_bull = False
        if c_min_idx >= win - 5:  # 价格低点在最近5天
            if dif_min_idx < c_min_idx - 3:  # DIF低点比价格低点早3天以上
                if dif_win[c_min_idx] > dif_win[dif_min_idx] * 1.05:  # DIF至少高5%
                    macd_divergence_bull = True

        # 顶背离: 价格在最近5天创新高，但DIF高点出现在更早的位置
        macd_divergence_bear = False
        if c_max_idx >= win - 5:  # 价格高点在最近5天
            if dif_max_idx < c_max_idx - 3:  # DIF高点比价格高点早3天以上
                if dif_win[c_max_idx] < dif_win[dif_max_idx] * 0.95:  # DIF至少低5%
                    macd_divergence_bear = True

        # MACD柱趋势
        macd_bar_5d_ago = macd_bar[max(0, last-5)]
        macd_bar_trend = '收窄' if abs(macd_bar_val) < abs(macd_bar_5d_ago) else '扩大'

        # Weekly
        w_df = resample_weekly(df)
        w_j = round(float(w_df['J'].iloc[-1]), 1) if w_df is not None and len(w_df) > 0 else None
        w_dual = bool(w_df['WL'].iloc[-1] > w_df['YL'].iloc[-1]) if w_df is not None and len(w_df) > 0 else None

        # Monthly
        m_df = resample_monthly(df)
        m_j = round(float(m_df['J'].iloc[-1]), 1) if m_df is not None and len(m_df) > 0 else None
        m_dual = bool(m_df['WL'].iloc[-1] > m_df['YL'].iloc[-1]) if m_df is not None and len(m_df) > 0 else None

        # Cost & stop
        pnl_pct = round((cl / cost - 1) * 100, 1) if cost else None

        # Status flags
        alerts = []
        if not dims['2_dual']:
            alerts.append('DUAL_DEAD')
        if not dims['3_above']:
            alerts.append('BELOW_YL')
        if jn < 16:
            alerts.append(f'J_OVERSOLD({jn:.0f})')
        if jn > 90:
            alerts.append(f'J_OVERBOUGHT({jn:.0f})')
        if macd_divergence_bull:
            alerts.append('MACD底背离')
        if macd_divergence_bear:
            alerts.append('MACD顶背离')
        if not macd_golden and not macd_bar_positive:
            alerts.append('MACD死叉')
        if vol_chg and vol_chg > 100:
            alerts.append('VOL_SPIKE')
        if stop and cl < stop:
            alerts.append('STOP_TRIGGERED')

        return {
            "code": code,
            "name": "",
            "close": round(cl, 2),
            "wl": round(wn, 2),
            "yl": round(yn, 2),
            "K": round(kn, 1),
            "D": round(dn, 1),
            "J": round(jn, 1),
            "brick_red": brk,
            "dual_bull": dims['2_dual'],
            "above_yl": dims['3_above'],
            "B1": dim_count,
            "chg_5d": chg5,
            "chg_20d": chg20,
            "vol_ratio": v_ratio,
            "vol_chg_5d": vol_chg,
            "range_20d": range_pct,
            "pe": pe,
            "mv": mv,
            "cost": cost,
            "pnl_pct": pnl_pct,
            "stop": stop,
            "week_J": w_j,
            "week_dual": w_dual,
            "month_J": m_j,
            "month_dual": m_dual,
            # MACD
            "macd_dif": macd_dif,
            "macd_dea": macd_dea,
            "macd_bar": macd_bar_val,
            "macd_golden": macd_golden,
            "macd_dif_pct": macd_dif_pct,
            "macd_divergence_bull": macd_divergence_bull,
            "macd_divergence_bear": macd_divergence_bear,
            "macd_bar_trend": macd_bar_trend,
            "alerts": alerts,
        }

    except Exception as e:
        return {"code": code, "error": str(e)}


def scan_all(portfolio_path: str = None, watchlist: list = None) -> list:
    """完整扫描"""
    portfolio_path = portfolio_path or str(BASE / "portfolio" / "portfolio.json")
    with open(portfolio_path, 'r', encoding='utf-8') as f:
        pf = json.load(f)

    positions = pf.get('positions', [])
    watchlist = watchlist or []

    eng = Engine(cache=True)
    if not eng.connect():
        print("❌ TDX 连接失败")
        return []

    results = []

    # Scan positions
    print(f"扫描 {len(positions)} 个持仓...")
    for i, pos in enumerate(positions):
        code = pos['code']
        # Skip ETFs and HK stocks for TDX analysis
        if code.startswith('H') or code.startswith('HK'):
            results.append({
                "code": code,
                "name": pos['name'],
                "close": pos.get('cost', 0),
                "pnl_pct": None,
                "skip": True,
                "note": "ETF/港股，无TDX数据"
            })
            continue

        cost = pos.get('cost')
        stop = pos.get('stop')
        r = scan_single(eng, code, cost=cost, stop=stop)
        r['name'] = pos.get('name', '')
        r['shares'] = pos.get('shares', 0)
        r['market_value'] = round(r.get('close', 0) * pos.get('shares', 0), 0) if r.get('close') else 0
        results.append(r)
        time.sleep(0.05)

    # Scan watchlist
    if watchlist:
        for wl in watchlist:
            code = wl.get('code', wl) if isinstance(wl, dict) else wl
            r = scan_single(eng, code)
            r['watch'] = True
            results.append(r)
            time.sleep(0.05)

    # OAMV
    oamv = {}
    scan_file = BASE / "output" / "scan_latest.json"
    if scan_file.exists():
        with open(scan_file, 'r', encoding='utf-8') as f:
            sd = json.load(f)
        oamv = sd.get('oamv', {})

    eng.disconnect()

    # Save
    output = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "oamv": oamv,
        "positions": len(positions),
        "results": results,
    }
    out_path = BASE / "portfolio" / "scan_result.json"
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(output, f, ensure_ascii=False, indent=2, default=str)

    return results, oamv


def print_report(results: list, oamv: dict):
    """终端友好报告"""
    oamv_pct = oamv.get('pct', '?')
    oamv_st = oamv.get('status', '?')
    oamv_cap = oamv.get('cap', 0.3)
    st_icon = {'HEALTHY': '🟢', 'NEUTRAL': '⚪', 'CAUTION': '🟡', 'DANGER': '🔴'}

    print(f"\n{'='*60}")
    print(f"  组合扫描  {time.strftime('%Y-%m-%d %H:%M')}")
    print(f"  {st_icon.get(oamv_st, '?')} 0AMV: {oamv_pct}% {oamv_st} → 仓位上限 {oamv_cap*100:.0f}%")
    print(f"{'='*60}")

    # Sort by alert severity
    positions = [r for r in results if not r.get('skip') and not r.get('watch')]
    watches = [r for r in results if r.get('watch')]
    skipped = [r for r in results if r.get('skip')]

    # Calculate total MV and P&L
    total_mv = sum(p.get('market_value', 0) for p in positions if p.get('market_value'))
    total_pnl = sum(p.get('market_value', 0) * (p.get('pnl_pct', 0) or 0) / 100 for p in positions if
                    p.get('pnl_pct') is not None)

    print(f"\n📊 总市值: {total_mv/10000:.1f}万 | 持仓: {len(positions)}只")
    print(f"{'':>6}{'现价':>8}{'成本':>8}{'盈亏':>8} {'J':>5} {'B1':>4} {'WL':>7} {'YL':>7} {'周J':>5} {'月J':>5} {'MACD':>8} 信号")
    print(f"{'':>6}{'─'*8}{'─'*8}{'─'*8} {'─'*5} {'─'*4} {'─'*7} {'─'*7} {'─'*5} {'─'*5} {'─'*8} {'─'*12}")

    for r in positions:
        name = r.get('name', r['code'])
        cl = r.get('close', 0)
        cost = r.get('cost', 0)
        pnl = r.get('pnl_pct', 0) or 0
        j = r.get('J', 0)
        b1 = r.get('B1', 0)
        wl = r.get('wl', 0)
        yl = r.get('yl', 0)
        wj = r.get('week_J', '?')
        mj = r.get('month_J', '?')
        alerts = r.get('alerts', [])
        macd_bull = r.get('macd_divergence_bull', False)
        macd_bear = r.get('macd_divergence_bear', False)
        macd_g = r.get('macd_golden', False)
        if macd_bull:
            macd_s = '🔴底背'
        elif macd_bear:
            macd_s = '🟢顶背'
        elif macd_g:
            macd_s = '金叉'
        else:
            macd_s = '死叉'

        pnl_s = f"{pnl:+.1f}%" if pnl else '  ETF'
        signal = ' '.join(alerts[:3]) if alerts else '✓'
        print(f"  {name:<4} {cl:>8.2f} {cost:>8.2f} {pnl_s:>8} {j:>5.0f} {b1:>3}/12 {wl:>8.2f} {yl:>8.2f} {str(wj):>6} {str(mj):>6} {macd_s:>8} {signal}")

    if skipped:
        print(f"\n📌 ETF/港股（无TDX日线数据）:")
        for r in skipped:
            print(f"  {r['name']}: {r.get('note','')}")

    # Summary actions
    print(f"\n{'─'*60}")
    print("🎯 今日行动建议:")
    actions = []
    for r in positions:
        alerts = r.get('alerts', [])
        name = r.get('name', r['code'])
        if 'STOP_TRIGGERED' in alerts:
            actions.append(f"🚨 {name}: 止损触发！立即处理")
        elif 'BELOW_YL' in alerts:
            actions.append(f"🔴 {name}: 跌破黄线，等明日确认")
        elif 'J_OVERSOLD' in alerts:
            actions.append(f"🟢 {name}: B1超卖信号，可关注")
        elif 'J_OVERBOUGHT' in alerts:
            actions.append(f"🟡 {name}: J值超买，不宜追")
        elif 'DUAL_DEAD' in alerts:
            actions.append(f"⚠️ {name}: 双线死叉，趋势转弱")
    if not actions:
        actions.append("✅ 今日无紧急信号，正常持有")
    for a in actions:
        print(f"  {a}")

    # OAMV warning
    if oamv_st == 'DANGER':
        print(f"\n🔴 0AMV DANGER！禁止一切买入，仓位上限0%")
    elif oamv_st == 'CAUTION':
        print(f"🟡 0AMV CAUTION，仓位上限{oamv_cap*100:.0f}%，手要紧")

    # P&L summary
    if total_mv:
        print(f"\n💰 总市值 {total_mv/10000:.1f}万 | 估算浮亏 {abs(total_pnl):.0f}元")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--watch', default='', help='观察清单，逗号分隔代码')
    args = parser.parse_args()

    watchlist = []
    if args.watch:
        watchlist = [c.strip() for c in args.watch.split(',') if c.strip()]

    results, oamv = scan_all(watchlist=watchlist)
    print_report(results, oamv)
