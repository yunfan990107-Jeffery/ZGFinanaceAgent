"""
产业链数据拉取脚本
==================
专为产业链地图服务：读取 .claude/chains/*.json，拉取所有龙头股的K线+技术指标，
保存到 output/chain_data/{chain_name}.json，供HTML地图直接加载。

用法:
    python fetch_chain_data.py                       # 拉所有产业链
    python fetch_chain_data.py battery.json          # 拉指定产业链
    python fetch_chain_data.py battery.json --force  # 强制重新拉取
"""
import sys, time, json, logging
from pathlib import Path
from datetime import datetime

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

import pandas as pd
import numpy as np
from core.data_engine import Engine
from core.indicators import white_line, yellow_line, calc_kdj, calc_brick

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("chain-data")

CHAINS_DIR = BASE / ".claude" / "chains"
OUTPUT_DIR = BASE / "output" / "chain_data"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

KLINE_DAYS = 120
MIN_KLINES = 30


def collect_codes(chain: dict) -> set:
    """从产业链定义中收集所有股票代码"""
    codes = set()
    for layer in chain.get("layers", []):
        for sector in layer.get("sectors", []):
            for leader in sector.get("leaders", []):
                codes.add(leader["code"])
    return codes


def fetch_stock_data(eng: Engine, code: str) -> dict:
    """拉取单只股票的K线+技术指标"""
    try:
        df = eng.klines(code, KLINE_DAYS)
        if df is None or len(df) < MIN_KLINES:
            return {"code": code, "error": f"数据不足({len(df) if df is not None else 0}根)"}

        c, o, h, l, v = df["close"], df["open"], df["high"], df["low"], df["volume"]
        wl = white_line(c)
        yl = yellow_line(c)
        kdj = calc_kdj(h, l, c)
        brick = calc_brick(h, l, c)

        n = len(df)
        # 收集日线数据
        bars = []
        for i in range(n):
            row_date = ""
            if "date" in df.columns:
                row_date = str(df["date"].iloc[i])[:10]
            elif "datetime" in df.columns:
                row_date = str(df["datetime"].iloc[i])[:10]
            bars.append({
                "t": row_date,
                "o": round(float(o.iloc[i]), 2),
                "h": round(float(h.iloc[i]), 2),
                "l": round(float(l.iloc[i]), 2),
                "c": round(float(c.iloc[i]), 2),
                "v": int(v.iloc[i]),
                "w": round(float(wl.iloc[i]), 2) if not pd.isna(wl.iloc[i]) else None,
                "y": round(float(yl.iloc[i]), 2) if not pd.isna(yl.iloc[i]) else None,
                "K": round(float(kdj["K"].iloc[i]), 1),
                "D": round(float(kdj["D"].iloc[i]), 1),
                "J": round(float(kdj["J"].iloc[i]), 1),
                "bv": round(float(brick["brick_val"].iloc[i]), 1),
                "br": bool(brick["is_red"].iloc[i]) if not pd.isna(brick["is_red"].iloc[i]) else False,
            })

        last_idx = n - 1
        j_now = float(kdj["J"].iloc[last_idx])
        k_now = float(kdj["K"].iloc[last_idx])
        d_now = float(kdj["D"].iloc[last_idx])
        w_now = float(wl.iloc[last_idx])
        y_now = float(yl.iloc[last_idx])
        cl_now = float(c.iloc[last_idx])
        op_now = float(o.iloc[last_idx])
        hi_now = float(h.iloc[last_idx])
        lo_now = float(l.iloc[last_idx])
        vo_now = int(v.iloc[last_idx])
        vo_prev = int(v.iloc[last_idx - 1]) if n >= 2 else vo_now

        # 30日统计
        lo30 = float(l.iloc[max(0, n - 30):].min())
        hi30 = float(h.iloc[max(0, n - 30):].max())
        chg30 = round((cl_now / float(c.iloc[max(0, n - 30)]) - 1) * 100, 1) if n >= 30 else None
        chg5 = round((cl_now / float(c.iloc[max(0, n - 5)]) - 1) * 100, 1) if n >= 5 else None
        amp30 = round((hi30 - lo30) / cl_now * 100, 1)

        # B1 12维快速检测
        lb = 30
        lo_lb = max(0, last_idx - lb)
        vma = v.rolling(10, min_periods=1).mean()
        a3 = float(v.iloc[max(0, last_idx - 2):last_idx + 1].mean())
        a10 = float(v.iloc[max(0, last_idx - 9):last_idx + 1].mean())

        dims = {}
        dims["1_trend"] = any(
            float(kdj["K"].iloc[t]) > float(kdj["D"].iloc[t]) and
            float(kdj["K"].iloc[t - 1]) <= float(kdj["D"].iloc[t - 1])
            for t in range(lo_lb + 1, last_idx + 1) if t > 0
        )
        dims["2_dual"] = w_now > y_now
        dims["3_above"] = cl_now > y_now
        dims["4_kdj"] = k_now > d_now
        mc = sum(1 for t in range(lo_lb, last_idx + 1)
                 if float(c.iloc[t]) > float(o.iloc[t]) and float(v.iloc[t]) > float(vma.iloc[t]) * 1.9)
        dims["5_muscle"] = mc >= 2

        # 简化63212
        max_y = 0.0
        for t in range(lo_lb, last_idx + 1):
            if float(c.iloc[t]) > float(o.iloc[t]) and float(v.iloc[t]) > float(vma.iloc[t]) * 1.5:
                max_y = max(max_y, float(v.iloc[t]))
        yy = max([float(v.iloc[t]) for t in range(max(last_idx - 4, 0), last_idx + 1)
                  if float(c.iloc[t]) < float(o.iloc[t])], default=0)
        dims["6_energy"] = yy < max_y if max_y > 0 else False
        dims["7_press"] = sum(1 for t in range(max(last_idx - 4, 0), last_idx + 1)
                              if float(c.iloc[t]) < float(o.iloc[t]) and float(v.iloc[t]) > float(vma.iloc[t]) * 1.3) <= 1
        v20 = v.iloc[max(0, last_idx - 19):last_idx + 1]
        vmax = float(v20.max())
        dims["8_king"] = any(float(c.iloc[t]) > float(o.iloc[t]) and float(v.iloc[t]) >= vmax * 0.8
                            for t in range(max(last_idx - 19, 0), last_idx + 1))
        dims["9_turn"] = a3 < a10 * 2
        dims["10_yang"] = cl_now >= op_now
        dims["11_ice"] = a3 < a10
        dims["12_j"] = j_now < 16

        dim_count = sum(1 for v in dims.values() if v)

        return {
            "code": code,
            "updated": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "name": "",  # 由 chain 定义提供
            "snapshot": {
                "close": round(cl_now, 2),
                "open": round(op_now, 2),
                "high": round(hi_now, 2),
                "low": round(lo_now, 2),
                "volume": vo_now,
                "volume_prev": vo_prev,
                "wl": round(w_now, 2),
                "yl": round(y_now, 2),
                "K": round(k_now, 1),
                "D": round(d_now, 1),
                "J": round(j_now, 1),
                "brick_val": float(brick["brick_val"].iloc[last_idx]),
                "brick_red": bool(brick["is_red"].iloc[last_idx]),
                "brick_str": round(float(brick["strength"].iloc[last_idx]), 3) if not pd.isna(brick["strength"].iloc[last_idx]) else None,
                "chg_5d": chg5,
                "chg_30d": chg30,
                "amp_30d": amp30,
                "b1_dims": dim_count,
                "b1_detail": {k: v for k, v in dims.items()},
                "above_yl": cl_now > y_now,
                "dual_bull": w_now > y_now,
                "j_oversold": j_now < 16,
            },
            "bars": bars,
        }
    except Exception as e:
        return {"code": code, "error": str(e)}


def scan_reports() -> dict:
    """扫描所有深度分析报告, 建立 code -> [report_path] 映射"""
    import re
    index = {}
    for f in sorted((BASE / "output").rglob("report_*.html"), reverse=True):
        _scan_file_for_codes(f, index)
    for f in sorted((BASE / "output").rglob("analysis_*.html"), reverse=True):
        _scan_file_for_codes(f, index)
    return index


def _scan_file_for_codes(f: Path, index: dict):
    import re
    try:
        html = f.read_text(encoding="utf-8")
        codes = set(re.findall(r'\b(00\d{4}|60\d{4})\b', html))
        for c in codes:
            if c not in index:
                index[c] = []
            index[c].append(str(f.as_posix()))
    except Exception:
        pass


def main():
    force = "--force" in sys.argv

    # 确定要处理的产业链文件
    chain_files = []
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if args:
        for a in args:
            f = CHAINS_DIR / a
            if f.exists():
                chain_files.append(f)
    else:
        chain_files = sorted(CHAINS_DIR.glob("*.json"))

    if not chain_files:
        log.error(f"未找到产业链文件: {CHAINS_DIR}")
        return

    eng = Engine(cache=True)
    if not eng.connect():
        log.error("TDX连接失败")
        return

    # 扫描报告索引
    log.info("扫描深度分析报告...")
    report_index = scan_reports()
    log.info(f"  找到 {len(report_index)} 只股票有分析报告")

    for cf in chain_files:
        with open(cf, "r", encoding="utf-8") as f:
            chain = json.load(f)

        out_file = OUTPUT_DIR / f"{cf.stem}_data.json"

        # 检查缓存
        if not force and out_file.exists():
            age = time.time() - out_file.stat().st_mtime
            if age < 3600 * 6:  # 6小时内不重复拉
                log.info(f"跳过 {chain['name']} ({(age/60):.0f}分钟前更新)")
                # 仍然更新报告链接
                _update_report_links(out_file, report_index)
                continue

        codes = collect_codes(chain)
        log.info(f"拉取 {chain['name']}: {len(codes)} 只股票")

        results = {}
        for i, code in enumerate(sorted(codes)):
            log.info(f"  [{i+1}/{len(codes)}] {code}")
            results[code] = fetch_stock_data(eng, code)
            if "error" in results[code]:
                log.warning(f"    ERR: {results[code]['error']}")
            else:
                sn = results[code]["snapshot"]
                log.info(f"    C={sn['close']} J={sn['J']} B1={sn['b1_dims']}/12")
            time.sleep(0.05)

        # 注入报告链接
        for code in results:
            results[code]["reports"] = report_index.get(code, [])

        chain["_stock_data"] = results
        chain["_fetched_at"] = datetime.now().isoformat()

        with open(out_file, "w", encoding="utf-8") as f:
            json.dump(chain, f, ensure_ascii=False, indent=2, default=str)
        log.info(f"保存: {out_file} ({out_file.stat().st_size:,} bytes)")

    eng.disconnect()
    log.info("完成")


def _update_report_links(out_file: Path, report_index: dict):
    """更新已有数据文件的报告链接"""
    try:
        with open(out_file, "r", encoding="utf-8") as f:
            chain = json.load(f)
        changed = False
        for code in chain.get("_stock_data", {}):
            new_reports = report_index.get(code, [])
            old_reports = chain["_stock_data"][code].get("reports", [])
            if set(new_reports) != set(old_reports):
                chain["_stock_data"][code]["reports"] = new_reports
                changed = True
        if changed:
            with open(out_file, "w", encoding="utf-8") as f:
                json.dump(chain, f, ensure_ascii=False, indent=2, default=str)
    except Exception:
        pass


if __name__ == "__main__":
    main()
