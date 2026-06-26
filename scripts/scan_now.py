"""
快速全市场扫描 — 单次循环，B1+砖型图双出
优化：股本+K线合并为一次循环，预筛只卡市值+双线多头
"""
import sys, time, json, logging
from datetime import datetime
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd, numpy as np
from core.data_engine import Engine
from core.indicators import (
    white_line, yellow_line, calc_kdj, calc_brick, oamv_status,
    lookup_sector, get_tdx_industry, trend_status, weekly_b1_check,
)
from strategy.b1_swing import b1_scan
from strategy.brick_ultra import brick_scan
from strategy.risk_guard import risk_scan
from config import OUTPUT_DIR, B1_MIN_DIMS, daily_dir

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

MIN_MV = 100         # 市值≥100亿
KLINE_DAYS = 300
MIN_KLINES = 60

def main():
    eng = Engine(cache=False)    # 禁用K线缓存，确保每次都拉最新收盘数据
    eng.clear_cache(days_old=0)   # 清空历史缓存文件
    if not eng.connect():
        print("FAIL"); return
    t0 = time.time()

    # ═══ 阶段0: 大盘择时 ═══
    print("=" * 65)
    print("  📡 阶段0: 大盘0AMV择时")
    print("=" * 65)
    sh = eng.index_klines("999999", 120)
    oamv = {"status":"NEUTRAL","allow":True,"cap":0.6,"pct":0,"summary":"⚪ 无数据"}
    sh_cl   = None   # 大盘收盘价，后续写入 obj
    sh_date = ""     # 大盘数据日期
    if sh is not None and len(sh) > 20:
        amt = sh.get("amount", sh.get("volume"))
        oamv = oamv_status(amt, sh["close"])
        sh_cl = round(float(sh["close"].iloc[-1]), 2)
        if "datetime" in sh.columns:
            sh_date = str(sh["datetime"].iloc[-1])[:10]
        elif "date" in sh.columns:
            sh_date = str(sh["date"].iloc[-1])[:10]
        print(f"  上证: {sh_cl:.2f}  [{sh_date}]")
        print(f"  {oamv['summary']}")
        print(f"  → {'✅允许' if oamv['allow'] else '❌禁止'}  仓位上限: {oamv['cap']*100:.0f}%")

    # ═══ 阶段1: 单次循环扫描（股本+K线+快筛） ═══
    print("\n" + "=" * 65)
    print(f"  🔍 阶段1: 全市场单次扫描 (市值≥{MIN_MV}亿 + 白>黄)")
    print("=" * 65)
    stocks = eng.stock_list(gem=False)
    print(f"  全市场: {len(stocks)} 只")

    cands_b1 = []     # B1候选（详扫用）
    cands_brick = []   # 砖型图候选（详扫用）
    skipped_mv = 0
    skipped_dual = 0

    for i, (mkt, code, name) in enumerate(stocks):
        try:
            # 股本+市值
            fi = eng.finance(code)
            if not fi or fi.get("zongguben", 0) <= 0:
                continue

            # 拉60根K线快筛
            df = eng.klines(code, 60)
            if df is None or len(df) < 30:
                continue

            c = df["close"]
            cl = float(c.iloc[-1])
            mv = fi["zongguben"] * cl / 1e8
            if mv < MIN_MV:
                skipped_mv += 1
                continue

            # 双线多头
            wl_v = float(white_line(c).iloc[-1])
            yl_v = float(yellow_line(c).iloc[-1])
            if wl_v <= yl_v:
                skipped_dual += 1
                continue

            # 铁律：收盘价必须站稳黄线（零容差）
            if cl <= yl_v:
                skipped_dual += 1
                continue

            # KDJ
            kdj = calc_kdj(df["high"], df["low"], c)
            j = float(kdj["J"].iloc[-1])

            # 砖型图快判(绿转红或刚红1-3天)
            bk = calc_brick(df["high"], df["low"], c)
            bl = bk.iloc[-1]
            is_red = bool(bl["is_red"])
            is_g2r = bool(bl["green_to_red"])
            red_n = int(bl["red_count"])

            base = {"mkt": mkt, "code": code, "name": name,
                    "close": round(cl, 2), "mv": round(mv, 1), "j": round(j, 1)}

            # B1候选: J<16（铁律不变）
            if j < 16:
                cands_b1.append(base.copy())

            # 砖型图候选: 仅保留绿转红第一天
            if is_g2r:
                cands_brick.append(base.copy())

        except Exception:
            pass

        if (i + 1) % 500 == 0:
            print(f"    {i+1}/{len(stocks)}  B1候选:{len(cands_b1)}  砖候选:{len(cands_brick)}")
        time.sleep(0.02)

    print(f"  跳过: 市值不足{skipped_mv}  空头{skipped_dual}")
    print(f"  ✅ B1候选: {len(cands_b1)}  砖型图候选: {len(cands_brick)}")

    # ═══ 阶段2A: B1波段精扫 ═══
    print("\n" + "=" * 65)
    print(f"  🔬 阶段2A: B1波段精扫 ({len(cands_b1)} 只)")
    print("=" * 65)
    b1_results = []
    for idx, cd in enumerate(cands_b1):
        try:
            df = eng.klines(cd["code"], KLINE_DAYS)
            if df is None or len(df) < MIN_KLINES: continue
            b1 = b1_scan(df)
            if b1["dims"] < B1_MIN_DIMS: continue

            # 铁律二次校验（300根K线黄线更准）
            cl_300 = float(df["close"].iloc[-1])
            yl_300 = b1["kv"]["yl"]
            wl_300 = b1["kv"]["wl"]
            if cl_300 <= yl_300: continue  # 收盘必须站稳黄线
            if wl_300 <= yl_300: continue  # 白线必须在黄线上

            risk = risk_scan(df)
            if risk["level"] == "DANGER": continue
            bk = brick_scan(df)
            c = df["close"]
            l60 = float(c.tail(60).min()) if len(c) >= 60 else float(c.min())
            gain60 = round((float(c.iloc[-1]) - l60) / l60 * 100, 1)
            chg = round((float(c.iloc[-1]) - float(c.iloc[-2])) / float(c.iloc[-2]) * 100, 2) if len(c) >= 2 else 0

            tdx_ind = get_tdx_industry(eng.api, cd["mkt"], cd["code"])
            sec = lookup_sector(cd["code"], tdx_industry=tdx_ind)
            sc = b1["dims"] * 5
            j = b1["kv"]["J"]
            if j < 0: sc += 15
            elif j < 10: sc += 10
            elif j < 16: sc += 5
            if risk["level"] == "SAFE": sc += 10
            elif risk["level"] == "CAUTION": sc += 5
            if float(c.iloc[-1]) > b1["kv"]["yl"]: sc += 10
            if gain60 < 30: sc += 10
            elif gain60 < 50: sc += 5
            if bk["g2r"]: sc += 10
            elif bk["red"]: sc += 5
            sc += sec["bonus"]  # 板块热度加分
            # B1核心：小K线形态奖惩
            o_val = float(df["open"].iloc[-1])
            h_val = float(df["high"].iloc[-1])
            l_val = float(df["low"].iloc[-1])
            amp = round((h_val - l_val) / o_val * 100, 2) if o_val else 0
            if chg > 5: sc -= 20      # 暴涨：脱离B1形态
            elif chg > 3: sc -= 12    # 大阳线：不宜追
            elif chg > 2: sc -= 5     # 中阳：偏大
            elif -2 <= chg <= 2 and amp <= 4: sc += 8  # 小K线奖励
            if chg < -3: sc -= 10     # 大跌
            if gain60 > 80: sc -= 15
            elif gain60 > 50: sc -= 10
            sc = min(sc, 100)

            # 趋势+周线B1
            wdf = eng.weekly_klines(cd["code"], 120)
            ts = trend_status(c, wdf)
            wb1 = weekly_b1_check(wdf) if cd["mv"] >= 1000 else {"signal": False, "near_b1": False, "j": None}

            b1_results.append({
                **cd, "chg": chg, "gain60": gain60, "amp": amp,
                "sector": sec["sector"], "tier": sec["tier"], "heat": sec["heat"],
                "wl": b1["kv"]["wl"], "yl": b1["kv"]["yl"],
                "J": b1["kv"]["J"], "K": b1["kv"]["K"],
                "dims": b1["dims"], "b1_sig": b1["signal"],
                "dims_detail": b1["details"],
                "is_yang": float(df["close"].iloc[-1]) >= float(df["open"].iloc[-1]),
                "brick_tag": bk["tag"], "brick_g2r": bk["g2r"],
                "risk": risk["level"], "risk_n": risk["flags"],
                "risk_det": risk["details"],
                "vol_r": bk["vol_ratio"],
                "stop": round(float(df["low"].iloc[-1]), 2),
                "score": sc,
                "trend": ts["trend"], "trend_label": ts["trend_label"],
                "trend_color": ts["trend_color"],
                "weekly_bull": ts["weekly_bull"],
                "weekly_j": ts["weekly_j"],
                "wb1": wb1["signal"], "wb1_near": wb1.get("near_b1", False),
                "wb1_j": wb1.get("j"),
            })
        except: pass
        if (idx+1) % 10 == 0:
            print(f"    {idx+1}/{len(cands_b1)}...")
        time.sleep(0.03)

    b1_results.sort(key=lambda x: x["score"], reverse=True)
    print(f"  ✅ B1出: {len(b1_results)} 只")

    # ═══ 阶段2B: 砖型图精扫 ═══
    print("\n" + "=" * 65)
    print(f"  🔬 阶段2B: 砖型图精扫 ({len(cands_brick)} 只)")
    print("=" * 65)
    bk_results = []
    for idx, cd in enumerate(cands_brick):
        try:
            df = eng.klines(cd["code"], KLINE_DAYS)
            if df is None or len(df) < MIN_KLINES: continue
            bk = brick_scan(df)
            if not bk["g2r"]: continue           # 铁律：必须是绿转红第一天
            if not bk["strong_red"]: continue     # 铁律：必须是强红(强度>2/3)
            if not bk["above_yl"]: continue       # 铁律：收盘站稳黄线
            risk = risk_scan(df)
            if risk["level"] == "DANGER": continue

            tdx_ind = get_tdx_industry(eng.api, cd["mkt"], cd["code"])
            sec = lookup_sector(cd["code"], tdx_industry=tdx_ind)
            sc = 0
            if bk["g2r"]: sc += 30
            elif bk["red"]: sc += 15
            if bk["strong_red"]: sc += 20
            if bk["above_yl"]: sc += 15
            if bk["above_wl"]: sc += 5
            if risk["level"] == "SAFE": sc += 10
            elif risk["level"] == "CAUTION": sc += 5
            if bk["j"] < 30: sc += 10
            if bk["vol_ratio"] > 1.2: sc += 5
            sc += sec["bonus"]  # 板块热度加分
            sc = min(sc, 100)

            # 趋势
            c_brick = df["close"]
            wdf = eng.weekly_klines(cd["code"], 120)
            ts = trend_status(c_brick, wdf)

            bk_results.append({
                **cd, "chg": bk["chg_pct"],
                "sector": sec["sector"], "tier": sec["tier"], "heat": sec["heat"],
                "wl": bk["wl"], "yl": bk["yl"],
                "J": bk["j"],
                "tag": bk["tag"], "g2r": bk["g2r"], "strong": bk["strong_red"],
                "val": bk["val"], "str": bk["strength"],
                "red_n": bk["red_n"],
                "risk": risk["level"], "risk_n": risk["flags"],
                "risk_det": risk["details"],
                "vol_r": bk["vol_ratio"],
                "stop": bk["stop"],
                "score": sc,
                "trend": ts["trend"], "trend_label": ts["trend_label"],
                "trend_color": ts["trend_color"],
                "weekly_bull": ts["weekly_bull"],
                "weekly_j": ts["weekly_j"],
            })
        except: pass
        if (idx+1) % 10 == 0:
            print(f"    {idx+1}/{len(cands_brick)}...")
        time.sleep(0.03)

    bk_results.sort(key=lambda x: x["score"], reverse=True)
    print(f"  ✅ 砖型图出: {len(bk_results)} 只")

    # ═══ 输出 ═══
    print("\n" + "=" * 65)
    print(f"  📋 B1波段 TOP{min(20, len(b1_results))}")
    print("=" * 65)
    for i, r in enumerate(b1_results[:20], 1):
        pfx = "SZ" if r["mkt"]==0 else "SH"
        b1t = "✅B1" if r["b1_sig"] else f"🟡{r['dims']}/12"
        yd = (r["close"]-r["yl"])/r["yl"]*100 if r["yl"] else 0
        fails = [k for k,v in r["dims_detail"].items() if not v]
        heat_s = '🔥'*r.get('heat',0) or '—'
        print(f"\n  #{i} [{pfx}{r['code']}] {r['name']}  {r['score']}分  {r['mv']}亿")
        print(f"    板块:{r.get('sector','?')}  阵容:{r.get('tier','?')}  热度:{heat_s}")
        print(f"    收盘:{r['close']}  涨跌:{r['chg']:+.2f}%  60日涨:{r['gain60']}%")
        print(f"    白:{r['wl']}  黄:{r['yl']}  离黄线:{yd:+.1f}%  {b1t}  J:{r['J']}")
        print(f"    砖:{r['brick_tag']}  排雷:{r['risk']}(×{r['risk_n']})  量比:{r['vol_r']}  止损:{r['stop']}")
        if fails:
            print(f"    ❌ {', '.join(fails[:3])}")

    print("\n" + "=" * 65)
    print(f"  📋 砖型图超短 TOP{min(20, len(bk_results))}")
    print("=" * 65)
    for i, r in enumerate(bk_results[:20], 1):
        pfx = "SZ" if r["mkt"]==0 else "SH"
        yd = (r["close"]-r["yl"])/r["yl"]*100 if r["yl"] else 0
        heat_s = '🔥'*r.get('heat',0) or '—'
        print(f"\n  #{i} [{pfx}{r['code']}] {r['name']}  {r['score']}分  {r['mv']}亿")
        print(f"    板块:{r.get('sector','?')}  阵容:{r.get('tier','?')}  热度:{heat_s}")
        print(f"    收盘:{r['close']}  涨跌:{r['chg']:+.2f}%  J:{r['J']}")
        print(f"    白:{r['wl']}  黄:{r['yl']}  离黄线:{yd:+.1f}%")
        print(f"    信号:{r['tag']}  砖值:{r['val']}  强度:{r['str']:.0%}  红×{r['red_n']}")
        print(f"    排雷:{r['risk']}(×{r['risk_n']})  量比:{r['vol_r']}  止损:{r['stop']}")

    # 保存
    def slim(r):
        return {k: v for k, v in r.items() if k != "dims_detail" and k != "risk_det"}

    # ═══ 收集【全量】股票的120日K线数据（用于网页K线图） ═══
    print("\n  📈 收集K线数据...")
    kline_data = {}
    all_codes = set()
    for r in b1_results:       # 全量，不再[:20]
        all_codes.add((r["mkt"], r["code"]))
    for r in bk_results:       # 全量，不再[:20]
        all_codes.add((r["mkt"], r["code"]))

    for mkt, code in all_codes:
        try:
            df = eng.klines(code, 120)
            if df is None or len(df) < 30:
                continue
            c = df["close"]
            wl_s = white_line(c)
            yl_s = yellow_line(c)
            # KDJ
            kdj = calc_kdj(df["high"], df["low"], c)
            # 砖型图
            bk_df = calc_brick(df["high"], df["low"], c)
            bars = []
            for idx in range(len(df)):
                row = df.iloc[idx]
                d = str(row["date"])[:10] if "date" in df.columns else ""
                bk_row = bk_df.iloc[idx]
                bv = float(bk_row["brick_val"])
                bp = float(bk_df.iloc[idx-1]["brick_val"]) if idx > 0 else bv
                ir = bool(bk_row["is_red"])
                bars.append({
                    "t": d,
                    "o": round(float(row["open"]), 2),
                    "h": round(float(row["high"]), 2),
                    "l": round(float(row["low"]), 2),
                    "c": round(float(row["close"]), 2),
                    "v": int(row["volume"]),
                    "w": round(float(wl_s.iloc[idx]), 2),
                    "y": round(float(yl_s.iloc[idx]), 2),
                    "K": round(float(kdj["K"].iloc[idx]), 1),
                    "D": round(float(kdj["D"].iloc[idx]), 1),
                    "J": round(float(kdj["J"].iloc[idx]), 1),
                    "bv": round(bv, 1),
                    "bp": round(bp, 1),
                    "br": ir,
                })
            kline_data[code] = bars
        except:
            pass
        time.sleep(0.02)
    print(f"  ✅ K线: {len(kline_data)} 只")

    # ═══ 收集大盘0AMV逐日数据（用于网页砖型图风格展示） ═══
    oamv_bars = []
    if sh is not None and len(sh) > 20:
        from core.indicators import calc_oamv
        amt = sh.get("amount", sh.get("volume"))
        oamv_df = calc_oamv(amt)
        for idx in range(len(sh)):
            row = sh.iloc[idx]
            d = ""
            if "date" in sh.columns:
                d = str(row["date"])[:10]
            elif "datetime" in sh.columns:
                d = str(row["datetime"])[:10]
            elif "year" in sh.columns:
                d = f'{int(row["year"])}-{int(row["month"]):02d}-{int(row["day"]):02d}'
            ov = float(oamv_df["oamv"].iloc[idx])
            pv = float(oamv_df["prev"].iloc[idx]) if idx > 0 else ov
            ir = bool(oamv_df["red"].iloc[idx])
            pct = float(oamv_df["pct"].iloc[idx])
            oamv_bars.append({
                "t": d,
                "ov": round(ov, 2),
                "pv": round(pv, 2),
                "or": ir,
                "pct": round(pct, 2),
            })

    obj = {
        "time": datetime.now().isoformat(),
        "sh_close": sh_cl,    # 上证收盘点位（动态，每次扫描更新）
        "sh_date":  sh_date,  # 对应数据日期
        "oamv": {k:v for k,v in oamv.items() if not isinstance(v,(pd.Series,np.ndarray))},
        "oamv_bars": oamv_bars,
        "b1":    [slim(r) for r in b1_results],    # 全量
        "brick": [slim(r) for r in bk_results],    # 全量
        "klines": kline_data,
    }
    # 写入今日目录
    dd = daily_dir()
    out = dd / "scan_latest.json"
    with open(out, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, default=str)
    # 同步覆盖 output/scan_latest.json（兼容旧引用）
    compat = OUTPUT_DIR / "scan_latest.json"
    with open(compat, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, default=str)
    print(f"\n💾 {out}")

    el = time.time() - t0
    print(f"\n{'='*65}")
    print(f"  ⏱️ {el:.0f}秒  B1:{len(b1_results)}只  砖:{len(bk_results)}只")
    print(f"{'='*65}")
    eng.disconnect()

if __name__ == "__main__":
    main()
