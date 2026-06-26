"""将扫描数据注入report.html模板，生成带日期的完整可交互报告
输出: output/report_YYYYMMDD.html  (不覆盖旧文件)
"""
import sys, json, glob
from pathlib import Path
from datetime import datetime
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import OUTPUT_DIR, daily_dir

dd       = daily_dir()
OUT      = OUTPUT_DIR
PORT_DIR = Path(__file__).resolve().parent / "portfolio"
TEMPLATE = OUT / "report.html"
SCAN_FILE = dd / "scan_latest.json"
DEEP_FILE = dd / "b1_deep.json"
# 兼容旧路径
if not SCAN_FILE.exists(): SCAN_FILE = OUT / "scan_latest.json"
if not DEEP_FILE.exists(): DEEP_FILE = OUT / "b1_deep.json"

# 恢复模板（防止 report.html 被误删）
def ensure_template():
    if TEMPLATE.exists():
        return
    candidates = sorted(OUT.glob("report_*.html"), reverse=True)
    if not candidates:
        raise FileNotFoundError("找不到 report.html 模板，且没有任何历史报告可恢复")
    src = candidates[0].read_text(encoding="utf-8")
    lines = src.split("\n")
    out = []
    for line in lines:
        s = line.strip()
        if s.startswith("const SCAN_DATA =") and "SCAN_PLACEHOLDER" not in s:
            out.append("const SCAN_DATA = SCAN_PLACEHOLDER;")
        elif s.startswith("const DEEP_DATA =") and "DEEP_PLACEHOLDER" not in s:
            out.append("const DEEP_DATA = DEEP_PLACEHOLDER;")
        elif s.startswith("const PORT_DATA =") and "PORT_PLACEHOLDER" not in s:
            out.append("const PORT_DATA = PORT_PLACEHOLDER;")
        else:
            out.append(line)
    result = "\n".join(out)
    assert "SCAN_PLACEHOLDER" in result and "DEEP_PLACEHOLDER" in result
    TEMPLATE.write_text(result, encoding="utf-8")
    print(f"  ♻️  模板已从 {candidates[0].name} 恢复")

ensure_template()

# Load data
with open(SCAN_FILE, "r", encoding="utf-8") as f:
    scan = json.load(f)
with open(DEEP_FILE, "r", encoding="utf-8") as f:
    deep = json.load(f)

# 打印数据时间，让用户确认数据新鲜度
scan_time = scan.get("time", "unknown")
print(f"📊 数据时间: {scan_time[:19]}  来源: {SCAN_FILE.name}")

# Load latest portfolio snapshot
port_data = {}
port_files = sorted(PORT_DIR.glob("holdings_*.json"), reverse=True)
if port_files:
    with open(port_files[0], "r", encoding="utf-8") as f:
        port_data = json.load(f)
    print(f"📋 Portfolio: {port_files[0].name} ({len(port_data.get('holdings',[]))} holdings)")

# Load template & inject
html = TEMPLATE.read_text(encoding="utf-8")
html = html.replace("SCAN_PLACEHOLDER", json.dumps(scan, ensure_ascii=False), 1)
html = html.replace("DEEP_PLACEHOLDER", json.dumps(deep, ensure_ascii=False), 1)
html = html.replace("PORT_PLACEHOLDER", json.dumps(port_data, ensure_ascii=False), 1)

# 输出到今日目录，文件名始终带时间戳，每次生成独立文件
today = datetime.now().strftime("%Y%m%d")
ts    = datetime.now().strftime("%H%M")
output = dd / f"report_{today}_{ts}.html"

output.write_text(html, encoding="utf-8")
print(f"✅ Report: {output}")
print(f"   Size: {output.stat().st_size / 1024:.1f} KB  |  B1: {len(deep)}  Brick: {len(scan.get('brick',[]))}")
