"""
通达信本地板块数据读取器 (block_reader.py)
==========================================
从通达信安装目录读取完整的板块→个股映射，替代 config.py 中的手写 SECTOR_MAP。

数据来源（已实测，E:/zjfprivate/TDX）：
  incon.dat        → T行业代码 → 行业中文名
  T0002/hq_cache/tdxhy.cfg  → 股票代码 → T行业代码 + X申万代码
  T0002/hq_cache/tdxzs.cfg  → 板块名称 | 880xxx | ... | T行业代码
  T0002/hq_cache/spblock.dat → 宽基板块 → 股票代码列表

对外接口：
  BlockReader(tdx_path)         ← 初始化，传入通达信安装目录
  reader.get_industry(code)     ← 返回 {t_name, x_code, tdx_industry}
  reader.get_blocks(code)       ← 返回该股所属的所有板块名称列表
  reader.code_to_blocks         ← {code: [板块名, ...]}  全量映射
  reader.save_cache(path)       ← 序列化为JSON缓存
  reader.load_cache(path)       ← 从JSON缓存恢复（避免每次重新解析）
"""

import re
import json
import logging
from pathlib import Path
from typing import Dict, List, Optional

log = logging.getLogger("BlockReader")


class BlockReader:
    """通达信本地板块数据读取器"""

    def __init__(self, tdx_path: str = r"E:\zjfprivate\TDX"):
        self.tdx = Path(tdx_path)
        self.hq  = self.tdx / "T0002" / "hq_cache"

        # 核心映射表
        self.t_name:   Dict[str, str]       = {}   # T代码 → 行业名
        self.zs_map:   Dict[str, str]       = {}   # 880xxx → 板块名
        self.t_to_880: Dict[str, List[str]] = {}   # T代码 → [880xxx,...]
        self.hy_map:   Dict[str, dict]      = {}   # 股票代码 → {t, x}
        self.code_to_blocks: Dict[str, List[str]] = {}  # 股票代码 → [板块名,...]

        self._loaded = False

    # ────────────────────────────── 解析 ──────────────────────────────

    def _parse_incon(self):
        """incon.dat: T代码|行业名"""
        path = self.tdx / "incon.dat"
        if not path.exists():
            log.warning("incon.dat 不存在")
            return
        text = path.read_bytes().decode("gbk", errors="replace")
        for line in text.splitlines():
            parts = line.strip().split("|")
            if len(parts) >= 2 and parts[0].startswith("T"):
                self.t_name[parts[0].strip()] = parts[1].strip()
        log.info(f"incon.dat: {len(self.t_name)} 条T行业代码")

    def _parse_tdxzs(self):
        """tdxzs.cfg / tdxzs3.cfg: 板块名|880xxx|...|T代码"""
        for fname in ("tdxzs.cfg", "tdxzs3.cfg"):
            path = self.hq / fname
            if not path.exists():
                continue
            text = path.read_bytes().decode("gbk", errors="replace")
            for line in text.splitlines():
                parts = line.strip().split("|")
                if len(parts) < 2:
                    continue
                name = parts[0].strip()
                code = parts[1].strip()
                if not re.match(r"^\d{6}$", code) or not name:
                    continue
                self.zs_map[code] = name
                # 最后一列可能是T代码
                t_code = parts[-1].strip() if parts[-1].startswith("T") else ""
                if t_code:
                    self.t_to_880.setdefault(t_code, []).append(code)
        log.info(f"tdxzs: {len(self.zs_map)} 个880指数, {len(self.t_to_880)} 个T→880映射")

    def _parse_tdxhy(self):
        """tdxhy.cfg: 市场|股票代码|T行业代码|||X申万代码"""
        path = self.hq / "tdxhy.cfg"
        if not path.exists():
            log.warning("tdxhy.cfg 不存在")
            return
        text = path.read_bytes().decode("gbk", errors="replace")
        for line in text.splitlines():
            parts = line.strip().split("|")
            if len(parts) < 3:
                continue
            code   = parts[1].strip()
            t_code = parts[2].strip()
            x_code = parts[5].strip() if len(parts) > 5 else ""
            if re.match(r"^\d{6}$", code):
                self.hy_map[code] = {"t": t_code, "x": x_code}
        log.info(f"tdxhy.cfg: {len(self.hy_map)} 只股票行业数据")

    def _build_code_to_blocks(self):
        """
        构建 code → [板块名, ...] 映射：
        每只股票先找到 T 代码，再通过 t_to_880 找到对应的所有 880 板块，
        再用 zs_map 把 880 代码翻译成中文板块名。
        """
        mapped = 0
        for code, hy in self.hy_map.items():
            t = hy.get("t", "")
            names = []
            # 通过 T代码 → 880板块 → 板块名
            for zs in self.t_to_880.get(t, []):
                bname = self.zs_map.get(zs, "")
                if bname:
                    names.append(bname)
            # 直接用 T代码对应的行业名（兜底）
            t_industry = self.t_name.get(t, "")
            if t_industry and t_industry not in names:
                names.insert(0, t_industry)
            if names:
                self.code_to_blocks[code] = list(dict.fromkeys(names))  # 去重保序
                mapped += 1
        log.info(f"code_to_blocks: {mapped} 只股票完成板块映射")

    def load(self):
        """完整加载所有本地数据"""
        if self._loaded:
            return
        self._parse_incon()
        self._parse_tdxzs()
        self._parse_tdxhy()
        self._build_code_to_blocks()
        self._loaded = True

    # ────────────────────────────── 查询 ──────────────────────────────

    def get_industry(self, code: str) -> dict:
        """
        返回股票的行业信息：
          t_code    → 通达信T行业代码
          t_name    → 行业中文名（如"通信设备"）
          x_code    → 申万二级代码（如 X410102）
        """
        if not self._loaded:
            self.load()
        hy = self.hy_map.get(code, {})
        t  = hy.get("t", "")
        return {
            "t_code": t,
            "t_name": self.t_name.get(t, "综合"),
            "x_code": hy.get("x", ""),
        }

    def get_blocks(self, code: str) -> List[str]:
        """返回股票所属的板块名称列表（优先行业名，其后是880板块名）"""
        if not self._loaded:
            self.load()
        return self.code_to_blocks.get(code, [])

    def get_primary_industry(self, code: str) -> str:
        """返回最主要的行业名（T行业代码对应的名称，即第一条）"""
        info = self.get_industry(code)
        return info["t_name"]

    # ────────────────────────────── 缓存 ──────────────────────────────

    def save_cache(self, path: str):
        """保存解析结果到JSON，下次快速加载"""
        cache = {
            "t_name":        self.t_name,
            "zs_map":        self.zs_map,
            "t_to_880":      self.t_to_880,
            "hy_map":        self.hy_map,
            "code_to_blocks": self.code_to_blocks,
        }
        Path(path).write_text(
            json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        log.info(f"缓存已保存: {path}")

    def load_cache(self, path: str) -> bool:
        """从JSON缓存恢复，成功返回True"""
        p = Path(path)
        if not p.exists():
            return False
        try:
            cache = json.loads(p.read_text(encoding="utf-8"))
            self.t_name        = cache["t_name"]
            self.zs_map        = cache["zs_map"]
            self.t_to_880      = cache["t_to_880"]
            self.hy_map        = cache["hy_map"]
            self.code_to_blocks = cache["code_to_blocks"]
            self._loaded = True
            log.info(f"从缓存恢复: {len(self.code_to_blocks)} 只股票")
            return True
        except Exception as e:
            log.warning(f"缓存加载失败: {e}")
            return False


# ────────────────────────── 全局单例 ──────────────────────────

_reader: Optional[BlockReader] = None
_CACHE_PATH = Path(__file__).resolve().parent.parent / ".cache" / "block_cache.json"


def get_block_reader(tdx_path: str = r"E:\zjfprivate\TDX") -> BlockReader:
    """获取全局单例 BlockReader（自动缓存）"""
    global _reader
    if _reader is not None:
        return _reader
    _reader = BlockReader(tdx_path)
    if not _reader.load_cache(str(_CACHE_PATH)):
        _reader.load()
        _CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        _reader.save_cache(str(_CACHE_PATH))
    return _reader


# ────────────────────────── 自测 ──────────────────────────────

if __name__ == "__main__":
    import sys
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

    reader = BlockReader()
    reader.load()

    test = {
        "002415": "海康威视", "600519": "贵州茅台", "300750": "宁德时代",
        "688981": "中芯国际", "300502": "新易盛",   "300394": "天孚通信",
        "600487": "亨通光电", "601872": "招商轮船", "300124": "汇川技术",
        "600276": "恒瑞医药", "002594": "比亚迪",   "600036": "招商银行",
        "600428": "中远海特", "600498": "烽火通信", "688012": "中微公司",
    }

    print("\n=== 板块识别验证 ===")
    for code, name in test.items():
        ind   = reader.get_industry(code)
        blocks = reader.get_blocks(code)
        print(f"  {code} {name:8s} | {ind['t_name']:12s} | {ind['x_code']:10s} | {blocks[:4]}")

    # 保存缓存
    reader.save_cache(str(_CACHE_PATH))
    print(f"\n缓存已保存 → {_CACHE_PATH}")
