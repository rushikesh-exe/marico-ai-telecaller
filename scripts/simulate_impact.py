"""Simulated A/B on the synthetic workbook: 'repeat last order' (status quo) vs the Saathi engine.

Clearly illustrative: acceptance of cross-sell offers is drawn from the Beta-Binomial posteriors,
and cost inputs are stated assumptions. Writes docs/business_impact_simulation.md.
"""
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.engine import get_engine  # noqa: E402

RUNS = 1000
ASSUME = {
    "telecaller_monthly_cost_inr": 32500,    # CTC + overhead (assumption)
    "working_days": 22,
    "human_dials_per_day": 90,
    "human_connect_rate": 0.45,
    "human_conversion": 0.50,
    "ai_cost_per_call_inr": 10.0,            # STT + TTS + LLM + telephony (assumption, see scale roadmap)
    "ai_connect_rate": 0.55,                 # calls placed inside preferred window (assumption)
    "ai_conversion": 0.50,
    "escalation_rate": 0.10,
    "human_escalation_cost_inr": 50.0,
}


def main():
    e = get_engine()
    rng = np.random.default_rng(7)
    callable_ids = [p["retailer_id"] for p in e.scheduler.queue() if p["decision"] != "EXCLUDE"]
    base_val, base_lines, base_fail, capped_val = [], [], [], []
    ai_val_core, ai_lines_core, cross_p, cross_v, upsell_n = [], [], [], [], 0
    for rid in callable_ids:
        r = e.repo.retailer(rid)
        h = e.repo.history(rid)
        bv = bl = bf = cv = 0
        for row in h.itertuples(index=False):
            st = e.repo.stock(r.distributor_id, row.SKU_ID)["available_units"]
            price = e.repo.product(row.SKU_ID).price
            q = int(row.Last_Order_Quantity_Units)
            cv += min(q, st) * price
            if q > st:            # status quo does not check distributor stock -> line fails at fulfilment
                bf += 1
                q = 0
            bv += q * price
            bl += int(q > 0)
        base_val.append(bv); base_lines.append(bl); base_fail.append(bf); capped_val.append(cv)
        rec = e.recommender.recommend(rid, top_n=None)
        ai_val_core.append(sum(i["recommended_units"] * i["billing_price_inr"] for i in rec["replenish"]))
        ai_lines_core.append(sum(1 for i in rec["replenish"] if i["recommended_units"] > 0))
        cross_p.append([c["p_adopt"] for c in rec["cross_sell"]])
        cross_v.append([c["starter_units"] * c["billing_price_inr"] for c in rec["cross_sell"]])
        upsell_n += len(rec["upsell"])

    sims_val, sims_lines = [], []
    for _ in range(RUNS):
        tot_v, tot_l = 0.0, 0
        for ps, vs in zip(cross_p, cross_v):
            acc = rng.random(len(ps)) < np.array(ps) if ps else []
            tot_v += float(np.dot(acc, vs)) if ps else 0.0
            tot_l += int(np.sum(acc)) if ps else 0
        sims_val.append(tot_v / len(callable_ids))
        sims_lines.append(tot_l / len(callable_ids))
    cs_v, cs_l = np.array(sims_val), np.array(sims_lines)

    n = len(callable_ids)
    b_aov, b_lines = np.mean(base_val), np.mean(base_lines)
    core_aov, core_lines = np.mean(ai_val_core), np.mean(ai_lines_core)
    a = ASSUME
    human_orders_day = a["human_dials_per_day"] * a["human_connect_rate"] * a["human_conversion"]
    human_cpo = a["telecaller_monthly_cost_inr"] / a["working_days"] / human_orders_day
    ai_cpo = a["ai_cost_per_call_inr"] / (a["ai_connect_rate"] * a["ai_conversion"]) + \
        a["escalation_rate"] * a["human_escalation_cost_inr"] / a["ai_conversion"]

    md = f"""# Business impact: simulated A/B on the synthetic workbook

*Illustrative only: synthetic data, {n} callable retailers (DNC excluded), {RUNS} Monte-Carlo runs for cross-sell acceptance.*

| Metric | Status quo: "repeat last order" | Saathi engine | Change |
|---|---|---|---|
| Lines per order (core replenishment) | {b_lines:.2f} | {core_lines:.2f} | {core_lines - b_lines:+.2f} |
| Cross-sell lines per order (mean, 90% CI) | 0 | {cs_l.mean():.2f} ({np.percentile(cs_l, 5):.2f}–{np.percentile(cs_l, 95):.2f}) | new |
| Order value: core (₹, mean) | {b_aov:,.0f} | {core_aov:,.0f} | {100 * (core_aov / b_aov - 1):+.1f}% |
| …of which: recovering lines by capping at stock instead of losing them | | {np.mean(capped_val):,.0f} (repeat-last + stock check) | {100 * (np.mean(capped_val) / b_aov - 1):+.1f}% |
| …of which: NB service-level sizing net of estimated on-hand stock | | | {100 * (core_aov / np.mean(capped_val) - 1):+.1f}% |
| Order value: cross-sell add-on (₹, mean, 90% CI) | 0 | {cs_v.mean():,.0f} ({np.percentile(cs_v, 5):,.0f}–{np.percentile(cs_v, 95):,.0f}) | {100 * cs_v.mean() / b_aov:+.1f}% of AOV |
| Lines that fail at fulfilment (qty > distributor stock) | {np.sum(base_fail)} lines across {n} calls | 0 (validated live) | −100% |
| Retailers with an upsell (pack trade-up) opportunity | n/a | {upsell_n} | |
| Cost per order (₹) | {human_cpo:,.0f} | {ai_cpo:,.0f} | {100 * (ai_cpo / human_cpo - 1):+.0f}% |

Reading the table:
- **Where the core uplift comes from.** (1) The status quo does not check distributor stock, so lines above available stock fail at fulfilment and are lost entirely. Saathi caps them at available stock live and offers substitutes. (2) Quantities are sized to the retailer's revealed reorder cycle at a newsvendor service level (0.75 fast / 0.60 slow movers) *minus estimated on-hand stock*. The retailer covers the whole cycle without stock-outs, and recently-stocked outlets get *less* than "repeat last order". The rest of the upside is **assortment (cross-sell)** and **cost per order**.
- The service level τ is the tunable commercial lever: a lower τ protects retailer working capital, a higher τ protects availability. It is set per SKU velocity in `app/intelligence/demand.py`.
- **Cost-per-order assumptions:** telecaller ₹{a['telecaller_monthly_cost_inr']:,}/month, {a['human_dials_per_day']} dials/day, {a['human_connect_rate']:.0%} connect, {a['human_conversion']:.0%} conversion. AI ₹{a['ai_cost_per_call_inr']:.0f}/call all-in, {a['ai_connect_rate']:.0%} connect (preferred window), {a['ai_conversion']:.0%} conversion, {a['escalation_rate']:.0%} escalations at ₹{a['human_escalation_cost_inr']:.0f}.
- **Calling productivity:** a telecaller handles about {a['human_dials_per_day'] * a['human_connect_rate']:.0f} conversations a day. The agent is limited only by telephony concurrency (see the scale roadmap), and humans move to escalations and relationship work.
"""
    out = ROOT / "docs" / "business_impact_simulation.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf-8")
    main()
