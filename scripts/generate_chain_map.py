"""
产业链地图 HTML 生成器 v2
==========================
读取 .claude/chains/*_data.json → 生成交互式产业链地图 HTML
含：板块导航 / 龙头表格 / 个股详情弹窗 / K线mini图 / 分析报告链接

用法:
    python generate_chain_map.py                           # 默认取battery_data.json
    python generate_chain_map.py battery_data.json         # 指定文件
"""
import json, re, sys
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
BASE = Path(__file__).resolve().parent.parent
CHAIN_DATA_DIR = BASE / "output" / "chain_data"
OUTPUT = BASE / "output" / "industry_chain_map.html"

SECTORS_DIR = BASE / "output" / "sectors"  # 板块分析报告目录

# 板块报告别名映射：链中板块名 → 对应的板块报告名
# 当精确匹配不存在时，尝试使用别名指向已有报告
REPORT_ALIASES = {
    "特高压输变电": "电网设备",
    "配电与储能": "电网设备",
    "智能电网与能源IT": "电网设备",
    "新能源发电": "电网设备",
    "核电基荷": "电网设备",
}

HEAT_COLORS = {
    "\U0001f525\U0001f525\U0001f525": ("#e53e3e", "#fff5f5", "#feb2b2", "极热·积极配置"),
    "\U0001f525\U0001f525": ("#ed8936", "#fffaf0", "#fbd38d", "热·正常配置"),
    "\U0001f525": ("#ecc94b", "#fffff0", "#faf089", "温·观察"),
}


def slugify(name: str) -> str:
    """中文名 → ASCII slug（匹配 build_sector_detail.py 逻辑）"""
    s = re.sub(r'[^\w一-鿿\s-]', '', name).strip()
    s = re.sub(r'[\s/]+', '_', s)
    s = re.sub(r'_+', '_', s)
    return s.lower()


def resolve_report_name(sector_name: str) -> str:
    """解析板块报告的真实文件名（支持别名映射）。"""
    # 先检查精确匹配
    if (SECTORS_DIR / f"{slugify(sector_name)}_report.html").exists():
        return sector_name
    # 尝试别名映射
    alias = REPORT_ALIASES.get(sector_name)
    if alias and (SECTORS_DIR / f"{slugify(alias)}_report.html").exists():
        return alias
    return sector_name  # 无匹配返回原名称


def has_sector_report(sector_name: str) -> bool:
    """检查板块详细分析报告是否已存在（含别名映射）。"""
    resolved = resolve_report_name(sector_name)
    path = SECTORS_DIR / f"{slugify(resolved)}_report.html"
    return path.exists()


def sector_report_path(sector_name: str) -> str:
    """返回板块报告的相对路径（含别名映射）。"""
    resolved = resolve_report_name(sector_name)
    return f"output/sectors/{slugify(resolved)}_report.html"


def load_chain_data(chain_file: Path) -> dict:
    with open(chain_file, "r", encoding="utf-8") as f:
        return json.load(f)


def make_modal_css() -> str:
    return """
/* ── 弹窗 ── */
.modal-overlay { display:none; position:fixed; top:0; left:0; width:100%; height:100%; background:rgba(0,0,0,.35); z-index:1000; justify-content:center; align-items:center; }
.modal-overlay.show { display:flex; }
.modal-box { background:#fff; border-radius:14px; width:680px; max-width:95vw; max-height:90vh; overflow-y:auto; box-shadow:0 20px 60px rgba(0,0,0,.15); animation:modalIn .2s ease; }
@keyframes modalIn { from{opacity:0;transform:translateY(20px);} to{opacity:1;transform:translateY(0);} }
.modal-hdr { padding:20px 24px 16px; border-bottom:1px solid #e8ecf1; display:flex; justify-content:space-between; align-items:center; position:sticky; top:0; background:#fff; border-radius:14px 14px 0 0; z-index:1; }
.modal-hdr h2 { font-size:18px; font-weight:700; }
.modal-hdr .close-btn { width:32px; height:32px; border:none; background:#f0f3f7; border-radius:50%; font-size:18px; cursor:pointer; display:flex; align-items:center; justify-content:center; color:#718096; }
.modal-hdr .close-btn:hover { background:#e2e8f0; }
.modal-body { padding:20px 24px; }
.modal-body .snap-grid { display:grid; grid-template-columns:repeat(4, 1fr); gap:12px; margin-bottom:20px; }
.modal-body .snap-item { background:#f7fafc; border-radius:8px; padding:12px; text-align:center; }
.snap-item .snap-label { font-size:11px; color:#8899aa; margin-bottom:4px; }
.snap-item .snap-val { font-size:16px; font-weight:700; color:#1a1a2e; }
.snap-item .snap-sub { font-size:11px; color:#a0aec0; }
.snap-item.warn { background:#fff5f5; }
.snap-item.warn .snap-val { color:#e53e3e; }
.snap-item.good { background:#f0fff4; }
.snap-item.good .snap-val { color:#38a169; }

/* DIMS迷你矩阵 */
.dims-matrix { display:grid; grid-template-columns:repeat(6,1fr); gap:6px; margin-bottom:20px; }
.dim-dot { padding:6px 4px; text-align:center; font-size:10px; border-radius:6px; background:#f7fafc; }
.dim-dot.pass { background:#c6f6d5; color:#276749; font-weight:600; }
.dim-dot.fail { background:#fed7d7; color:#9b2c2c; }
.dim-dot .dim-num { font-size:12px; font-weight:700; }

/* 报告链接 */
.report-links { margin-bottom:16px; }
.report-links a { display:inline-block; padding:6px 14px; background:#ebf2fc; color:#2b6cb0; border-radius:20px; font-size:12px; font-weight:600; text-decoration:none; margin:2px 4px; }
.report-links a:hover { background:#bee3f8; }
.report-links .no-report { font-size:12px; color:#cbd5e0; }

/* Mini K线区域 */
.mini-chart { margin-top:16px; }
.mini-chart canvas { width:100%; height:180px; border-radius:8px; background:#fafbfc; }
.chart-legend { display:flex; gap:16px; font-size:11px; color:#718096; margin-top:8px; }
.chart-legend span { display:flex; align-items:center; gap:4px; }
.chart-legend .dot { width:8px; height:8px; border-radius:50%; display:inline-block; }
"""


def make_modal_js() -> str:
    return r"""
const stockData = {};
const stockNames = {};

function loadStockData(chainData) {
    if (!chainData._stock_data) return;
    for (const [code, data] of Object.entries(chainData._stock_data)) {
        stockData[code] = data;
        if (data.name) stockNames[code] = data.name;
    }
}

function showStock(code, name) {
    const data = stockData[code];
    const modal = document.getElementById('stock-modal');
    const body = document.getElementById('modal-body-content');
    if (!data || data.error) {
        body.innerHTML = `<p style="color:#a0aec0;text-align:center;padding:40px;">暂无 ${code} 的技术数据<br><small>该股未触发B1扫描，可手动跑深度分析</small></p>`;
    } else {
        const sn = data.snapshot;
        const dims = sn.b1_detail;
        const dimNames = {
            '1_trend':'趋势','2_dual':'双线','3_above':'黄线上','4_kdj':'KDJ金叉',
            '5_muscle':'肌肉','6_energy':'能量','7_press':'抛压','8_king':'量王',
            '9_turn':'换手','10_yang':'阳线','11_ice':'冰点','12_j':'J值'
        };
        const dimTotal = sn.b1_dims;

        // DIMS矩阵
        let dimsHTML = '<div class="dims-matrix">';
        for (const [key, label] of Object.entries(dimNames)) {
            const pass = dims[key];
            dimsHTML += `<div class="dim-dot ${pass ? 'pass' : 'fail'}"><div class="dim-num">${pass ? '✓' : '✗'}</div>${label}</div>`;
        }
        dimsHTML += '</div>';

        // 报告链接
        let reportsHTML = '<div class="report-links">';
        const reports = data.reports || [];
        if (reports.length > 0) {
            reportsHTML += '<span style="font-size:12px;color:#718096;font-weight:600;">\u{1f4c4} 历史分析报告:</span> ';
            reports.forEach(r => {
                const dateMatch = r.match(/(\d{8})/);
                const dateLabel = dateMatch ? dateMatch[1] : r;
                reportsHTML += `<a href="${r}" target="_blank" title="打开分析报告">${dateLabel}</a> `;
            });
        } else {
            reportsHTML += '<span class="no-report">\u{1f4c4} 暂无历史分析报告</span>';
        }
        reportsHTML += '</div>';

        const jCls = sn.J < 16 ? 'warn' : (sn.J < 0 ? 'warn' : '');
        const aboveCls = sn.above_yl ? 'good' : 'warn';

        body.innerHTML = `
            <div class="snap-grid">
                <div class="snap-item"><div class="snap-label">现价</div><div class="snap-val">${sn.close}</div><div class="snap-sub">开${sn.open} 高${sn.high} 低${sn.low}</div></div>
                <div class="snap-item ${jCls}"><div class="snap-label">J值</div><div class="snap-val">${sn.J}</div><div class="snap-sub">K${sn.K} D${sn.D}</div></div>
                <div class="snap-item"><div class="snap-label">白线 / 黄线</div><div class="snap-val">${sn.wl} / ${sn.yl}</div><div class="snap-sub">${sn.dual_bull ? '多头 ✓' : '空头'}</div></div>
                <div class="snap-item ${aboveCls}"><div class="snap-label">价 vs 黄线</div><div class="snap-val">${sn.above_yl ? '上方' : '下方'}</div><div class="snap-sub">${(sn.close/sn.yl*100-100).toFixed(1)}%</div></div>
                <div class="snap-item"><div class="snap-label">砖型图</div><div class="snap-val">${sn.brick_red ? '红砖' : '绿砖'}</div><div class="snap-sub">强度${sn.brick_str ? (sn.brick_str*100).toFixed(0)+'%' : '-'}</div></div>
                <div class="snap-item"><div class="snap-label">B1维度</div><div class="snap-val">${dimTotal}/12</div><div class="snap-sub">J${sn.j_oversold ? '<16 超卖' : '≥16'}</div></div>
                <div class="snap-item"><div class="snap-label">5日涨跌</div><div class="snap-val" style="color:${(sn.chg_5d||0)>=0?'#38a169':'#e53e3e'}">${sn.chg_5d!=null ? (sn.chg_5d>0?'+':'')+sn.chg_5d+'%' : '-'}</div><div class="snap-sub">30日${sn.chg_30d!=null ? (sn.chg_30d>0?'+':'')+sn.chg_30d+'%' : '-'}</div></div>
                <div class="snap-item"><div class="snap-label">量</div><div class="snap-val">${(sn.volume/10000).toFixed(0)}万</div><div class="snap-sub">昨${(sn.volume_prev/10000).toFixed(0)}万</div></div>
            </div>
            ${dimsHTML}
            ${reportsHTML}
            <div class="mini-chart"><canvas id="mini-kline" width="640" height="180"></canvas></div>
            <div class="mini-chart"><canvas id="mini-vol" width="640" height="70"></canvas></div>
            <div class="chart-legend">
                <span><span class="dot" style="background:#4a90d9;"></span> 白线</span>
                <span><span class="dot" style="background:#ecc94b;"></span> 黄线</span>
                <span><span class="dot" style="background:#e53e3e;"></span> 价格</span>
                <span><span class="dot" style="background:#ed8936;"></span> 5日均量</span>
                <span style="margin-left:auto;font-size:10px;">近60交易日</span>
            </div>
        `;

        // 画Mini K线 + 成交量
        setTimeout(() => { drawMiniKline(code, data); drawMiniVol(code, data); }, 50);
    }

    document.getElementById('modal-stock-name').textContent = `${code} ${name || ''}`;
    document.getElementById('stock-modal').classList.add('show');
}

function closeModal() {
    document.getElementById('stock-modal').classList.remove('show');
}

function drawMiniKline(code, data) {
    const canvas = document.getElementById('mini-kline');
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    const bars = (data.bars || []).slice(-60);
    if (bars.length === 0) return;

    const W = canvas.width, H = canvas.height;
    const pad = {top:10, right:20, bottom:25, left:50};
    const pw = W - pad.left - pad.right;
    const ph = H - pad.top - pad.bottom;

    // 价格范围
    const closes = bars.map(b => b.c);
    const highs = bars.map(b => b.h);
    const lows = bars.map(b => b.l);
    const minP = Math.min(...lows);
    const maxP = Math.max(...highs);
    const pRange = maxP - minP || 1;

    const scaleX = i => pad.left + (i / (bars.length - 1)) * pw;
    const scaleY = p => pad.top + (1 - (p - minP) / pRange) * ph;

    // 网格
    ctx.strokeStyle = '#f0f3f7';
    ctx.lineWidth = 1;
    for (let i = 0; i < 4; i++) {
        const y = pad.top + (ph / 4) * i;
        ctx.beginPath(); ctx.moveTo(pad.left, y); ctx.lineTo(W - pad.right, y); ctx.stroke();
    }

    // 砖型图区域（背景色带）
    for (let i = 0; i < bars.length; i++) {
        const b = bars[i];
        const x = scaleX(i);
        const bw = pw / bars.length;
        ctx.fillStyle = b.br ? 'rgba(56,161,105,0.12)' : 'rgba(229,62,62,0.06)';
        ctx.fillRect(x - bw/2, pad.top, bw, ph);
    }

    // 黄线
    ctx.strokeStyle = '#ecc94b';
    ctx.lineWidth = 1.5;
    ctx.setLineDash([4, 3]);
    ctx.beginPath();
    let started = false;
    for (let i = 0; i < bars.length; i++) {
        if (bars[i].y == null) continue;
        const x = scaleX(i), y = scaleY(bars[i].y);
        if (!started) { ctx.moveTo(x, y); started = true; }
        else ctx.lineTo(x, y);
    }
    ctx.stroke();
    ctx.setLineDash([]);

    // 白线
    ctx.strokeStyle = '#4a90d9';
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    started = false;
    for (let i = 0; i < bars.length; i++) {
        if (bars[i].w == null) continue;
        const x = scaleX(i), y = scaleY(bars[i].w);
        if (!started) { ctx.moveTo(x, y); started = true; }
        else ctx.lineTo(x, y);
    }
    ctx.stroke();

    // K线小蜡烛
    const candleW = Math.max(1, pw / bars.length * 0.6);
    for (let i = 0; i < bars.length; i++) {
        const b = bars[i];
        const x = scaleX(i);
        const yO = scaleY(b.o), yC = scaleY(b.c);
        const yH = scaleY(b.h), yL = scaleY(b.l);

        const isYang = b.c >= b.o;
        ctx.strokeStyle = isYang ? '#e53e3e' : '#38a169';
        ctx.fillStyle = isYang ? '#e53e3e' : '#38a169';

        // 影线
        ctx.beginPath();
        ctx.moveTo(x, yH); ctx.lineTo(x, yL);
        ctx.stroke();

        // 实体
        const bodyTop = Math.min(yO, yC);
        const bodyH = Math.max(1, Math.abs(yC - yO));
        if (isYang) {
            ctx.fillRect(x - candleW/2, bodyTop, candleW, bodyH);
        } else {
            ctx.fillRect(x - candleW/2, bodyTop, candleW, bodyH);
        }
    }

    // 价格标签
    ctx.fillStyle = '#718096';
    ctx.font = '10px -apple-system, sans-serif';
    ctx.textAlign = 'right';
    for (let i = 0; i < 5; i++) {
        const p = minP + (pRange / 4) * i;
        const y = pad.top + (ph / 4) * (4 - i);
        ctx.fillText(p.toFixed(2), pad.left - 6, y + 3);
    }

    // 日期标签
    ctx.textAlign = 'center';
    const dateLabels = [0, Math.floor(bars.length/4), Math.floor(bars.length/2), Math.floor(bars.length*3/4), bars.length-1];
    dateLabels.forEach(i => {
        if (i < bars.length && bars[i].t) {
            ctx.fillText(bars[i].t.slice(5), scaleX(i), H - 6);
        }
    });
}

function drawMiniVol(code, data) {
    const canvas = document.getElementById('mini-vol');
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    const bars = (data.bars || []).slice(-60);
    if (bars.length === 0) return;

    const W = canvas.width, H = canvas.height;
    const pad = {top:4, right:20, bottom:14, left:50};
    const pw = W - pad.left - pad.right;
    const ph = H - pad.top - pad.bottom;
    const maxV = Math.max(...bars.map(b => b.v));

    const scaleX = i => pad.left + (i / (bars.length - 1)) * pw;
    const scaleH = v => (v / maxV) * ph;

    const barW = Math.max(1, pw / bars.length * 0.55);

    for (let i = 0; i < bars.length; i++) {
        const b = bars[i];
        const x = scaleX(i);
        const h = scaleH(b.v);
        const isYang = b.c >= b.o;
        ctx.fillStyle = isYang ? 'rgba(229,62,62,0.55)' : 'rgba(13,159,95,0.4)';
        ctx.fillRect(x - barW/2, pad.top + ph - h, barW, h);
    }

    // 5日均量线
    ctx.strokeStyle = '#ed8936';
    ctx.lineWidth = 1.2;
    ctx.beginPath();
    for (let i = 0; i < bars.length; i++) {
        let sum = 0, cnt = 0;
        for (let j = Math.max(0, i-4); j <= i; j++) { sum += bars[j].v; cnt++; }
        const ma5 = sum / cnt;
        const x = scaleX(i);
        const y = pad.top + ph - scaleH(ma5);
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
    }
    ctx.stroke();

    // 量标签
    ctx.fillStyle = '#718096';
    ctx.font = '9px -apple-system, sans-serif';
    ctx.textAlign = 'right';
    const volLabels = [0, maxV/2, maxV];
    volLabels.forEach(v => {
        const y = pad.top + ph - scaleH(v);
        const label = v >= 1e8 ? (v/1e8).toFixed(1)+'亿' : (v/1e4).toFixed(0)+'万';
        ctx.fillText(label, pad.left - 5, y + 3);
    });
}

// 点击遮罩关闭
document.getElementById('stock-modal').addEventListener('click', function(e) {
    if (e.target === this) closeModal();
});
// ESC关闭
document.addEventListener('keydown', function(e) {
    if (e.key === 'Escape') closeModal();
});
"""


def render_html(chain: dict) -> str:
    scan_time = chain.get("_fetched_at", "")[:16]

    # 建立 stock name lookup
    stock_names = {}
    for layer in chain["layers"]:
        for sector in layer["sectors"]:
            for ldr in sector["leaders"]:
                stock_names[ldr["code"]] = ldr["name"]

    # ── 侧边栏 ──
    nav_parts = []
    layer_idx = 0
    sector_js_parts = []

    for layer in chain["layers"]:
        lid = f"layer-{layer_idx}"
        nav_parts.append(f'<li class="tree-layer" data-id="{lid}">')
        nav_parts.append(f'  <div class="tree-layer-name" onclick="toggleLayer(\'{lid}\')">')
        nav_parts.append(f'    <span class="arrow" id="arrow-{lid}">&#9660;</span> {layer["name"]}')
        nav_parts.append(f'  </div>')
        nav_parts.append(f'  <ul class="tree-sectors" id="sectors-{lid}">')

        for sector in layer["sectors"]:
            sid = f"sec-{layer_idx}-{sector['name']}"
            h_cls = {"\U0001f525\U0001f525\U0001f525": "hot3", "\U0001f525\U0001f525": "hot2", "\U0001f525": "hot1"}.get(sector["heat"], "")

            nav_parts.append(f'    <li class="tree-sector {h_cls}">')
            nav_parts.append(f'      <a href="#" onclick="showSector(\'{sid}\')">{sector["name"]}</a>')
            nav_parts.append(f'    </li>')

            # 构建板块面板
            h_color, h_bg, h_brd, h_label = HEAT_COLORS.get(sector["heat"], ("#a0aec0", "#f7fafc", "#e2e8f0", ""))
            rows_html = ""
            for ldr in sector["leaders"]:
                code = ldr["code"]
                sd = (chain.get("_stock_data", {}).get(code) or {}).get("snapshot")
                has_data = sd is not None
                row_cls = "has-data" if has_data else "no-data"
                close_str = f"{sd['close']:.2f}" if sd else "—"
                j_str = f"{sd['J']:.1f}" if sd else "—"
                dims_str = f"{sd['b1_dims']}" if sd else "—"
                brick_str = ("红" if sd["brick_red"] else "绿") if sd else "—"
                risk_str = "—"
                j_cls = "red" if sd and sd["J"] < 16 else ""

                rows_html += f"""
                <tr class="{row_cls}" onclick="showStock('{code}','{ldr["name"]}')" title="点击查看详情">
                    <td class="code-cell">{code}</td>
                    <td class="name-cell">{ldr["name"]}<span class="why-tip">{ldr["why"]}</span></td>
                    <td class="val-cell">{close_str}</td>
                    <td class="{j_cls}">{j_str}</td>
                    <td>{dims_str}</td>
                    <td>{brick_str}</td>
                    <td>{risk_str}</td>
                </tr>"""

            # 板块报告链接
            has_report = has_sector_report(sector["name"])
            report_html = ""
            if has_report:
                report_html = f"""
                <div class="sector-report-link">
                    <span class="report-badge">📄 板块报告已生成</span>
                    <a href="{sector_report_path(sector["name"])}" target="_blank" class="report-link">查看详细板块报告 →</a>
                </div>"""
            else:
                report_html = f"""
                <div class="sector-report-link muted">
                    <span class="report-badge-no">📄 板块报告待生成</span>
                    <span class="report-hint">运行 <code>python build_sector_detail.py "{sector["name"]}" --codes ...</code></span>
                </div>"""

            panel_html = f"""
            <div class="sector-hero">
                <span class="heat-badge" style="background:{h_bg};color:{h_color};border:1px solid {h_brd};">{sector["heat"]} {h_label}</span>
                <div class="note">{sector["note"]}</div>
            </div>
            {report_html}
            <table class="stock-table">
                <thead><tr><th>代码</th><th>名称</th><th>现价</th><th>J值</th><th>B1维</th><th>砖型图</th><th>排雷</th></tr></thead>
                <tbody>{rows_html}</tbody>
            </table>
            <p class="table-note">* 点击行查看个股详情弹窗 · 蓝色行=有实时数据 · 灰色行=无扫描数据</p>"""

            # Escape for JS
            panel_html_escaped = panel_html.replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n")
            sector_js_parts.append(f"  panels['{sid}']={{name:'{sector['name']}',html:'{panel_html_escaped}'}};")

        nav_parts.append(f'  </ul>')
        nav_parts.append(f'</li>')
        layer_idx += 1

    nav_html = "\n".join(nav_parts)
    panels_js = "\n".join(sector_js_parts)

    # stock name map for JS
    names_js = json.dumps(stock_names, ensure_ascii=False)

    html = f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{chain["name"]} · 产业链地图</title>
<style>
* {{ margin:0; padding:0; box-sizing:border-box; }}
body {{ font-family: -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif; background:#f5f6f8; color:#2c3e50; display:flex; height:100vh; overflow:hidden; }}
a {{ text-decoration:none; color:inherit; }}

#sidebar {{ width:280px; min-width:280px; background:#fff; border-right:1px solid #e8ecf1; display:flex; flex-direction:column; overflow:hidden; }}
#sidebar-header {{ padding:20px 20px 12px; border-bottom:1px solid #e8ecf1; }}
#sidebar-header h2 {{ font-size:16px; font-weight:600; color:#1a1a2e; }}
#sidebar-header .meta {{ font-size:11px; color:#8899aa; margin-top:4px; }}
#search-box {{ margin:12px 20px; }}
#search-box input {{ width:100%; padding:8px 12px; border:1px solid #dde3ea; border-radius:6px; font-size:13px; outline:none; }}
#search-box input:focus {{ border-color:#4a90d9; }}
#nav-tree {{ flex:1; overflow-y:auto; padding:8px 0; }}
#nav-tree ul {{ list-style:none; }}
#nav-tree li {{ font-size:13px; }}
.tree-layer-name {{ padding:10px 20px; cursor:pointer; font-weight:600; color:#1a1a2e; display:flex; align-items:center; gap:6px; user-select:none; }}
.tree-layer-name:hover {{ background:#f0f4f8; }}
.arrow {{ font-size:10px; transition:transform 0.2s; display:inline-block; }}
.arrow.collapsed {{ transform:rotate(-90deg); }}
.tree-sectors {{ border-left:2px solid #e8ecf1; margin-left:28px; }}
.tree-sector a {{ display:block; padding:8px 20px 8px 16px; color:#4a5568; border-left:3px solid transparent; transition:all 0.15s; }}
.tree-sector a:hover {{ background:#f0f4f8; border-left-color:#4a90d9; color:#1a1a2e; }}
.tree-sector.hot3 a::before {{ content:"\\25CF "; color:#e53e3e; font-size:10px; }}
.tree-sector.hot2 a::before {{ content:"\\25CF "; color:#ed8936; font-size:10px; }}
.tree-sector.hot1 a::before {{ content:"\\25CF "; color:#ecc94b; font-size:10px; }}
.tree-sector a.active {{ background:#ebf2fc; border-left-color:#4a90d9; color:#2b6cb0; font-weight:600; }}

#content {{ flex:1; overflow-y:auto; padding:28px 32px; }}
#content-header {{ margin-bottom:24px; }}
#content-header h1 {{ font-size:22px; font-weight:700; color:#1a1a2e; }}
#content-header .sub {{ font-size:13px; color:#8899aa; margin-top:4px; }}

.sector-hero {{ margin-bottom:20px; }}
.heat-badge {{ display:inline-block; padding:4px 14px; border-radius:20px; font-size:13px; font-weight:600; margin-bottom:8px; }}
.note {{ font-size:13px; color:#718096; line-height:1.6; background:#f7fafc; padding:12px 16px; border-radius:8px; border-left:3px solid #4a90d9; }}

.sector-report-link {{ margin:12px 0; display:flex; align-items:center; gap:12px; }}
.sector-report-link.muted {{ opacity:0.6; }}
.report-badge {{ background:#ebf8ff; color:#2b6cb0; padding:4px 12px; border-radius:20px; font-size:12px; font-weight:500; }}
.report-badge-no {{ background:#f7fafc; color:#a0aec0; padding:4px 12px; border-radius:20px; font-size:12px; }}
.report-link {{ color:#4a90d9; font-size:13px; text-decoration:underline; font-weight:500; }}
.report-link:hover {{ color:#2b6cb0; }}
.report-hint {{ font-size:11px; color:#a0aec0; }}
.report-hint code {{ font-size:10px; background:#edf2f7; padding:1px 6px; border-radius:3px; }}

.stock-table {{ width:100%; border-collapse:collapse; background:#fff; border-radius:10px; overflow:hidden; box-shadow:0 1px 3px rgba(0,0,0,.04); }}
.stock-table th {{ background:#f7fafc; padding:10px 14px; text-align:left; font-size:11px; font-weight:600; color:#718096; text-transform:uppercase; letter-spacing:.5px; border-bottom:1px solid #e8ecf1; }}
.stock-table td {{ padding:10px 14px; font-size:13px; border-bottom:1px solid #f0f3f7; }}
.stock-table tr:last-child td {{ border-bottom:none; }}
.stock-table tr.has-data {{ cursor:pointer; }}
.stock-table tr.has-data:hover {{ background:#f0f6ff; }}
.stock-table tr.no-data {{ opacity:0.55; }}
.code-cell {{ font-family:"SF Mono","Fira Code",monospace; font-size:12px; color:#4a90d9; font-weight:600; }}
.name-cell {{ position:relative; }}
.why-tip {{ display:none; position:absolute; left:0; bottom:110%; background:#1a1a2e; color:#fff; font-size:11px; padding:6px 10px; border-radius:6px; white-space:nowrap; max-width:320px; z-index:10; pointer-events:none; }}
.name-cell:hover .why-tip {{ display:block; }}
.val-cell {{ font-weight:600; }}
.red {{ color:#e53e3e; }}
.table-note {{ margin-top:12px; font-size:11px; color:#a0aec0; }}

{make_modal_css()}

.empty-state {{ text-align:center; padding:60px 20px; color:#a0aec0; }}
.empty-state .icon {{ font-size:48px; margin-bottom:12px; }}
</style>
</head>
<body>

<div id="sidebar">
    <div id="sidebar-header">
        <h2>{chain["name"]}</h2>
        <div class="meta">{chain["updated"]} &middot; 数据 {scan_time}</div>
    </div>
    <div id="search-box">
        <input type="text" placeholder="搜索代码/名称..." oninput="searchTree(this.value)">
    </div>
    <nav id="nav-tree"><ul>{nav_html}</ul></nav>
</div>

<div id="content">
    <div id="content-header">
        <h1>{chain["name"]}</h1>
        <div class="sub">{chain["description"]}</div>
    </div>
    <div id="panel-area">
        <div class="empty-state"><div class="icon">\U0001f4ca</div><p>从左侧选择一个板块查看详情</p></div>
    </div>
</div>

<!-- 股票详情弹窗 -->
<div class="modal-overlay" id="stock-modal">
    <div class="modal-box">
        <div class="modal-hdr">
            <h2 id="modal-stock-name"></h2>
            <button class="close-btn" onclick="closeModal()">&times;</button>
        </div>
        <div class="modal-body" id="modal-body-content"></div>
    </div>
</div>

<script>
const panels = {{}};
{panels_js}
const NAMES = {names_js};

// 加载链数据到 stockData
{make_modal_js()}

// 从 chain 数据加载 stockData 和 stockNames
(function() {{
    const rawData = {json.dumps(chain.get("_stock_data", {}), ensure_ascii=False)};
    for (const [code, data] of Object.entries(rawData)) {{
        stockData[code] = data;
        stockNames[code] = NAMES[code] || data.name || code;
    }}
}})();

function showSector(secId) {{
    if (!panels[secId]) return;
    document.getElementById('panel-area').innerHTML = panels[secId].html;
    document.querySelectorAll('.tree-sector a').forEach(a => a.classList.remove('active'));
    const link = document.querySelector(`[onclick="showSector('${{secId}}')"]`);
    if (link) link.classList.add('active');
}}

function toggleLayer(layerId) {{
    const ul = document.getElementById('sectors-' + layerId);
    const arrow = document.getElementById('arrow-' + layerId);
    if (ul.style.display === 'none') {{
        ul.style.display = 'block'; arrow.classList.remove('collapsed');
    }} else {{
        ul.style.display = 'none'; arrow.classList.add('collapsed');
    }}
}}

function searchTree(q) {{
    const lower = q.toLowerCase();
    document.querySelectorAll('.tree-sector').forEach(el => {{
        el.style.display = el.textContent.toLowerCase().includes(lower) ? '' : 'none';
    }});
}}
</script>
</body>
</html>'''
    return html


def main():
    chain_file = None
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if args:
        f = CHAIN_DATA_DIR / args[0]
        if f.exists():
            chain_file = f
    if chain_file is None:
        files = sorted(CHAIN_DATA_DIR.glob("*_data.json"))
        if files:
            chain_file = files[0]

    if chain_file is None:
        print(f"用法: 先运行 fetch_chain_data.py 拉数据，再运行本脚本")
        print(f"或: python generate_chain_map.py battery_data.json")
        return

    print(f"读取: {chain_file}")
    chain = load_chain_data(chain_file)
    print(f"产业链: {chain['name']}")
    codes = sum(len(s["leaders"]) for l in chain["layers"] for s in l["sectors"])
    with_data = sum(1 for v in chain.get("_stock_data", {}).values() if "snapshot" in v)
    with_reports = sum(1 for v in chain.get("_stock_data", {}).values() if len(v.get("reports", [])) > 0)
    print(f"  龙头股: {codes} 只  有技术数据: {with_data}  有分析报告: {with_reports}")

    html = render_html(chain)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"生成: {OUTPUT} ({OUTPUT.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
