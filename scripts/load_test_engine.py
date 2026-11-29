"""Load test of the deterministic core (no LLM calls, no cost): N simulated calls each doing what a real
call does in code: recommendations, 3 validated order updates (incl. a stock-cap rejection), read-back and
confirmation. Shows the decision layer is not the bottleneck when scaling to thousands of calls.

python scripts/load_test_engine.py 2000
"""
import random
import statistics
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.agent.order_state import OrderState  # noqa: E402
from app.engine import get_engine  # noqa: E402
from app.integration.oms import OMS  # noqa: E402


def one_call(e, oms, rid: str, i: int) -> float:
    t0 = time.perf_counter()
    rec = e.recommender.recommend(rid)
    s = OrderState(e.repo, e.demand, rid, f"LOAD-{i}", recommender=e.recommender)
    items = rec["replenish"][:2] or [{"sku": "P001", "recommended_units": 1}]
    for it in items:
        s.apply("add", it["sku"], max(1, it["recommended_units"] or 1), "piece", "recommendation", True)
    s.apply("add", items[0]["sku"], 10_000, "piece", "retailer_request", True)   # rejected: exceeds stock
    if s.lines:
        s.summary()
        res = s.confirm("haan", "hi")
        if res.get("ok") and not res.get("already_confirmed"):
            oms.submit(res["order"])
    return time.perf_counter() - t0


def main(n: int, workers: int = 8):
    e = get_engine()
    oms = OMS(Path(tempfile.mkdtemp()))
    rids = [p["retailer_id"] for p in e.scheduler.queue() if p["decision"] != "EXCLUDE"]
    random.seed(1)
    jobs = [random.choice(rids) for _ in range(n)]
    t0 = time.perf_counter()
    with ThreadPoolExecutor(workers) as ex:
        lat = list(ex.map(lambda a: one_call(e, oms, a[1], a[0]), enumerate(jobs)))
    wall = time.perf_counter() - t0
    lat_ms = sorted(x * 1000 for x in lat)
    print(f"{n} simulated calls, {workers} threads, 1 process: wall {wall:.1f}s → {n / wall:.0f} calls/s")
    print(f"per-call decision-layer latency: median {statistics.median(lat_ms):.1f} ms, "
          f"p95 {lat_ms[int(0.95 * n) - 1]:.1f} ms; orders written: {len(oms.orders)}")
    print(f"→ one core handles ≈ {n / wall * 3600:,.0f} calls/hour of decision logic; "
          f"500,000 calls/day needs ≈ {500_000 / (n / wall) / 36000:.2f} core-equivalents over a 10-hour window")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 2000)
