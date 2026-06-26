# 快捷指令映射

## 你自己运行（无需云总）

| 命令 | 说明 |
|------|------|
| `python run.py` | 完整流程：扫描 → 深度分析 → 生成网页（约5-6分钟）|
| `python run.py --scan` | 仅扫描+生成网页，跳过B1深度分析（约4分钟）|
| `python run.py --build` | 仅用现有数据重新生成网页（秒级）|

报告输出：`output/report_YYYYMMDD.html`（每次新建，不覆盖旧文件）

## 云总对话指令

| 用户说 | 云总动作 |
|--------|---------|
| "拉数据" / "扫描" | `python run.py` → 报告链接 + 一句话结论 |
| "分析 XXX" | 先读今天已有数据，没有才用 MCP 单只拉取 |
| "查一下 XXX 行情" | 直接用 stock-api MCP 的 `get_stock`/`get_klines`，不跑脚本 |
| "看持仓" | 读最新 `portfolio/holdings_*.json` |
| "更新持仓" | 识别截图 → 写 holdings JSON + ledger.csv → rebuild |
| "改策略/改代码" | multiedit → `python run.py --build` 验证 |
