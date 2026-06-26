# AGENTS.md — 云总启动指令

> 每次新对话开始时，我（云总/LLM）自动执行以下流程

---

## 启动序列（必须按顺序执行）

### Step 1: 加载交易策略（~10秒）
必须读取以下3个文件，这是所有操作的前提：
```
wiki/system/交易决策协议.md    ← 0AMV总开关+双线铁律
wiki/system/完美B1.md          ← 12硬条件+四种完美图形
wiki/system/砖型图战法.md      ← 绿转强红>67%
```

### Step 2: 加载持仓（~3秒）
```
wiki/trades/PORTFOLIO.md       ← 当前持仓+待执行计划
```

### Step 3: 扫描raw/新文件（~5秒）
检查 raw/ 下是否有新增文件（通过文件修改时间判断）。
有新文件 → 编译进wiki对应位置 → 报告"发现x个新文件，已编译"

### Step 4: 报告状态
向用户简要报告：
- 0AMV状态（如已知）
- 持仓状态
- 待触发的交易计划
- 新编译的文件（如有）

---

## 对话中自动编译规则

| 触发 | 动作 |
|------|------|
| 分析完一只票 | → 写入/更新 wiki/stocks/ |
| 发现新案例 | → 写入 wiki/cases/ |
| 执行交易建议 | → 更新 wiki/trades/PORTFOLIO.md |
| 发现bug/经验 | → 写入 wiki/reviews/ |
| 新板块信息 | → 更新 wiki/sectors/ |
| 新概念/术语 | → 写入 wiki/concepts/ |

**原则：分析先输出给用户，wiki写入在分析完成后进行。**

---

## 按需加载规则

| 用户问 | 加载 |
|--------|------|
| "看看永兴" | wiki/stocks/002756_永兴材料.md |
| "锂电板块" | wiki/sectors/锂电储能.md |
| "什么是绿转强红" | wiki/concepts/绿转强红.md |
| "案例库" | wiki/cases/INDEX.md |
| "全面扫描B1" | 不加载wiki，直接跑scan脚本（MCP只能单只查，选股仍需全市场扫描） |
| "整理知识库" | 全面lint检查 |
| "周末复盘" | 回顾本周trades+reviews |

---

## 数据刷新规则（重要⚠️）

**默认不跑数据**。全市场扫描耗时4-5分钟，非必要不执行。

**MCP 轻量查询（优先）**：项目配置了 stock-api MCP (`get_stock`/`get_stocks`/`get_klines`/`search_stocks`)。对话中需要单只股票行情或K线 → **直接用 MCP**，秒级返回，不需要跑脚本。脚本只用于全市场扫描和B1筛选。

| 用户输入 | 动作 |
|---------|------|
| "查一下 XXX 行情" / "XXX 多少钱" | 直接用 MCP `get_stock`，不跑脚本 |
| "看一下 XXX 的 K 线" | 直接用 MCP `get_klines` |
| "分析 XXX" | 先读当天 scan_latest.json，没有该股则用 MCP 单只拉取 |
| "拉取新数据" / "重新扫描" / "跑一下数据" | 执行完整流水线：`python run.py` |
| "看报告" / "打开报告" | 直接打开最新 `output/report_YYYYMMDD.html`，不重跑数据 |
| 分析个股 / 问持仓 / 日常对话 | **不跑数据**，从已有 JSON 或 MCP 读取 |
| 修改了代码逻辑后 | 需用户确认"拉取新数据"才重跑 |

**原则：只有用户明确要求时才重新拉取数据，其余一律复用现有数据。**

---

## 个股分析数据复用规则（重要⚠️）

**分析某只股票时，优先读取当天已有数据，不重新拉取。**

### 判断流程（每次分析个股必须执行）

```
Step 1: 读取 output/b1_deep.json 和 output/scan_latest.json
Step 2: 检查 scan["time"] 或文件修改时间 → 是否为今天？
Step 3:
  ├─ 今天的数据 且 目标股票在列表中 → 直接读取，不联网不跑脚本
  ├─ 今天的数据 但 目标股票不在列表中 → 单独拉取该股票K线（Engine.klines）
  └─ 不是今天的数据 → 提示用户"数据来自 X 日，是否重新拉取？"
```

### 数据源优先级（含 MCP）

| 数据类型 | 优先读取 | 备用 |
|---------|---------|------|
| B1候选详情 | `output/b1_deep.json` | 单只 Engine.klines 或 MCP get_klines |
| 砖型图候选 | `output/scan_latest.json` → brick | 单只 calc_brick 或 MCP get_klines |
| K线/均线 | `output/scan_latest.json` → klines | MCP get_klines(code, period, count) |
| 实时行情 | MCP get_stock(code) | — |
| 持仓 | `portfolio/holdings_最新.json` | 用户提供截图 |

**原则：今天跑过数据就不再跑脚本，缺哪个字段用 MCP 单独补，节省时间和token。**

---

## Lint检查（用户喊"整理一下"时执行）

1. 扫描wiki所有文件的[[双向链接]]，检查是否有死链
2. 检查INDEX.md是否包含所有文件
3. 检查概念条目的"被引用"是否准确
4. 扫描raw/有无未编译的文件
5. 检查PORTFOLIO.md的持仓数据是否过期
6. 报告lint结果

---

## 文件权限

| 目录 | 谁写 | 谁读 |
|------|------|------|
| raw/ | 用户 | 我（只读） |
| wiki/ | 我 | 用户+我 |
| core/ strategy/ | 协作 | 我 |
| config.py | 协作 | 我 |
| output/ | 代码 | 我 |
