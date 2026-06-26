"""
回测核心引擎 (engine.py)
=======================
遍历主板块股票 → 检测历史 B1 信号 → 按Z哥出场规则模拟交易 → 记录结果。

出场规则（按优先级）:
  ① 价格止损: 收盘跌破买入前一日最低价
  ② S1止损:   放量大阴线（跌≥3% + 量≥5日均量×1.5）
  ③ 时间止损: 第4日收盘未脱离成本区（从未涨超2%）
  ④ 黄线止损: 收盘跌破黄线
  ⑤ 利润保护: 涨超5%后回撤至成本价
  ⑥ 自然到期: 满20交易日强制退出
"""
import sys, time, json, logging
from pathlib import Path
from datetime import datetime
from typing import List, Optional
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd
import numpy as np
from core.data_engine import Engine as DataEngine
from core.indicators import yellow_line
from backtest.signals import detect_b1_on_series, check_dual_30
from strategy.risk_guard import risk_scan
from core.oamv import get_oamv_df, compute_windows, is_in_window
from config import OUTPUT_DIR

log = logging.getLogger("Backtest")

MAX_HOLD_DAYS = 20


class BacktestEngine:
    """回测引擎"""

    def __init__(self, min_dims: int = 9, exclude_dims: List[int] = None):
        self.min_dims = min_dims
        self.exclude_dims = exclude_dims or []
        self.de = DataEngine(cache=True)
        self.results: List[dict] = []
        self._t0 = 0
        self._oamv_loaded = False
        self.oamv_windows: List[tuple] = []

    def connect(self) -> bool:
        return self.de.connect()

    def disconnect(self):
        self.de.disconnect()

    def _load_oamv_windows(self):
        """拉取OAMV数据并计算波段窗口"""
        try:
            df = get_oamv_df(self.de, 600)
            if df is not None:
                self.oamv_windows = compute_windows(df)
                self._oamv_loaded = True
                log.info(f"OAMV波段窗口: {len(self.oamv_windows)} 个")
                for s, e in self.oamv_windows:
                    log.info(f"  {s} → {e}")
            else:
                log.warning("OAMV数据获取失败，跳过窗口过滤")
        except Exception as e:
            log.warning(f"OAMV窗口计算异常: {e}")

    def run(self, max_stocks: int = 0) -> pd.DataFrame:
        """全市场回测主入口。max_stocks=0 表示全量。"""
        self._t0 = time.time()
        stocks = self.de.stock_list(gem=False, star=False)
        log.info(f"主板股票: {len(stocks)} 只")

        if max_stocks > 0:
            stocks = stocks[:max_stocks]

        # 加载OAMV波段窗口
        self._load_oamv_windows()

        all_signals = []

        for idx, (mkt, code, name) in enumerate(stocks):
            try:
                signals = self._process_stock(code, name)
                if signals is not None and len(signals) > 0:
                    all_signals.append(signals)
            except Exception as e:
                log.warning(f"  [{code}] 异常: {e}")
                continue

            if (idx + 1) % 200 == 0:
                elapsed = time.time() - self._t0
                log.info(f"  进度: {idx+1}/{len(stocks)}  耗时: {elapsed:.0f}s  信号累计: {sum(len(s) for s in all_signals)}")

        if not all_signals:
            log.warning("未发现任何 B1 信号")
            return pd.DataFrame()

        result = pd.concat(all_signals, ignore_index=True)
        self.results = result.to_dict("records")

        elapsed = time.time() - self._t0
        log.info(f"回测完成: {len(result)} 个信号, 耗时 {elapsed:.0f}s")
        return result

    def _process_stock(self, code: str, name: str) -> Optional[pd.DataFrame]:
        """处理单只股票：检测信号 → 找缩量小阳线确认 → 模拟交易"""
        df = self.de.klines(code, 300)
        if df is None or len(df) < 60:
            return None

        # 确保 date 列
        if "date" not in df.columns and "datetime" in df.columns:
            df["date"] = df["datetime"].apply(
                lambda x: x.strftime("%Y-%m-%d") if hasattr(x, "strftime") else str(x)
            )

        # 预计算黄线/白线序列（黄线止损 + 站稳白/黄线 都要用）
        yl_series = yellow_line(df["close"])
        from core.indicators import white_line
        wl_series = white_line(df["close"])

        # 检测信号（排除指定维度，如KDJ金叉）
        signals = detect_b1_on_series(df, min_dims=self.min_dims,
                                      exclude_dims=self.exclude_dims)
        if signals is None or len(signals) == 0:
            return None

        # 【双线铁律】强制过滤: 白线>黄线 AND 股价在黄线上方
        signals = signals[(signals["p2"] == True) & (signals["p3"] == True)].copy()
        if len(signals) == 0:
            return None

        records = []
        for _, sig in signals.iterrows():
            sig_idx = sig.name
            if sig_idx is None or sig_idx < 1 or sig_idx >= len(df) - 3:
                continue

            # ── 找确认K线: 信号后第一根缩量小阳线（含信号日本身） ──
            entry_idx = self._find_confirmation(df, sig_idx, wl_series, yl_series)
            if entry_idx is None:
                continue  # 没等到确认，跳过

            entry_price = float(df["close"].iloc[entry_idx])

            # OAMV波段窗口检查
            entry_date = str(df["date"].iloc[entry_idx])[:10]
            if self._oamv_loaded and not is_in_window(entry_date, self.oamv_windows):
                continue

            # 排雷检查: DANGER 不买
            risk = risk_scan(df.iloc[:entry_idx + 1])
            if risk["level"] == "DANGER":
                continue

            # 双30法则检查（基于确认日）
            dual_30 = check_dual_30(df, entry_idx)

            # ── 止损位: 买入前一天的最低价 ──
            stop_loss_price = float(df["low"].iloc[entry_idx - 1])

            # ── 逐日模拟 ──
            exit_reason = "持有中"
            exit_price = entry_price
            exit_idx = entry_idx
            max_runup = 0.0
            ever_profitable = False
            hit_tp_ever = False

            for offset in range(1, MAX_HOLD_DAYS + 1):
                cur_idx = entry_idx + offset
                if cur_idx >= len(df):
                    exit_reason = "数据不足"
                    exit_idx = cur_idx - 1
                    break

                c = float(df["close"].iloc[cur_idx])
                ret = (c / entry_price - 1) * 100
                max_runup = max(max_runup, ret)

                if ret >= 2.0:
                    ever_profitable = True
                if ret >= 5.0:
                    hit_tp_ever = True

                # ① 价格止损: 跌破买入前一日最低价
                if c < stop_loss_price:
                    exit_reason = "价格止损"
                    exit_price = c
                    exit_idx = cur_idx
                    break

                # ② S1卖出: 放量大阴线
                if self._is_s1(df, cur_idx):
                    exit_reason = "S1卖出"
                    exit_price = c
                    exit_idx = cur_idx
                    break

                # ③ 时间止损: 第4日收盘未脱离成本区
                if offset == 4 and not ever_profitable:
                    exit_reason = "时间止损"
                    exit_price = c
                    exit_idx = cur_idx
                    break

                # ④ 黄线止损
                yl_val = float(yl_series.iloc[cur_idx])
                if not np.isnan(yl_val) and c < yl_val:
                    exit_reason = "黄线止损"
                    exit_price = c
                    exit_idx = cur_idx
                    break

                # ⑤ 利润保护: 曾涨超5%后回撤至成本价
                if hit_tp_ever and c <= entry_price:
                    exit_reason = "利润保护"
                    exit_price = c
                    exit_idx = cur_idx
                    break

                # ⑥ 自然到期
                if offset == MAX_HOLD_DAYS:
                    exit_reason = "自然到期"
                    exit_price = c
                    exit_idx = cur_idx
                    break

            # ── 交易结果 ──
            pnl_pct = round((exit_price / entry_price - 1) * 100, 2)
            days_held = exit_idx - entry_idx

            if pnl_pct > 0.5:
                result = "win"
            elif pnl_pct < -0.5:
                result = "loss"
            else:
                result = "draw"

            record = {
                "code": code,
                "name": name,
                "signal_date": str(df["date"].iloc[sig_idx]),
                "entry_date": str(df["date"].iloc[entry_idx]),
                "dims": sig["dims"],
                "signal": sig["signal"],
                "j_val": sig["j_val"],
                "entry_price": round(entry_price, 2),
                "stop_loss_price": round(stop_loss_price, 2),
                "exit_price": round(exit_price, 2),
                "exit_reason": exit_reason,
                "pnl_pct": pnl_pct,
                "result": result,
                "days_held": days_held,
                "max_runup": round(max_runup, 2),
                "wave_pct": dual_30["wave_pct"],
                "wave_pass": dual_30["wave_pass"],
                "wait_days": entry_idx - sig_idx,  # 信号到确认等待天数
            }
            for d in range(1, 13):
                record[f"p{d}"] = sig.get(f"p{d}", False)

            records.append(record)

        if not records:
            return None
        return pd.DataFrame(records)

    @staticmethod
    def _find_confirmation(df: pd.DataFrame, sig_idx: int,
                           wl_series: pd.Series, yl_series: pd.Series,
                           max_wait: int = 5) -> Optional[int]:
        """
        信号出现后找第一根确认K线：缩量小阳线，站稳黄线或白线。

        条件:
          1. 阳线收盘（close >= open）
          2. 涨幅 < 2.5%
          3. 缩量（量 < 前一日）
          4. 站稳黄线 或 站稳白线
        """
        for offset in range(0, max_wait + 1):
            idx = sig_idx + offset
            if idx >= len(df) - 1:
                break

            c = float(df["close"].iloc[idx])
            o = float(df["open"].iloc[idx])
            v = float(df["volume"].iloc[idx])

            # ① 阳线
            if c < o:
                continue

            # ② 涨幅 < 2.5%
            gain = (c / o - 1) * 100
            if gain >= 2.5:
                continue

            # ③ 缩量（量 < 前一日）
            if idx > 0:
                prev_v = float(df["volume"].iloc[idx - 1])
                if v >= prev_v:
                    continue

            # ④【双线铁律】白线>黄线 AND 股价在黄线上方
            wl_val = float(wl_series.iloc[idx])
            yl_val = float(yl_series.iloc[idx])
            if np.isnan(wl_val) or np.isnan(yl_val):
                continue
            if not (wl_val > yl_val and c >= yl_val):
                continue

            return idx

        return None

    @staticmethod
    def _is_s1(df: pd.DataFrame, idx: int) -> bool:
        """判断是否为S1（放量大阴线）"""
        if idx < 1 or idx >= len(df):
            return False

        c = float(df["close"].iloc[idx])
        o = float(df["open"].iloc[idx])
        v = float(df["volume"].iloc[idx])

        if c >= o:  # 阳线不算S1
            return False

        # 跌幅 ≥ 3%
        prev_c = float(df["close"].iloc[idx - 1])
        drop_pct = (c / prev_c - 1) * 100
        if drop_pct > -3.0:
            return False

        # 量 ≥ 近5日均量 × 1.5
        vol_ma5 = float(df["volume"].iloc[max(0, idx - 4):idx + 1].mean())
        if v < vol_ma5 * 1.5:
            return False

        return True

    def save_results(self, results: pd.DataFrame, path: str = None) -> str:
        """保存回测结果为 JSON"""
        if path is None:
            dd = OUTPUT_DIR / datetime.now().strftime("%Y%m%d")
            dd.mkdir(parents=True, exist_ok=True)
            path = dd / "backtest_results.json"

        out = results.copy()
        for col in out.select_dtypes(include=[np.floating]).columns:
            out[col] = out[col].round(2)

        out.to_json(path, orient="records", force_ascii=False, indent=2)
        log.info(f"结果已保存: {path} ({len(out)} 条)")
        return path
