"""
通达信数据引擎 (TDX Data Engine)
=================================
职责：从通达信服务器获取行情数据，提供干净的DataFrame。
特性：多服务器自动切换 · 断线重连 · 日K缓存 · 请求限速

    from core.data_engine import Engine
    eng = Engine()
    eng.connect()
    df = eng.klines("002756", 300)       # 日K线
    q  = eng.quote("002756")             # 实时报价
    fi = eng.finance("002756")           # 财务快照
    eng.disconnect()
"""
import time, logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, List, Tuple, Dict, Any

import pandas as pd
from pytdx.hq import TdxHq_API

import sys; sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import TDX_SERVERS, CACHE_DIR, SCAN_BATCH_DELAY

log = logging.getLogger("TDX")

# ────────────────────── helpers ──────────────────────

def _market(code: str) -> int:
    """股票代码 → 市场 (0=深, 1=沪)"""
    return 1 if code[0] in "56789" else 0

def _norm(code: str) -> str:
    """规范化代码: 去掉SH/SZ/.前缀"""
    c = code.strip().upper()
    for p in ("SH", "SZ"):
        if c.startswith(p): c = c[2:]
    return c.replace(".", "")

def _is_index(code: str) -> bool:
    return code.startswith(("999", "399", "880"))


# ────────────────────── Engine ──────────────────────

class Engine:
    """通达信行情数据引擎"""

    def __init__(self, cache: bool = True):
        self.api = TdxHq_API()
        self.connected = False
        self.server = None
        self._cache = cache
        self._stock_list = None
        self._fin_cache: Dict[str, dict] = {}

    # ── 连接 ──

    def connect(self) -> bool:
        for h, p in TDX_SERVERS:
            try:
                if self.api.connect(h, p):
                    self.connected, self.server = True, (h, p)
                    log.info(f"✅ TDX {h}:{p}")
                    return True
            except Exception:
                continue
        log.error("❌ 所有TDX服务器连接失败")
        return False

    def reconnect(self) -> bool:
        try: self.api.disconnect()
        except: pass
        self.api = TdxHq_API()
        return self.connect()

    def disconnect(self):
        try: self.api.disconnect()
        except: pass
        self.connected = False

    def _ensure(self):
        if not self.connected and not self.connect():
            raise ConnectionError("TDX不可用")

    def _call(self, fn, *a, retries=2, **kw):
        for i in range(retries + 1):
            try:
                self._ensure()
                return fn(*a, **kw)
            except Exception as e:
                if i < retries:
                    self.reconnect(); time.sleep(0.3)
                else:
                    raise

    # ── 缓存 ──

    def _ck(self, tag: str, code: str, n: int) -> Path:
        return CACHE_DIR / f"{tag}_{code}_{n}_{datetime.now():%Y%m%d}.pkl"

    def _cget(self, p: Path):
        if self._cache and p.exists():
            try: return pd.read_pickle(p)
            except: p.unlink(missing_ok=True)
        return None

    def _cset(self, p: Path, df: pd.DataFrame):
        if self._cache and df is not None and len(df):
            try: df.to_pickle(p)
            except: pass

    def clear_cache(self, days_old: int = 0):
        cut = datetime.now() - timedelta(days=days_old)
        for f in CACHE_DIR.glob("*.pkl"):
            if days_old == 0 or datetime.fromtimestamp(f.stat().st_mtime) < cut:
                f.unlink(missing_ok=True)

    # ── 股票列表 ──

    def stock_list(self, gem=False, star=False) -> List[Tuple[int, str, str]]:
        """全市场股票 → [(market, code, name), ...]"""
        if self._stock_list is not None:
            return self._stock_list
        out = []
        for mkt in (0, 1):
            cnt = self._call(self.api.get_security_count, mkt) or 0
            for s in range(0, cnt, 1000):
                batch = self._call(self.api.get_security_list, mkt, s) or []
                for it in batch:
                    c, n = it["code"], it.get("name", "")
                    if "ST" in n.upper():
                        continue
                    if mkt == 0:
                        if c.startswith("00"): out.append((0, c, n))
                        elif c.startswith("30") and gem: out.append((0, c, n))
                    elif mkt == 1:
                        if c.startswith("60"): out.append((1, c, n))
                        elif c.startswith("68") and star: out.append((1, c, n))
                time.sleep(0.01)
        self._stock_list = out
        log.info(f"📋 股票列表: {len(out)} 只")
        return out

    # ── K线 ──

    def klines(self, code: str, n: int = 300, use_cache=True) -> Optional[pd.DataFrame]:
        """日K线 → DataFrame[date,open,high,low,close,volume,amount]"""
        code = _norm(code)
        if use_cache:
            ck = self._ck("k", code, n)
            hit = self._cget(ck)
            if hit is not None: return hit

        mkt = _market(code)
        raw, rem, start = [], n, 0
        while rem > 0:
            bs = min(rem, 800)
            fn = self.api.get_index_bars if _is_index(code) else self.api.get_security_bars
            d = self._call(fn, 9, mkt, code, start, bs)
            if not d: break
            raw = d + raw
            start += bs; rem -= bs; time.sleep(0.02)
        if not raw: return None

        df = pd.DataFrame(raw)
        rn = {}
        if "vol" in df.columns: rn["vol"] = "volume"
        if "datetime" in df.columns: rn["datetime"] = "date"
        df.rename(columns=rn, inplace=True)
        for c in ("open", "high", "low", "close", "volume", "amount"):
            if c in df.columns: df[c] = pd.to_numeric(df[c], errors="coerce")
        if "date" in df.columns:
            df["date"] = pd.to_datetime(df["date"].astype(str).str[:10])
        df.reset_index(drop=True, inplace=True)

        if use_cache: self._cset(ck, df)
        return df

    def weekly_klines(self, code: str, n: int = 120) -> Optional[pd.DataFrame]:
        """周K线 → DataFrame[date,open,high,low,close,volume,amount]"""
        code = _norm(code)
        mkt = _market(code)
        raw, rem, start = [], n, 0
        while rem > 0:
            bs = min(rem, 800)
            fn = self.api.get_index_bars if _is_index(code) else self.api.get_security_bars
            d = self._call(fn, 5, mkt, code, start, bs)   # 5=周线
            if not d: break
            raw = d + raw
            start += bs; rem -= bs; time.sleep(0.02)
        if not raw: return None
        df = pd.DataFrame(raw)
        rn = {}
        if "vol" in df.columns: rn["vol"] = "volume"
        if "datetime" in df.columns: rn["datetime"] = "date"
        df.rename(columns=rn, inplace=True)
        for c in ("open", "high", "low", "close", "volume", "amount"):
            if c in df.columns: df[c] = pd.to_numeric(df[c], errors="coerce")
        if "date" in df.columns:
            df["date"] = pd.to_datetime(df["date"].astype(str).str[:10])
        df.reset_index(drop=True, inplace=True)
        return df

    def index_klines(self, code="999999", n=120) -> Optional[pd.DataFrame]:
        """指数K线"""
        mkt = 1 if code.startswith(("999", "880")) else 0
        raw, rem, start = [], n, 0
        while rem > 0:
            bs = min(rem, 800)
            d = self._call(self.api.get_index_bars, 9, mkt, code, start, bs)
            if not d: break
            raw = d + raw
            start += bs; rem -= bs
        if not raw: return None
        df = pd.DataFrame(raw)
        for c in ("open", "high", "low", "close"):
            df[c] = pd.to_numeric(df[c], errors="coerce")
        for c in ("amount", "vol"):
            if c in df.columns:
                df[c] = pd.to_numeric(df[c], errors="coerce")
        if "vol" in df.columns:
            df.rename(columns={"vol": "volume"}, inplace=True)
        return df

    # ── 实时报价 ──

    def quote(self, code: str) -> Optional[dict]:
        """单股实时报价"""
        code = _norm(code)
        d = self._call(self.api.get_security_quotes, [(_market(code), code)])
        return dict(d[0]) if d else None

    def quotes(self, codes: List[str]) -> Optional[pd.DataFrame]:
        """批量报价 (≤80只/次)"""
        pairs = [(_market(_norm(c)), _norm(c)) for c in codes]
        out = []
        for i in range(0, len(pairs), 80):
            d = self._call(self.api.get_security_quotes, pairs[i:i+80])
            if d: out.extend(d)
            time.sleep(0.05)
        return pd.DataFrame(out) if out else None

    # ── 财务 ──

    def finance(self, code: str) -> Optional[dict]:
        """财务快照(总股本/流通股/EPS/BVPS等)"""
        code = _norm(code)
        if code in self._fin_cache: return self._fin_cache[code]
        d = self._call(self.api.get_finance_info, _market(code), code)
        if d: self._fin_cache[code] = d
        return d

    def market_cap(self, code: str, price: float = None) -> Optional[float]:
        """总市值(亿元)"""
        fi = self.finance(code)
        if not fi or fi.get("zongguben", 0) <= 0: return None
        if price is None:
            df = self.klines(code, 5)
            if df is None or not len(df): return None
            price = float(df["close"].iloc[-1])
        return round(fi["zongguben"] * price / 1e8, 2)

    # ── 分时 ──

    def minute_bars(self, code: str, ktype=7, n=240) -> Optional[pd.DataFrame]:
        """分钟K线 (ktype: 0=5m 1=15m 2=30m 3=60m 7=1m)"""
        code = _norm(code)
        d = self._call(self.api.get_security_bars, ktype, _market(code), code, 0, n)
        if not d: return None
        df = pd.DataFrame(d)
        for c in ("open", "high", "low", "close"):
            if c in df.columns: df[c] = pd.to_numeric(df[c], errors="coerce")
        if "vol" in df.columns:
            df["volume"] = pd.to_numeric(df["vol"], errors="coerce")
        return df


# ────────────────── 单例快捷方式 ──────────────────

_g: Optional[Engine] = None
def get_engine() -> Engine:
    global _g
    if _g is None or not _g.connected:
        _g = Engine(); _g.connect()
    return _g


# ────────────────── 自测 ──────────────────

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    eng = Engine()
    if not eng.connect():
        print("❌ 连接失败"); exit(1)

    # 上证指数
    sh = eng.index_klines("999999", 10)
    print(f"\n上证: {sh['close'].iloc[-1]:.2f}  {len(sh)}根K线" if sh is not None else "上证: 失败")

    # 个股
    for tc in ["002756", "600519", "000001"]:
        df = eng.klines(tc, 10)
        if df is not None:
            print(f"{tc}: {df['close'].iloc[-1]:.2f}  {len(df)}根")
        else:
            print(f"{tc}: 失败")

    # 财务
    fi = eng.finance("002756")
    if fi:
        print(f"\n002756 总股本: {fi.get('zongguben',0)/1e8:.2f}亿股")

    # 市值
    mv = eng.market_cap("002756")
    print(f"002756 市值: {mv}亿" if mv else "市值: 失败")

    # 股票列表
    sl = eng.stock_list()
    print(f"\n主板: {len(sl)} 只  前3: {sl[:3]}")

    eng.disconnect()
    print("\n✅ 数据引擎自测完成")
