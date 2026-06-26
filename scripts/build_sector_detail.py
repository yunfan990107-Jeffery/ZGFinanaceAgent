"""
板块详细报告生成器 (build_sector_detail.py)
============================================
生成板块级别的量化分析报告，含Z哥技术指标 + PE + 资金流向 + 板块统计。

用法:
    python build_sector_detail.py <板块名称> --codes CODE1,CODE2,...

示例:
    python build_sector_detail.py "电网设备" --codes 601179,600089,...

输出:
    output/sectors/{slug}_data.json    # 完整量化数据（供其他模块调取）
    output/sectors/{slug}_report.html  # 可视化HTML报告
"""

import argparse
import json
import logging
import re
import sys
import time
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.data_engine import Engine
from core.indicators import white_line, yellow_line, calc_kdj, calc_brick
from core.capital_flow import fetch_capital_flow, compute_sector_flow

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("sector-detail")

BASE = Path(__file__).resolve().parent.parent
OUTPUT_DIR = BASE / "output" / "sectors"
KLINE_DAYS = 500
MIN_KLINES = 30


# ── 工具函数 ──

def slugify(name: str) -> str:
    """中文板块名 → ASCII slug"""
    s = re.sub(r'[^\w一-鿿\s-]', '', name).strip()
    s = re.sub(r'[\s/]+', '_', s)
    s = re.sub(r'_+', '_', s)
    return s.lower()


def slug_en(name: str) -> str:
    """纯英文slug（文件名用）"""
    s = slugify(name)
    s = re.sub(r'[一-鿿]+', '', s).strip('_')
    return s if s else slugify(name).replace(' ', '_')


def _market(code: str) -> int:
    return 1 if code and code[0] in "56789" else 0


# ── PE计算 ──

def fetch_pe(eng: Engine, code: str, close: Optional[float] = None) -> Optional[float]:
    """
    从TDX finance_info 计算 PE(TTM)。

    方法: PE = 总市值 / 净利润
    - jinglirun: 净利润(元)，来自最近一期财报
    - zongguben: 总股本(股)
    """
    try:
        fi = eng.finance(code)
        if not fi:
            return None
        jlr = fi.get("jinglirun", 0)
        zgb = fi.get("zongguben", 0)
        if jlr <= 0 or zgb <= 0:
            return None
        # 获取现价（如果没传）
        if close is None:
            df = eng.klines(code, 5)
            if df is None or len(df) == 0:
                return None
            close = float(df["close"].iloc[-1])
        market_cap = zgb * close / 1e8       # 亿元
        net_profit = jlr / 1e8               # 亿元
        pe = round(market_cap / net_profit, 2)
        return pe if pe > 0 else None
    except Exception as e:
        log.warning("%s: PE计算失败: %s", code, e)
        return None


# ── 技术面数据 ──

def fetch_stock_tech(eng: Engine, code: str) -> Optional[dict]:
    """获取单只股票的Z哥技术指标。"""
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
        last = n - 1

        j_now = float(kdj["J"].iloc[last])
        k_now = float(kdj["K"].iloc[last])
        d_now = float(kdj["D"].iloc[last])
        w_now = float(wl.iloc[last])
        y_now = float(yl.iloc[last])
        cl_now = float(c.iloc[last])
        op_now = float(o.iloc[last])
        hi_now = float(h.iloc[last])
        lo_now = float(l.iloc[last])
        vo_now = int(v.iloc[last])

        # 涨跌幅
        chg5 = round((cl_now / float(c.iloc[max(0, n - 5)]) - 1) * 100, 1) if n >= 5 else None
        chg10 = round((cl_now / float(c.iloc[max(0, n - 10)]) - 1) * 100, 1) if n >= 10 else None
        chg20 = round((cl_now / float(c.iloc[max(0, n - 20)]) - 1) * 100, 1) if n >= 20 else None

        # 成交量变化
        v_avg_5 = float(v.iloc[max(0, last - 4):last + 1].mean()) if n >= 5 else vo_now
        v_avg_20 = float(v.iloc[max(0, last - 19):last + 1].mean()) if n >= 20 else vo_now
        vol_chg_5d = round((vo_now / v_avg_5 - 1) * 100, 1) if v_avg_5 > 0 else None
        vol_chg_20d = round((vo_now / v_avg_20 - 1) * 100, 1) if v_avg_20 > 0 else None

        # 收集K线bar数据（用于K线图展示）
        bars = []
        bar_count = min(n, 60)  # 最近60日
        for i in range(n - bar_count, n):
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
                "br": bool(brick["is_red"].iloc[i]) if not pd.isna(brick["is_red"].iloc[i]) else False,
            })

        # PE
        pe = fetch_pe(eng, code, cl_now)

        # 砖型图
        brick_val = float(brick["brick_val"].iloc[last])
        brick_red = bool(brick["is_red"].iloc[last])
        brick_str = round(float(brick["strength"].iloc[last]), 3) if not pd.isna(brick["strength"].iloc[last]) else None

        # B1 简化维度检测
        vma10 = v.rolling(10, min_periods=1).mean()
        lo_lb = max(0, last - 30)
        dims = {}
        dims["1_trend"] = any(
            float(kdj["K"].iloc[t]) > float(kdj["D"].iloc[t]) and
            float(kdj["K"].iloc[t - 1]) <= float(kdj["D"].iloc[t - 1])
            for t in range(lo_lb + 1, last + 1) if t > 0
        )
        dims["2_dual"] = w_now > y_now
        dims["3_above"] = cl_now > y_now
        dims["4_kdj"] = k_now > d_now
        mc = sum(1 for t in range(lo_lb, last + 1)
                 if float(c.iloc[t]) > float(o.iloc[t]) and float(v.iloc[t]) > float(vma10.iloc[t]) * 1.9)
        dims["5_muscle"] = mc >= 2
        max_y = 0.0
        for t in range(lo_lb, last + 1):
            if float(c.iloc[t]) > float(o.iloc[t]) and float(v.iloc[t]) > float(vma10.iloc[t]) * 1.5:
                max_y = max(max_y, float(v.iloc[t]))
        yy = max([float(v.iloc[t]) for t in range(max(last - 4, 0), last + 1)
                  if float(c.iloc[t]) < float(o.iloc[t])], default=0)
        dims["6_energy"] = yy < max_y if max_y > 0 else False
        dims["7_press"] = sum(1 for t in range(max(last - 4, 0), last + 1)
                              if float(c.iloc[t]) < float(o.iloc[t]) and float(v.iloc[t]) > float(vma10.iloc[t]) * 1.3) <= 1
        v20 = v.iloc[max(0, last - 19):last + 1]
        vmax = float(v20.max())
        dims["8_king"] = any(float(c.iloc[t]) > float(o.iloc[t]) and float(v.iloc[t]) >= vmax * 0.8
                             for t in range(max(last - 19, 0), last + 1))
        a3 = float(v.iloc[max(0, last - 2):last + 1].mean())
        a10 = float(v.iloc[max(0, last - 9):last + 1].mean())
        dims["9_turn"] = a3 < a10 * 2
        dims["10_yang"] = cl_now >= op_now
        dims["11_ice"] = a3 < a10
        dims["12_j"] = j_now < 16

        dim_count = sum(1 for v in dims.values() if v)

        # 市值
        mv = eng.market_cap(code, cl_now)

        return {
            "code": code,
            "tech": {
                "close": round(cl_now, 2),
                "open": round(op_now, 2),
                "high": round(hi_now, 2),
                "low": round(lo_now, 2),
                "volume": vo_now,
                "wl": round(w_now, 2),
                "yl": round(y_now, 2),
                "K": round(k_now, 1),
                "D": round(d_now, 1),
                "J": round(j_now, 1),
                "brick_red": brick_red,
                "brick_val": round(brick_val, 1),
                "brick_str": brick_str,
                "pe_ttm": pe,
                "market_cap": mv,
                "dual_bull": w_now > y_now,
                "above_yl": cl_now > y_now,
                "b1_dims": dim_count,
                "b1_detail": dims,
                "chg_5d": chg5,
                "chg_10d": chg10,
                "chg_20d": chg20,
                "vol_chg_5d": vol_chg_5d,
                "vol_chg_20d": vol_chg_20d,
            },
            "bars": bars,  # 60日K线数据（用于K线图展示）
        }
    except Exception as e:
        log.error("%s: 技术数据获取异常: %s", code, e)
        return {"code": code, "error": str(e)}


# ── 板块统计 ──

def compute_sector_stats(stocks: list) -> dict:
    """聚合板块级统计指标。"""
    valid = [s["tech"] for s in stocks if "tech" in s and s["tech"].get("close")]
    n = len(valid)
    if n == 0:
        return {"stock_count": 0, "error": "无有效数据"}

    closes = [s["close"] for s in valid]
    pct_chg_sum = 0
    for s in stocks:
        tech = s.get("tech")
        code = s.get("code")
        # compute daily change from (close - open) / open * 100
        if tech and tech.get("open", 0) > 0:
            pct_chg_sum += (tech["close"] - tech["open"]) / tech["open"] * 100

    pe_vals = [s["pe_ttm"] for s in valid if s.get("pe_ttm") and s["pe_ttm"] > 0]
    j_vals = [s["J"] for s in valid]
    b1_vals = [s["b1_dims"] for s in valid]
    mv_vals = [s["market_cap"] for s in valid if s.get("market_cap")]
    vol_chgs = [s["vol_chg_5d"] for s in valid if s.get("vol_chg_5d") is not None]
    chg5_vals = [s["chg_5d"] for s in valid if s.get("chg_5d") is not None]

    bull_count = sum(1 for s in valid if s["dual_bull"])
    above_yl_count = sum(1 for s in valid if s["above_yl"])
    brick_red_count = sum(1 for s in valid if s["brick_red"])
    b1_ge8_count = sum(1 for s in valid if s["b1_dims"] >= 8)

    # 涨幅最大/最小
    sorted_by_chg = sorted(valid, key=lambda s: s.get("chg_5d") or 0, reverse=True)
    top_gainer = {"code": stocks[valid.index(sorted_by_chg[0])]["code"]} if sorted_by_chg and valid else None
    top_loser = {"code": stocks[valid.index(sorted_by_chg[-1])]["code"]} if sorted_by_chg and valid else None
    # resolve names
    stock_map = {s["code"]: s.get("name", "") for s in stocks if "code" in s}
    if top_gainer:
        top_gainer["name"] = stock_map.get(top_gainer["code"], "")
        top_gainer["chg_pct"] = sorted_by_chg[0].get("chg_5d")
    if top_loser:
        top_loser["name"] = stock_map.get(top_loser["code"], "")
        top_loser["chg_pct"] = sorted_by_chg[-1].get("chg_5d")

    return {
        "stock_count": n,
        "avg_pe_ttm": round(np.median(pe_vals), 2) if pe_vals else None,
        "total_market_cap": round(sum(mv_vals), 2) if mv_vals else None,
        "avg_j": round(np.mean(j_vals), 1) if j_vals else None,
        "avg_b1_dims": round(np.mean(b1_vals), 1) if b1_vals else None,
        "bull_ratio": round(bull_count / n, 2) if n else 0,
        "above_yl_ratio": round(above_yl_count / n, 2) if n else 0,
        "brick_red_ratio": round(brick_red_count / n, 2) if n else 0,
        "b1_ge8_count": b1_ge8_count,
        "avg_vol_chg_5d": round(np.mean(vol_chgs), 1) if vol_chgs else None,
        "avg_chg_5d": round(np.mean(chg5_vals), 1) if chg5_vals else None,
        "top_gainer": top_gainer,
        "top_loser": top_loser,
    }


# ── HTML生成 ──

def generate_html(data: dict) -> str:
    """生成板块分析报告HTML。"""
    sector = data["sector_name"]
    stats = data["sector_stats"]
    stocks = data["stocks"]
    sflow = data.get("sector_flow", {})
    news = data.get("news", [])
    oamv = data.get("oamv", {})
    gen_time = data.get("generated_at", "")

    # 板块统计卡
    stats_cards = [
        ("总市值", f"{stats.get('total_market_cap', '—')}亿", "市值加权"),
        ("中位PE", f"{stats.get('avg_pe_ttm', '—')}", "盈利估值"),
        ("平均J值", f"{stats.get('avg_j', '—')}", "超买/超卖"),
        ("B1≥8", f"{stats.get('b1_ge8_count', 0)}/{stats['stock_count']}", "关注信号"),
        ("多头占比", f"{stats.get('bull_ratio', 0)*100:.0f}%", "白线>黄线"),
        ("黄线上方", f"{stats.get('above_yl_ratio', 0)*100:.0f}%", "价>黄线"),
        ("红砖占比", f"{stats.get('brick_red_ratio', 0)*100:.0f}%", "砖型图强势"),
        ("5日涨幅", f"{stats.get('avg_chg_5d', '—')}%" if stats.get('avg_chg_5d') is not None else '—', "板块均值"),
    ]

    # 资金流向卡片
    flow_cards = []
    if sflow.get("total_5d") is not None:
        flow_color = "#38a169" if sflow["total_5d"] > 0 else "#e53e3e"
        flow_label = "净流入" if sflow["total_5d"] > 0 else "净流出"
        trend_icon = {"inflow": "📈", "outflow": "📉", "mixed": "📊", "unknown": "—"}
        flow_cards = [
            ("5日主力净流入", f'{sflow["total_5d"]:+.2f}亿', flow_color),
            ("净流入股票", f'{sflow.get("inflow_stock_count", 0)}/{sflow.get("total_stock_count", 0)}', "#2b6cb0"),
            ("板块趋势", f'{trend_icon.get(sflow.get("trend", ""), "—")} {flow_label}', flow_color),
            ("个股均值", f'{sflow.get("avg_5d_per_stock", 0):+.2f}亿', "#718096"),
        ]

    # 环境
    oamv_html = ""
    if oamv.get("status"):
        st = oamv["status"]
        st_cls = {"HEALTHY": "good", "NEUTRAL": "neutral", "CAUTION": "warn", "DANGER": "danger"}.get(st, "")
        oamv_html = f'<div class="oamv-badge {st_cls}">0AMV: {st} ({oamv.get("pct", "")}%)</div>'

    # 个股表格行
    rows_html = ""
    for s in stocks:
        tech = s.get("tech", {})
        code = s["code"]
        name = s.get("name", "")
        close = tech.get("close", "—")
        pe = tech.get("pe_ttm", "—")
        j_val = tech.get("J", "—")
        dual = "✓" if tech.get("dual_bull") else "✗"
        above = "✓" if tech.get("above_yl") else "✗"
        brick = "红" if tech.get("brick_red") else ("绿" if "brick_red" in tech else "—")
        b1 = tech.get("b1_dims", "—")
        chg5 = tech.get("chg_5d")
        chg5_s = f'{chg5:+.1f}%' if chg5 is not None else "—"
        chg5_cls = "up" if chg5 is not None and chg5 >= 0 else "down" if chg5 is not None and chg5 < 0 else ""
        mv = tech.get("market_cap", "—")
        mv_s = f"{mv:.0f}亿" if isinstance(mv, (int, float)) else "—"

        # 资金流入
        cf = s.get("capital_flow", {})
        if cf:
            flow_5d = cf.get("total_5d", 0)
            flow_s = f'{flow_5d:+.2f}亿' if flow_5d != 0 else "0.00亿"
            flow_cls = "up" if flow_5d > 0 else "down" if flow_5d < 0 else ""
        else:
            flow_s = "—"
            flow_cls = ""

        rows_html += f"""
            <tr style="cursor:pointer" onclick="showStock('{code}')">
                <td class="code">{code}</td>
                <td class="name">{name}</td>
                <td>{close}</td>
                <td>{mv_s}</td>
                <td>{pe if pe != None else '—'}</td>
                <td class="{chg5_cls}">{chg5_s}</td>
                <td>{j_val}</td>
                <td>{dual}</td>
                <td>{above}</td>
                <td>{brick}</td>
                <td class="num">{b1}/12</td>
                <td class="{flow_cls}">{flow_s}</td>
            </tr>"""

    # ── K线卡片数据（供前段JS模态框使用） ──
    bars_data = {}
    for s in stocks:
        code = s["code"]
        if s.get("bars"):
            bars_data[code] = s["bars"]
    bars_json_str = json.dumps(bars_data, ensure_ascii=False)

    info_list = []
    for s in stocks:
        t = s.get("tech", {})
        info_list.append({
            "code": s["code"],
            "name": s.get("name", ""),
            "tech": {k: t.get(k) for k in ("close", "pe_ttm", "b1_dims", "J", "brick_red")}
        })
    info_json_str = json.dumps(info_list, ensure_ascii=False)

    chart_js = """<script>
var stockBars = """ + bars_json_str + """;
var stockData = """ + info_json_str + """;

function showStock(code){
    var bars = stockBars[code];
    if(!bars||bars.length===0)return;
    var last=bars[bars.length-1], info=null;
    for(var i=0;i<stockData.length;i++){if(stockData[i].code===code){info=stockData[i];break;}}
    var nm=(info&&info.name?info.name:code)+' ('+code+')';
    document.getElementById('modalTitle').textContent=nm;
    var fd=bars[0].t||'',ld=bars[bars.length-1].t||'';
    document.getElementById('chartDateRange').textContent=fd+' ~ '+ld;
    var tech=info?info.tech||{}:{};
    var snap=document.getElementById('snapGrid');
    snap.innerHTML=
        '<div class="snap-item"><span class="snap-label">收盘</span><span class="snap-val">'+last.c+'</span></div>'+
        '<div class="snap-item"><span class="snap-label">开盘</span><span class="snap-val">'+last.o+'</span></div>'+
        '<div class="snap-item"><span class="snap-label">最高</span><span class="snap-val">'+last.h+'</span></div>'+
        '<div class="snap-item"><span class="snap-label">最低</span><span class="snap-val">'+last.l+'</span></div>'+
        '<div class="snap-item"><span class="snap-label">J值</span><span class="snap-val">'+last.J+'</span></div>'+
        '<div class="snap-item"><span class="snap-label">PE</span><span class="snap-val">'+(tech.pe_ttm!=null?tech.pe_ttm:'—')+'</span></div>'+
        '<div class="snap-item"><span class="snap-label">B1</span><span class="snap-val">'+(tech.b1_dims!=null?tech.b1_dims+'/12':'—')+'</span></div>'+
        '<div class="snap-item'+(last.br?' snap-bull':'')+'"><span class="snap-label">砖型</span><span class="snap-val">'+(last.br?'🔴 红':'🟢 绿')+'</span></div>';
    document.getElementById('stockModal').style.display='flex';
    setTimeout(function(){
        var kCvs=document.getElementById('klineCanvas'), vCvs=document.getElementById('volCanvas');
        var wrap=kCvs.parentElement, rect=wrap.getBoundingClientRect(), w=Math.floor(rect.width);
        var dpr=window.devicePixelRatio||1;
        kCvs.width=w*dpr; kCvs.height=300*dpr; kCvs.style.width=w+'px'; kCvs.style.height='300px';
        var kCtx=kCvs.getContext('2d'); kCtx.scale(dpr,dpr); drawMiniKline(kCtx,bars,w,300);
        vCvs.width=w*dpr; vCvs.height=70*dpr; vCvs.style.width=w+'px'; vCvs.style.height='70px';
        var vCtx=vCvs.getContext('2d'); vCtx.scale(dpr,dpr); drawMiniVol(vCtx,bars,w,70);
    },50);
}
function closeModal(){document.getElementById('stockModal').style.display='none';}
function drawMiniKline(ctx,bars,w,h){
    var pad={t:10,b:10,l:12,r:12}, cw=w-pad.l-pad.r, ch=h-pad.t-pad.b;
    if(bars.length<2||cw<=0||ch<=0)return;
    var hi=-Infinity,lo=Infinity;
    for(var i=0;i<bars.length;i++){hi=Math.max(hi,bars[i].h);lo=Math.min(lo,bars[i].l);}
    var range=hi-lo||1;
    function scaleY(p){return pad.t+ch*(1-(p-lo)/range);}
    var stepX=cw/Math.max(bars.length-1,1);
    ctx.clearRect(0,0,w,h); ctx.fillStyle='#1a1a2e'; ctx.fillRect(0,0,w,h);
    ctx.strokeStyle='rgba(255,255,255,0.05)'; ctx.lineWidth=1;
    for(var g=0;g<4;g++){var gy=pad.t+ch*(g/3);ctx.beginPath();ctx.moveTo(pad.l,gy);ctx.lineTo(w-pad.r,gy);ctx.stroke();}
    var candleW=Math.max(1,stepX*0.6);
    for(var i=0;i<bars.length;i++){
        var b=bars[i], x=pad.l+i*stepX, isUp=b.c>=b.o;
        ctx.fillStyle=isUp?'#ef5350':'#26a69a'; ctx.strokeStyle=isUp?'#ef5350':'#26a69a'; ctx.lineWidth=1;
        ctx.beginPath(); ctx.moveTo(x,scaleY(b.h)); ctx.lineTo(x,scaleY(b.l)); ctx.stroke();
        var oY=scaleY(b.o), cY=scaleY(b.c), top=Math.min(oY,cY), bh=Math.max(Math.abs(cY-oY)||1,1), cw2=Math.max(2,candleW);
        ctx.fillRect(x-cw2/2,top,cw2,bh);
    }
    ctx.strokeStyle='rgba(255,255,255,0.8)'; ctx.lineWidth=1.5; ctx.beginPath();
    var started=false;
    for(var i=0;i<bars.length;i++){if(bars[i].w==null)continue;var x=pad.l+i*stepX,y=scaleY(bars[i].w);if(!started){ctx.moveTo(x,y);started=true;}else{ctx.lineTo(x,y);}}
    ctx.stroke();
    ctx.strokeStyle='rgba(246,224,94,0.8)'; ctx.lineWidth=1.5; ctx.beginPath();
    started=false;
    for(var i=0;i<bars.length;i++){if(bars[i].y==null)continue;var x=pad.l+i*stepX,y=scaleY(bars[i].y);if(!started){ctx.moveTo(x,y);started=true;}else{ctx.lineTo(x,y);}}
    ctx.stroke();
}
function drawMiniVol(ctx,bars,w,h){
    var pad={t:4,b:4,l:12,r:12}, cw=w-pad.l-pad.r, ch=h-pad.t-pad.b;
    if(bars.length<2||cw<=0||ch<=0)return;
    var maxV=0; for(var i=0;i<bars.length;i++)maxV=Math.max(maxV,bars[i].v);
    if(maxV===0)return;
    function scaleY(v){return pad.t+ch*(1-v/maxV);}
    var stepX=cw/Math.max(bars.length-1,1);
    ctx.clearRect(0,0,w,h); ctx.fillStyle='#1a1a2e'; ctx.fillRect(0,0,w,h);
    var barW=Math.max(1,stepX*0.6);
    for(var i=0;i<bars.length;i++){
        var b=bars[i], x=pad.l+i*stepX, isUp=b.c>=b.o;
        ctx.fillStyle=isUp?'rgba(239,83,80,0.5)':'rgba(38,166,154,0.5)';
        ctx.fillRect(x-barW/2,scaleY(b.v),barW,Math.max(1,ch*(b.v/maxV)));
    }
    ctx.strokeStyle='#f6ad55'; ctx.lineWidth=1; ctx.beginPath();
    var started=false;
    for(var i=0;i<bars.length;i++){
        var sum=0,cnt=0; for(var j=Math.max(0,i-4);j<=i;j++){sum+=bars[j].v;cnt++;}
        var x=pad.l+i*stepX, y=scaleY(sum/cnt);
        if(!started){ctx.moveTo(x,y);started=true;}else{ctx.lineTo(x,y);}
    }
    ctx.stroke();
}
</script>"""

    modal_html = """<div id="stockModal" class="modal-overlay" style="display:none" onclick="if(event.target===this)closeModal()">
    <div class="modal-box">
        <div class="modal-header">
            <h2 id="modalTitle">股票</h2>
            <button class="modal-close" onclick="closeModal()">✕</button>
        </div>
        <div class="modal-body">
            <div class="snap-grid" id="snapGrid"></div>
            <div class="chart-label"><span id="chartDateRange"></span> <span>白线=短期 黄线=中期</span></div>
            <div class="chart-wrap"><canvas id="klineCanvas"></canvas></div>
            <div class="chart-wrap" style="margin-top:4px;padding:8px 12px;"><canvas id="volCanvas"></canvas></div>
        </div>
    </div>
</div>"""

    # 新闻HTML
    news_html = ""
    if news:
        # 按分类分组
        cat_order = ["政策利好", "产业动态", "公司公告", "机构观点", "资金面", "其他"]
        cats = {}
        for n in news:
            cat = n.get("category", "其他")
            if cat not in cats:
                cats[cat] = []
            cats[cat].append(n)

        for cat in cat_order:
            items = cats.get(cat, [])
            if not items:
                continue
            news_html += f'<div class="news-cat"><h3>{cat} ({len(items)})</h3><ul>'
            for item in items:
                impact = item.get("impact", "")
                impact_cls = {"利好": "good", "利空": "bad", "中性": "neutral"}.get(impact, "")
                news_html += f"""
                    <li>
                        <span class="news-date">{item.get('date', '')}</span>
                        <span class="news-source">{item.get('source', '')}</span>
                        {f'<span class="impact {impact_cls}">{impact}</span>' if impact else ''}
                        <strong>{item.get('title', '')}</strong>
                        <p class="news-summary">{item.get('summary', '')}</p>
                    </li>"""
            news_html += "</ul></div>"

    # 涨幅最大/最小
    top_g = stats.get("top_gainer")
    top_l = stats.get("top_loser")

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{sector} · 板块深度分析报告</title>
<style>
* {{ margin:0; padding:0; box-sizing:border-box; }}
body {{ font-family: -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif; background:#f5f6f8; color:#2c3e50; }}
.header {{ background:linear-gradient(135deg,#1a1a2e,#16213e); color:#fff; padding:32px 40px; }}
.header h1 {{ font-size:24px; font-weight:700; }}
.header .meta {{ font-size:13px; color:#8899aa; margin-top:6px; }}
.oamv-badge {{ display:inline-block; padding:4px 14px; border-radius:20px; font-size:12px; font-weight:600; margin-top:8px; }}
.oamv-badge.good {{ background:rgba(56,161,105,0.2); color:#68d391; }}
.oamv-badge.neutral {{ background:rgba(237,137,54,0.2); color:#f6ad55; }}
.oamv-badge.warn {{ background:rgba(237,137,54,0.2); color:#f6ad55; }}
.oamv-badge.danger {{ background:rgba(229,62,62,0.2); color:#fc8181; }}
.container {{ padding:24px 40px; }}
.section-title {{ font-size:16px; font-weight:700; color:#1a1a2e; margin:24px 0 16px; padding-bottom:8px; border-bottom:2px solid #e8ecf1; }}
.cards {{ display:grid; grid-template-columns:repeat(auto-fill, minmax(160px, 1fr)); gap:12px; margin-bottom:24px; }}
.card {{ background:#fff; border-radius:10px; padding:16px; box-shadow:0 1px 3px rgba(0,0,0,.04); }}
.card .val {{ font-size:20px; font-weight:700; color:#1a1a2e; }}
.card .label {{ font-size:11px; color:#8899aa; margin-top:4px; }}
.card .sub {{ font-size:10px; color:#a0aec0; margin-top:2px; }}
.card.flow .val {{ font-size:18px; }}
.stock-table {{ width:100%; border-collapse:collapse; background:#fff; border-radius:10px; overflow:hidden; box-shadow:0 1px 3px rgba(0,0,0,.04); }}
.stock-table th {{ background:#f7fafc; padding:10px 12px; text-align:left; font-size:11px; font-weight:600; color:#718096; border-bottom:1px solid #e8ecf1; white-space:nowrap; }}
.stock-table td {{ padding:10px 12px; font-size:12px; border-bottom:1px solid #f0f3f7; }}
.stock-table tr:last-child td {{ border-bottom:none; }}
.stock-table tr:hover {{ background:#f0f6ff; }}
.stock-table .code {{ font-family:"SF Mono","Fira Code",monospace; font-size:11px; color:#4a90d9; font-weight:600; }}
.stock-table .name {{ font-weight:600; }}
.stock-table .num {{ text-align:center; }}
.stock-table .up {{ color:#e53e3e; }}
.stock-table .down {{ color:#38a169; }}
.news-cat {{ margin-bottom:20px; }}
.news-cat h3 {{ font-size:14px; font-weight:600; color:#2b6cb0; margin-bottom:8px; }}
.news-cat ul {{ list-style:none; }}
.news-cat li {{ background:#fff; border-radius:8px; padding:12px 16px; margin-bottom:6px; box-shadow:0 1px 2px rgba(0,0,0,.03); }}
.news-cat .news-date {{ font-size:11px; color:#8899aa; margin-right:8px; }}
.news-cat .news-source {{ font-size:11px; color:#4a90d9; margin-right:8px; }}
.news-cat .impact {{ display:inline-block; padding:1px 8px; border-radius:10px; font-size:10px; font-weight:600; margin-right:8px; }}
.news-cat .impact.good {{ background:#f0fff4; color:#38a169; }}
.news-cat .impact.bad {{ background:#fff5f5; color:#e53e3e; }}
.news-cat .impact.neutral {{ background:#f7fafc; color:#718096; }}
.news-cat .news-summary {{ font-size:12px; color:#718096; margin-top:4px; line-height:1.5; }}
.footer {{ text-align:center; padding:24px; font-size:11px; color:#a0aec0; border-top:1px solid #e8ecf1; margin-top:32px; }}
.tag {{ display:inline-block; padding:2px 8px; border-radius:4px; font-size:10px; font-weight:600; }}
.tag.ok {{ background:#c6f6d5; color:#276749; }}
.tag.fail {{ background:#fed7d7; color:#9b2c2c; }}
.modal-overlay {{ display:none; position:fixed; top:0; left:0; width:100%; height:100%; background:rgba(0,0,0,0.6); z-index:1000; justify-content:center; align-items:center; }}
.modal-box {{ background:#fff; border-radius:12px; width:90%; max-width:820px; max-height:90vh; overflow-y:auto; box-shadow:0 10px 40px rgba(0,0,0,0.3); }}
.modal-header {{ display:flex; justify-content:space-between; align-items:center; padding:16px 24px; border-bottom:1px solid #e8ecf1; }}
.modal-header h2 {{ font-size:16px; font-weight:700; color:#1a1a2e; }}
.modal-close {{ background:none; border:none; font-size:20px; cursor:pointer; color:#a0aec0; padding:4px 8px; border-radius:4px; }}
.modal-close:hover {{ background:#f0f3f7; color:#2c3e50; }}
.modal-body {{ padding:20px 24px 24px; }}
.snap-grid {{ display:grid; grid-template-columns:repeat(auto-fill, minmax(100px,1fr)); gap:8px; margin-bottom:20px; }}
.snap-item {{ background:#f7fafc; border-radius:8px; padding:10px; text-align:center; }}
.snap-label {{ display:block; font-size:10px; color:#a0aec0; margin-bottom:2px; }}
.snap-val {{ display:block; font-size:16px; font-weight:700; color:#2d3748; }}
.snap-bull {{ border:1px solid #e53e3e; }}
.chart-wrap {{ background:#1a1a2e; border-radius:8px; padding:12px; }}
.chart-wrap canvas {{ display:block; width:100%; }}
.chart-label {{ display:flex; justify-content:space-between; font-size:11px; color:#8899aa; margin-bottom:4px; }}
</style>
</head>
<body>
<div class="header">
    <h1>{sector} · 板块深度分析报告</h1>
    <div class="meta">生成时间: {gen_time[:19]}  ·  覆盖 {stats.get("stock_count", 0)} 只龙头股</div>
    {oamv_html}
</div>

<div class="container">
    <h2 class="section-title">📊 板块概览</h2>
    <div class="cards">
        {''.join(f'<div class="card"><div class="val">{v}</div><div class="label">{l}</div><div class="sub">{s}</div></div>' for l, v, s in stats_cards)}
    </div>"""

    # 资金流向卡片
    if flow_cards:
        html += f"""
    <h2 class="section-title">💰 资金流向（近5日）</h2>
    <div class="cards">
        {''.join(f'<div class="card flow"><div class="val" style="color:{c}">{v}</div><div class="label">{l}</div></div>' for l, v, c in flow_cards)}
    </div>"""

    # 龙虎
    html += """
    <div style="display:flex;gap:16px;margin-bottom:20px;font-size:12px;color:#718096;">"""
    if top_g:
        html += f'<div>📈 近5日最强: <strong>{top_g.get("name", "")}</strong> ({top_g.get("chg_pct", "")}%)</div>'
    if top_l:
        html += f'<div>📉 近5日最弱: <strong>{top_l.get("name", "")}</strong> ({top_l.get("chg_pct", "")}%)</div>'
    html += "</div>"

    # 个股表
    html += f"""
    <h2 class="section-title">📋 龙头股全景数据</h2>
    <div style="overflow-x:auto;">
    <table class="stock-table">
        <thead>
            <tr>
                <th>代码</th>
                <th>名称</th>
                <th>现价</th>
                <th>市值</th>
                <th>PE</th>
                <th>5日涨跌</th>
                <th>J值</th>
                <th>多头</th>
                <th>黄线上</th>
                <th>砖型</th>
                <th>B1</th>
                <th>5日资金</th>
            </tr>
        </thead>
        <tbody>{rows_html}</tbody>
    </table>
    </div>
    <p style="font-size:11px;color:#a0aec0;margin:8px 0 16px;">
        多头=白线>黄线 · 黄线上=收盘价>黄线 · 砖型=砖型图颜色 · B1=12维通过数 · 资金=主力净流入(亿元)
    </p>"""

    # 新闻
    if news_html:
        html += f'<h2 class="section-title">📰 板块新闻</h2>{news_html}'

    # 方法说明
    html += f"""
    <h2 class="section-title">⚙ 方法论</h2>
    <div style="background:#f7fafc;border-radius:8px;padding:16px;font-size:12px;color:#718096;line-height:1.6;">
        <p><strong>数据来源</strong>: 通达信(TDX)行情数据 + 东方财富资金流向API</p>
        <p><strong>Z哥指标</strong>: J值<16=超卖(关注) · KDJ金叉=趋势转多 · 白线>黄线=多头 · 价>黄线=可操作 · 砖型图红色=强势</p>
        <p><strong>PE</strong>: TTM市盈率 = 总市值 / 近12个月净利润（来自最新财报）</p>
        <p><strong>资金流向</strong>: 东方财富统计，主力=超大单+大单（单笔≥20万元）</p>
        <p><strong>龙头股选择</strong>: 市值体量前3 · 营收利润第一梯队 · 主营业务纯正 · 机构共识重仓</p>
        <p style="margin-top:8px;">⚠️ 本报告为量化辅助工具，不构成投资建议。买入前请结合双线地基、0AMV择时等Z哥体系综合判断。</p>
    </div>
</div>

<div class="footer">{sector} · ZettaQuant 板块深度分析 · 数据 {gen_time[:10]}</div>
</body>
</html>"""

    return html + chart_js + modal_html


# ── 主流程 ──

def fetch_sector_data(sector_name: str, stock_codes: list, eng: Engine, fetch_news: bool = True) -> dict:
    """
    完整获取一个板块的数据。

    流程:
    1. 遍历每只股票 → 技术面 + PE + 资金流向
    2. 聚合板块统计 + 板块资金流
    3. 获取0AMV环境数据
    """
    log.info("获取板块数据: %s (%d 只股票)", sector_name, len(stock_codes))

    stocks = []
    for i, code in enumerate(stock_codes):
        log.info("  [%d/%d] %s", i + 1, len(stock_codes), code)
        # 先获取原始K线，同时用于技术面计算和资金流向代理估算
        kdf = eng.klines(code, KLINE_DAYS)
        tech = fetch_stock_tech(eng, code)

        if tech and "error" not in tech and kdf is not None and len(kdf) >= MIN_KLINES:
            cf = fetch_capital_flow(code, klines_df=kdf)
            if cf:
                tech["capital_flow"] = cf
            stocks.append(tech)
            t = tech.get("tech", {})
            cf_src = f" CF:{cf.get('source','?')}" if cf else ""
            log.info("    C=%s J=%s PE=%s B1=%s/12%s",
                     t.get("close", "?"), t.get("J", "?"),
                     t.get("pe_ttm", "?"), t.get("b1_dims", "?"),
                     cf_src)
        else:
            stocks.append(tech)
            if tech:
                log.warning("    ERR: %s", tech.get("error", "未知"))
        time.sleep(0.05)

    # 取股票名称
    for s in stocks:
        if "code" in s:
            df = eng.klines(s["code"], 5)
            if df is not None and len(df) > 0:
                pass  # name lookup from stock_list later
    # get names from stock list
    try:
        slist = eng.stock_list()
        name_map = {s["code"]: s["name"] for s in slist} if slist else {}
    except Exception:
        name_map = {}
    for s in stocks:
        if "code" in s:
            s["name"] = name_map.get(s["code"], "")

    # 板块统计
    stats = compute_sector_stats(stocks)

    # 板块资金流汇总
    stock_flows = [s.get("capital_flow") for s in stocks if "capital_flow" in s]
    sflow = compute_sector_flow(stock_flows)

    # OAMV环境
    oamv_info = {}
    try:
        scan_file = BASE / "output" / "scan_latest.json"
        if scan_file.exists():
            with open(scan_file, "r", encoding="utf-8") as f:
                scan = json.load(f)
            oamv_info = scan.get("oamv", {})
    except Exception:
        pass

    return {
        "sector_name": sector_name,
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "stock_count": len(stock_codes),
        "sector_stats": stats,
        "sector_flow": sflow,
        "oamv": oamv_info,
        "stocks": stocks,
        "news": [],  # 由 skill 工作流填充
    }


def save_report(data: dict, output_dir: str = None) -> tuple:
    """保存板块报告（JSON + HTML）。"""
    out_dir = Path(output_dir) if output_dir else OUTPUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    sector_name = data["sector_name"]
    slug = slugify(sector_name)

    # JSON
    json_path = out_dir / f"{slug}_data.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, default=str)
    log.info("保存JSON: %s", json_path)

    # HTML
    html_content = generate_html(data)
    html_path = out_dir / f"{slug}_report.html"
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html_content)
    log.info("保存HTML: %s (%s bytes)", html_path, html_path.stat().st_size)

    return json_path, html_path


# ── CLI ──

def main():
    parser = argparse.ArgumentParser(description="板块详细报告生成器")
    parser.add_argument("sector_name", help="板块名称 (如 电网设备)")
    parser.add_argument("--codes", help="股票代码列表，逗号分隔 (如 601179,600089)")
    parser.add_argument("--output-dir", default=None, help="输出目录 (默认 output/sectors/)")
    args = parser.parse_args()

    if not args.codes:
        log.error("请提供 --codes 参数")
        sys.exit(1)

    codes = [c.strip() for c in args.codes.split(",") if c.strip()]
    log.info("板块: %s | 股票: %d 只 | %s", args.sector_name, len(codes), " ".join(codes))

    eng = Engine(cache=True)
    if not eng.connect():
        log.error("TDX连接失败")
        sys.exit(1)

    try:
        data = fetch_sector_data(args.sector_name, codes, eng)
        save_report(data, args.output_dir)
    finally:
        eng.disconnect()

    log.info("完成")


if __name__ == "__main__":
    main()
