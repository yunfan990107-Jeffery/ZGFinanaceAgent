"""B1深度分析：20只候选逐一做12维+排雷+砖型图+板块体检"""
import sys, json, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd, numpy as np
from core.data_engine import Engine
from core.indicators import (white_line, yellow_line, calc_kdj, calc_brick,
                             get_tdx_industry, lookup_sector,
                             trend_status, weekly_b1_check)
from strategy.b1_swing import b1_scan
from strategy.brick_ultra import brick_scan
from strategy.risk_guard import risk_scan
from config import SECTOR_MAP, SECTOR_HEAT_BONUS, daily_dir, OUTPUT_DIR

# 行业查询改用统一的 lookup_sector + TDX行业兼容

eng = Engine(cache=False)       # 禁用缓存，确保用最新收盘数据
eng.clear_cache(days_old=0)
eng.connect()

# 从scan结果读取B1候选（优先读今日目录，兼容旧路径）
dd = daily_dir()
_scan_path = dd / "scan_latest.json"
if not _scan_path.exists():
    _scan_path = OUTPUT_DIR / "scan_latest.json"
with open(_scan_path, "r", encoding="utf-8") as f:
    scan = json.load(f)

b1_codes = [(r["code"], r["name"], r["mkt"]) for r in scan["b1"]]

# 板块反查（使用统一函数，带TDX行业兼容）
def find_sector(code, mkt):
    tdx_ind = get_tdx_industry(eng.api, mkt, code)
    info = lookup_sector(code, tdx_industry=tdx_ind)
    return info["sector"], info["tier"], info["heat"], info.get("note", "")

results = []
for code, name, mkt in b1_codes:
    try:
        df = eng.klines(code, 300)
        if df is None or len(df) < 60:
            continue
        c = df["close"]
        cl = float(c.iloc[-1])
        
        # B1 12维
        b1 = b1_scan(df)
        
        # 砖型图
        bk = brick_scan(df)
        
        # 排雷
        risk = risk_scan(df)
        
        # 板块
        sec, tier, heat, note = find_sector(code, mkt)
        
        # 基础指标
        wl = float(white_line(c).iloc[-1])
        yl = float(yellow_line(c).iloc[-1])
        kdj = calc_kdj(df["high"], df["low"], c)
        j_val = float(kdj["J"].iloc[-1])
        k_val = float(kdj["K"].iloc[-1])
        d_val = float(kdj["D"].iloc[-1])
        
        # 涨跌幅
        chg = round((cl - float(c.iloc[-2])) / float(c.iloc[-2]) * 100, 2) if len(c) >= 2 else 0
        
        # 振幅
        h = float(df["high"].iloc[-1])
        l = float(df["low"].iloc[-1])
        amp = round((h - l) / float(c.iloc[-2]) * 100, 2) if len(c) >= 2 else 0
        
        # 60日涨幅
        l60 = float(c.tail(60).min()) if len(c) >= 60 else float(c.min())
        gain60 = round((cl - l60) / l60 * 100, 1)
        
        # MACD
        ema12 = c.ewm(span=12).mean()
        ema26 = c.ewm(span=26).mean()
        dif = ema12 - ema26
        dea = dif.ewm(span=9).mean()
        macd_cross = "金叉" if float(dif.iloc[-1]) > float(dea.iloc[-1]) else "死叉"
        
        # 量比
        vol = df["volume"]
        vol_ratio = round(float(vol.iloc[-1]) / float(vol.tail(5).mean()), 2) if float(vol.tail(5).mean()) > 0 else 0
        
        # 是否小阳
        o = float(df["open"].iloc[-1])
        is_yang = cl > o
        
        # 市值
        fi = eng.finance(code)
        mv = round(fi["zongguben"] * cl / 1e8, 1) if fi and fi.get("zongguben", 0) > 0 else 0
        
        # 12维逐一判定
        dims = b1["details"]
        
        # 砖型图共振判定
        brick_resonance = "无"
        if bk["g2r"] and bk["strength"] > 0.67:
            brick_resonance = f"强红{bk['strength']:.0%}🔥"
        elif bk["g2r"] and bk["strength"] <= 0.67:
            brick_resonance = f"弱红{bk['strength']:.0%}⚠️"
        elif bk["red"]:
            brick_resonance = f"红砖×{bk['red_n']}"
        else:
            brick_resonance = f"绿砖×{bk.get('green_n', '?')}"
        
        # 综合评分（重新算）
        sc = b1["dims"] * 5  # 基础
        if j_val < 0: sc += 15
        elif j_val < 10: sc += 10
        elif j_val < 16: sc += 5
        if risk["level"] == "SAFE": sc += 10
        elif risk["level"] == "CAUTION": sc += 5
        if cl > yl: sc += 10
        if gain60 < 30: sc += 10
        elif gain60 < 50: sc += 5
        if bk["g2r"] and bk["strength"] > 0.67: sc += 15  # 强红共振加更多分
        elif bk["g2r"]: sc += 5
        elif bk["red"]: sc += 3
        
        # 板块加分
        heat_bonus = SECTOR_HEAT_BONUS.get(heat, 0)
        sc += heat_bonus
        
        # 惩罚项
        if gain60 > 80: sc -= 15  # 60日涨太多
        if gain60 > 50: sc -= 10
        if amp > 7: sc -= 5  # 振幅过大
        if chg < -3: sc -= 10  # 大跌
        # B1核心：小K线形态，大阳线是B2肌肉特征不是B1
        if chg > 5: sc -= 20    # 暴涨：完全脱离B1形态
        elif chg > 3: sc -= 12  # 大阳线：主力已启动，不宜追
        elif chg > 2: sc -= 5   # 中阳：偏大，降权
        elif -2 <= chg <= 2 and amp <= 4: sc += 8  # 小K线奖励（十字星/小阳/小阴=完美B1形态）
        if not is_yang and -2 <= chg <= 0: sc += 0  # 小阴线不额外扣分（B1左侧合理）
        elif not is_yang: sc -= 5  # 大阴线扣分
        
        sc = min(sc, 100)

        # 趋势判断+周B1
        wdf = eng.weekly_klines(code, 120)
        ts = trend_status(c, wdf)
        wb1 = weekly_b1_check(wdf) if mv >= 1000 else {"signal": False, "near_b1": False, "j": None}
        
        results.append({
            "code": code, "name": name, "mv": mv,
            "close": cl, "chg": chg, "amp": amp,
            "wl": round(wl, 2), "yl": round(yl, 2),
            "j": round(j_val, 1), "k": round(k_val, 1), "d": round(d_val, 1),
            "macd": macd_cross,
            "gain60": gain60, "vol_ratio": vol_ratio,
            "is_yang": is_yang,
            "dims": b1["dims"], "dims_detail": dims,
            "brick": brick_resonance, "brick_g2r": bk["g2r"],
            "brick_str": bk["strength"],
            "risk_level": risk["level"], "risk_flags": risk["flags"],
            "risk_details": risk["details"],
            "sector": sec, "tier": tier, "heat": heat, "note": note,
            "score": sc,
            "stop": round(float(df["low"].iloc[-1]), 2),
            "trend": ts["trend"], "trend_label": ts["trend_label"],
            "trend_color": ts["trend_color"],
            "weekly_bull": ts["weekly_bull"], "weekly_j": ts["weekly_j"],
            "wb1": wb1["signal"], "wb1_near": wb1.get("near_b1", False),
            "wb1_j": wb1.get("j"),
        })
        
    except Exception as e:
        print(f"  ERR {code}: {e}")
    time.sleep(0.05)

eng.disconnect()

# 排序
results.sort(key=lambda x: x["score"], reverse=True)

# 输出
print("=" * 80)
print(f"  B1深度分析：{len(results)}只候选")
print("=" * 80)

for i, r in enumerate(results, 1):
    dims = r["dims_detail"]
    passed = [k for k, v in dims.items() if v]
    failed = [k for k, v in dims.items() if not v]
    heat_str = "🔥" * r["heat"] if r["heat"] > 0 else "—"
    yang_str = "✅阳" if r["is_yang"] else "❌阴"
    
    print(f"\n{'─'*80}")
    print(f"  #{i} [{r['code']}] {r['name']}  综合评分:{r['score']}分  市值:{r['mv']}亿")
    print(f"  板块: {r['sector']}  阵容:{r['tier']}  热度:{heat_str}")
    if r["note"]:
        print(f"  备注: {r['note'][:60]}")
    print(f"  价格: {r['close']}  涨跌:{r['chg']:+.2f}%  振幅:{r['amp']:.1f}%  {yang_str}")
    print(f"  双线: 白{r['wl']} 黄{r['yl']}  离黄线:{(r['close']-r['yl'])/r['yl']*100:+.1f}%")
    print(f"  KDJ: J={r['j']} K={r['k']} D={r['d']}  MACD:{r['macd']}")
    print(f"  量比: {r['vol_ratio']}  60日涨:{r['gain60']}%")
    print(f"  砖型图: {r['brick']}  {'⚡共振' if r['brick_g2r'] and r['brick_str'] > 0.67 else ''}")
    print(f"  排雷: {r['risk_level']}(×{r['risk_flags']})  {r['risk_details']}")
    print(f"  B1维度: {r['dims']}/12")
    print(f"    ✅ {', '.join(passed)}")
    if failed:
        print(f"    ❌ {', '.join(failed)}")
    print(f"  止损: {r['stop']}")

print(f"\n{'='*80}")
print(f"  综合TOP10排名")
print(f"{'='*80}")
for i, r in enumerate(results[:10], 1):
    yang_str = "阳" if r["is_yang"] else "阴"
    brick_short = "⚡砖共振" if r["brick_g2r"] and r["brick_str"] > 0.67 else r["brick"][:6]
    print(f"  #{i:2d} {r['score']:3d}分 [{r['code']}]{r['name']:6s} J={r['j']:5.1f} {r['chg']:+5.2f}%{yang_str} {r['dims']:2d}/12维 {brick_short:8s} {r['sector']:12s} 60日{r['gain60']:5.1f}% {r['risk_level']}")

# 保存到今日目录 + 兼容旧路径
_deep_out = dd / "b1_deep.json"
with open(_deep_out, "w", encoding="utf-8") as f:
    json.dump(results, f, ensure_ascii=False, indent=2, default=str)
_compat = OUTPUT_DIR / "b1_deep.json"
with open(_compat, "w", encoding="utf-8") as f:
    json.dump(results, f, ensure_ascii=False, indent=2, default=str)
print(f"\n💾 {_deep_out}")
