"""
一键运行入口 — 云总 B1/砖型图扫描系统
========================================
用法:
    python run.py            # 完整流程：拉最新数据 → 深度分析 → 生成网页 → 自动打开
    python run.py --scan     # 仅扫描+生成网页，跳过深度分析
    python run.py --build    # 仅用现有数据重新生成网页
    python run.py --no-open  # 不自动打开浏览器（可与其他参数组合）

每次运行都强制从 TDX 拉最新数据，不复用任何缓存。
"""
import sys, subprocess, time, os
from pathlib import Path
from datetime import datetime

BASE   = Path(__file__).resolve().parent
PYTHON = sys.executable
OUTPUT = BASE / "output"

def run(script, label):
    print(f"\n{'='*60}")
    print(f"  ▶ {label}")
    print(f"{'='*60}")
    t0 = time.time()
    result = subprocess.run([PYTHON, str(BASE / "scripts" / script)], cwd=str(BASE))
    elapsed = time.time() - t0
    if result.returncode != 0:
        print(f"\n❌ {label} 失败 (exit {result.returncode})")
        sys.exit(result.returncode)
    print(f"  ✅ {label} 完成 ({elapsed:.0f}s)")

def latest_report() -> Path:
    """找今日目录下最新生成的报告"""
    today = datetime.now().strftime("%Y%m%d")
    dd = OUTPUT / today
    htmls = sorted(dd.glob("report_*.html"), reverse=True) if dd.exists() else []
    if not htmls:
        htmls = sorted(OUTPUT.glob(f"report_{today}*.html"), reverse=True)
    return htmls[0] if htmls else None

args = set(sys.argv[1:])
no_open = "--no-open" in args

if "--build" in args:
    run("build_report.py", "生成网页报告")
elif "--scan" in args:
    run("scan_now.py",     "Step 1/2  全市场扫描（拉最新数据）")
    run("build_report.py", "Step 2/2  生成网页报告")
else:
    run("scan_now.py",         "Step 1/3  全市场扫描（拉最新数据）")
    run("b1_deep_analysis.py", "Step 2/3  B1深度分析")
    run("build_report.py",     "Step 3/3  生成网页报告")

# 打印报告路径，并自动用系统浏览器打开
report = latest_report()
if report:
    print(f"\n{'='*60}")
    print(f"  📄 报告: {report}")
    print(f"{'='*60}")
    if not no_open:
        os.startfile(str(report))
