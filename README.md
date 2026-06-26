# ZettaQuant — Z哥交易体系量化框架

> 基于 zettaranc(Z哥) 交易体系的完整量化实现。  
> 通达信实时数据 → 指标计算 → 策略信号 → 全市场扫描。

---

## 📁 项目结构

```
D:\Agent\FinanceAgent\
│
├── config.py              # 全局配置（所有参数/阈值/服务器，只改这一个文件）
│
├── core/                  # 核心层（数据+指标）
│   ├── data_engine.py     #   TDX数据引擎（多服务器/重连/缓存/K线/报价/财务）
│   └── indicators.py      #   全部指标（双线/KDJ/MACD/砖型图/深V/0AMV）
│
├── strategy/              # 策略层
│   ├── b1_swing.py        #   B1波段策略（少妇战法12维模型）
│   ├── brick_ultra.py     #   砖型图超短策略（瑜伽裤战法）
│   └── risk_guard.py      #   排雷模块（7项红旗检测）
│
├── analyzer.py            # 入口1: 单股深度分析  → python analyzer.py 002756
├── scanner.py             # 入口2: 全市场扫描    → python scanner.py
├── test_all.py            # 端到端测试脚本
│
├── output/                # 扫描/分析结果输出(JSON)
├── docs/                  # 知识库文档
├── _archive/              # Z哥原版笔记 + 旧代码归档
│   ├── 00-12号策略文档
│   └── old_code/          # 重构前的旧代码
└── .cache/                # K线磁盘缓存（自动管理）
```

---

## 🚀 快速开始

### 1. 环境准备
```bash
pip install pytdx pandas numpy
```

### 2. 单股分析
```bash
cd D:\Agent\FinanceAgent
python analyzer.py 002756              # 永兴材料
python analyzer.py 600519 002594       # 茅台 + 比亚迪(多股)
```
输出：双线状态、KDJ、MACD、B1-12维、砖型图、深V、排雷、综合评分、操作建议。

### 3. 全市场扫描
```bash
python scanner.py                      # 默认：主板 ≥200亿
python scanner.py --gem                # 含创业板
python scanner.py --min-mv 100         # 市值≥100亿
python scanner.py --top 20             # 输出TOP20
```
流程：0AMV择时 → 快速预筛 → B1波段精扫 → 砖型图超短精扫 → 评分排序。

### 4. 测试
```bash
python test_all.py                     # 端到端全部测试
```

---

## 📊 数据引擎能力 (`core/data_engine.py`)

| 功能 | API | 说明 |
|------|-----|------|
| 日K线 | `eng.klines("002756", 300)` | 自动缓存，300根含足够MA114数据 |
| 指数K线 | `eng.index_klines("999999")` | 上证/深成指/创业板指 |
| 实时报价 | `eng.quote("002756")` | 盘中实时，含五档买卖 |
| 批量报价 | `eng.quotes(["002756","600519"])` | ≤80只/次自动分批 |
| 财务数据 | `eng.finance("002756")` | 总股本/流通股/EPS/BVPS |
| 市值 | `eng.market_cap("002756")` | 自动算，单位亿元 |
| 分钟K线 | `eng.minute_bars("002756")` | 1/5/15/30/60分钟 |
| 股票列表 | `eng.stock_list(gem=True)` | 全市场，可选含创业板/科创板 |

**特性**: 10个备用服务器自动切换 · 断线自动重连 · 日K磁盘缓存 · 请求限速防封

---

## 🧮 指标体系 (`core/indicators.py`)

| 指标 | 函数 | Z哥原版公式 |
|------|------|-------------|
| 白线 | `white_line(c)` | EMA(EMA(C,10),10) |
| 黄线 | `yellow_line(c)` | (MA14+MA28+MA57+MA114)/4 |
| KDJ | `calc_kdj(h,l,c)` | 通达信标准(9,3,3) |
| MACD | `calc_macd(c)` | (12,26,9) |
| 砖型图 | `calc_brick(h,l,c)` | VAR1A-VAR6A原版 |
| 深V | `deep_v_signal(h,l,c)` | 四线归零/白穿红线等 |
| 0AMV | `oamv_status(amt,c)` | SMA(10,1) + 双均线择时 |
| 通达信SMA | `sma_tdx(s,n,m)` | (M*X+(N-M)*Y')/N |

---

## ⚔️ 策略体系

### B1波段 (`strategy/b1_swing.py`) — 少妇战法
12维过滤模型，全部通过=买入信号：
1. 趋势起点(金叉≤30天) 2. 双线多头 3. 价在黄线上 4. KDJ金叉
5. 肌肉特征(倍量阳) 6. 能量守恒 7. 抛压监控 8. 量王阳线
9. 换手合理 10. 阳线收盘 11. 冰点确认 12. J值超卖(<16)

### 砖型图超短 (`strategy/brick_ultra.py`) — 瑜伽裤战法
六要素：绿转红 + 强红(>2/3) + 黄线上方 + 尾盘买 + 止损=最低价 + 5%保护

### 排雷 (`strategy/risk_guard.py`)
7项红旗：S1放量大阴 · 长上影 · 阴量超阳量 · 连续4阴 · 破白线 · 60日暴涨 · 量价背离
→ SAFE(0) / CAUTION(1-2) / DANGER(≥3)

---

## ⚙️ 配置 (`config.py`)

所有参数集中管理，包括：
- TDX服务器列表（10个）
- 双线/KDJ/砖型图/深V/0AMV参数
- B1选股阈值（J<16, 维度≥8）
- 排雷阈值
- 扫描参数（K线天数、市值门槛、延迟）

修改任何策略参数 → **只改 config.py 一个文件**。

---

## 🏛️ 设计原则

1. **零重复** — SMA/白线/黄线等只在 indicators.py 实现一次
2. **三层架构** — 数据层(core/) → 策略层(strategy/) → 应用层(analyzer/scanner)
3. **纯函数** — 指标函数无副作用，输入Series输出Series/dict
4. **真实数据** — 通达信协议直连，非模拟数据
5. **结果可追溯** — JSON输出含完整指标快照
