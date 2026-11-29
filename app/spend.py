"""Hard spend cap for every Claude call (agent, simulated retailer, judge).

Each response's token usage is priced conservatively and appended to a persistent ledger. Once
the cap is reached no further Claude request is sent, so the cloud bill cannot run past it.
Prices are list prices per million tokens; the safety multiplier covers regional / estimate error.
"""
import json
import threading
from datetime import datetime

from app import config

# USD per million tokens: (input, output, cache_write_5m, cache_read). Conservative (cache read = 0.1x input).
PRICES = {
    "opus": (4.00, 20.00, 5.00, 0.40),
    "sonnet": (2.00, 10.00, 2.50, 0.20),
    "haiku": (0.10, 0.50, 0.125, 0.01),
}


class BudgetExceeded(RuntimeError):
    pass


def _price(model: str) -> tuple[float, float, float, float]:
    m = model.lower()
    for key, p in PRICES.items():
        if key in m:
            return p
    return PRICES["opus"]          # unknown model: assume the most expensive tier


class SpendLedger:
    def __init__(self):
        self.path = config.OUTPUT_DIR / "spend_ledger.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.total = 0.0
        self.calls = 0
        self._mtime = None
        self._refresh()

    def _refresh(self):
        """Re-sum the shared ledger if another process (server / eval / CLI) has written to it."""
        if not self.path.exists():
            return
        mtime = self.path.stat().st_mtime_ns
        if mtime == self._mtime:
            return
        total, calls = 0.0, 0
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                total += json.loads(line)["usd"]
                calls += 1
        self.total, self.calls, self._mtime = total, calls, mtime

    @property
    def cap(self) -> float:
        return config.SPEND_CAP_USD

    @property
    def remaining(self) -> float:
        return max(self.cap - self.total, 0.0)

    def check(self, purpose: str = ""):
        """Call before every request. Refuses once the cap (minus a one-request reserve) is reached."""
        with self._lock:
            self._refresh()
        if self.total + config.SPEND_RESERVE_USD >= self.cap:
            raise BudgetExceeded(f"Spend cap reached: ${self.total:.2f} of ${self.cap:.2f} used "
                                 f"({purpose or 'request'} blocked). Raise SPEND_CAP_USD in .env to continue.")

    def record(self, model: str, usage, purpose: str) -> float:
        pin, pout, pcw, pcr = _price(model)
        inp = getattr(usage, "input_tokens", 0) or 0
        out = getattr(usage, "output_tokens", 0) or 0
        cw = getattr(usage, "cache_creation_input_tokens", 0) or 0
        cr = getattr(usage, "cache_read_input_tokens", 0) or 0
        usd = (inp * pin + out * pout + cw * pcw + cr * pcr) / 1e6 * config.PRICE_SAFETY_MULTIPLIER
        with self._lock:
            self._refresh()
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps({"t": datetime.now().isoformat(timespec="seconds"), "model": model,
                                    "purpose": purpose, "in": inp, "out": out, "cache_w": cw, "cache_r": cr,
                                    "usd": round(usd, 6), "total_usd": round(self.total + usd, 4)}) + "\n")
            self.total += usd
            self.calls += 1
            self._mtime = self.path.stat().st_mtime_ns
        return usd

    def status(self) -> dict:
        with self._lock:
            self._refresh()
        return {"spent_usd": round(self.total, 3), "cap_usd": self.cap, "remaining_usd": round(self.remaining, 3),
                "requests": self.calls, "provider": config.CLAUDE_PROVIDER}


ledger = SpendLedger()
