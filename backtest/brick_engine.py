"""
砖型图回测引擎 (brick_engine.py)
================================
策略逻辑：
  买入：绿转强红 + 双线多头 → 信号日收盘买入
  卖出：下一交易日收盘卖出（持仓1天）
"""
import sys, time, json, logging
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd
import numpy as np
from core.data_engine import Engine as DataEngine
from backtest.brick_signals import detect_brick_signals
from config import OUTPUT_DIR

log = logging.getLogger("BrickBacktest")


class BrickBacktestEngine:
    """砖型图回测引擎（持仓1天，次日收盘卖）"""

    def __init__(self):
        self.de = DataEngine(cache=True)
        self.results: list = []
        self._t0 = 0

    def connect(self) -> bool:
        return self.de.connect()

    def disconnect(self):
        self.de.disconnect()

    def run(self, max_stocks: int = 0) -> pd.DataFrame:
        """全市场回测主入口。max_stocks=0 表示全量。"""
        self._t0 = time.time()
        stocks = self.de.stock_list(gem=False, star=False)
        log.info(f"主板股票: {len(stocks)} 只")

        if max_stocks > 0:
            stocks = stocks[:max_stocks]

        all_trades = []

        for idx, (mkt, code, name) in enumerate(stocks):
            try:
                trades = self._process_stock(code, name)
                if trades and len(trades) > 0:
                    all_trades.extend(trades)
            except Exception as e:
                log.warning(f"  [{code}] 异常: {e}")
                continue

            if (idx + 1) % 200 == 0:
                elapsed = time.time() - self._t0
                log.info(f"  进度: {idx+1}/{len(stocks)}  耗时: {elapsed:.0f}s  交易累计: {len(all_trades)}")

        self.results = all_trades
        elapsed = time.time() - self._t0
        log.info(f"回测完成: {len(all_trades)} 笔交易, 耗时 {elapsed:.0f}s")

        if not all_trades:
            return pd.DataFrame()
        return pd.DataFrame(all_trades)

    def _process_stock(self, code: str, name: str):
        """处理单只股票：检测信号 → 买入 → 次日卖出"""
        df = self.de.klines(code, 300)
        if df is None or len(df) < 130:
            return None

        # 确保 date 列
        if "date" not in df.columns and "datetime" in df.columns:
            df["date"] = df["datetime"].apply(
                lambda x: x.strftime("%Y-%m-%d") if hasattr(x, "strftime") else str(x)
            )

        # 检测信号
        signals = detect_brick_signals(df)
        if signals is None or len(signals) == 0:
            return None

        trades = []
        for _, sig in signals.iterrows():
            sig_idx = sig["idx"]
            if sig_idx is None or sig_idx >= len(df) - 1:
                continue  # 没有下一日数据，跳过

            entry_price = float(df["close"].iloc[sig_idx])
            entry_date = str(df["date"].iloc[sig_idx])

            # 下一交易日卖出
            exit_price = float(df["close"].iloc[sig_idx + 1])
            exit_date = str(df["date"].iloc[sig_idx + 1])

            pnl_pct = round((exit_price / entry_price - 1) * 100, 2)

            if pnl_pct > 0.5:
                result = "win"
            elif pnl_pct < -0.5:
                result = "loss"
            else:
                result = "draw"

            trades.append({
                "code": code,
                "name": name,
                "entry_date": entry_date,
                "exit_date": exit_date,
                "entry_price": round(entry_price, 2),
                "exit_price": round(exit_price, 2),
                "pnl_pct": pnl_pct,
                "result": result,
                "strength": round(float(sig["strength"]), 4),
                "hold_days": 1,
            })

        return trades

    def save_results(self, results: pd.DataFrame, path: str = None) -> str:
        """保存结果为 JSON"""
        if path is None:
            dd = OUTPUT_DIR / time.strftime("%Y%m%d")
            dd.mkdir(parents=True, exist_ok=True)
            path = dd / "brick_backtest_results.json"

        out = results.copy()
        for col in out.select_dtypes(include=[np.floating]).columns:
            out[col] = out[col].round(2)

        out.to_json(path, orient="records", force_ascii=False, indent=2)
        log.info(f"结果已保存: {path} ({len(out)} 笔)")
        return path
