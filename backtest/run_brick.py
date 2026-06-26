"""
砖型图回测运行入口 (run_brick.py)
================================
用法:
    python -m backtest.run_brick                          # 全量回测
    python -m backtest.run_brick --limit 200              # 测试200只
    python -m backtest.run_brick --output my_result.json  # 指定输出路径
"""
import sys, time, json, logging
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backtest.brick_engine import BrickBacktestEngine
from backtest.brick_metrics import compute_metrics, format_text
from config import OUTPUT_DIR

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("run_brick")


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Z哥砖型图超短回测")
    parser.add_argument("--limit", type=int, default=0, help="限制测试股票数量（默认全量）")
    parser.add_argument("--output", type=str, default="", help="结果保存路径")
    args = parser.parse_args()

    t0 = time.time()

    # 初始化引擎
    eng = BrickBacktestEngine()
    if not eng.connect():
        log.error("无法连接通达信服务器")
        sys.exit(1)

    log.info("砖型图回测启动: 绿转强红 + 双线多头 → 信号日收盘买入 → 次日收盘卖出")

    # 运行回测
    results = eng.run(max_stocks=args.limit)

    if results is None or len(results) == 0:
        log.warning("未发现任何信号")
        eng.disconnect()
        return

    # 计算指标
    metrics = compute_metrics(results)
    print("\n" + format_text(metrics))

    # 保存
    output = args.output
    if not output:
        tag = "full" if args.limit == 0 else f"top{args.limit}"
        output = str(Path.cwd() / "output" / f"brick_backtest_{tag}.json")

    path = eng.save_results(results, output)

    # 同时保存指标
    metrics_path = Path(output).with_name(f"brick_metrics_{tag}.json")
    with open(metrics_path, "w", encoding="utf-8") as f:
        json.dump(metrics, f, ensure_ascii=False, indent=2)

    log.info(f"指标已保存: {metrics_path}")
    log.info(f"总耗时: {time.time() - t0:.0f}s")
    eng.disconnect()


if __name__ == "__main__":
    main()
