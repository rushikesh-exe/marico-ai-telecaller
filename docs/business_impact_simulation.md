# Business impact: simulated A/B on the synthetic workbook

*Illustrative only: synthetic data, 97 callable retailers (DNC excluded), 1000 Monte-Carlo runs for cross-sell acceptance.*

| Metric | Status quo: "repeat last order" | Saathi engine | Change |
|---|---|---|---|
| Lines per order (core replenishment) | 8.23 | 9.19 | +0.96 |
| Cross-sell lines per order (mean, 90% CI) | 0 | 1.38 (1.28–1.48) | new |
| Order value: core (₹, mean) | 12,633 | 15,265 | +20.8% |
| …of which: recovering lines by capping at stock instead of losing them | | 13,974 (repeat-last + stock check) | +10.6% |
| …of which: NB service-level sizing net of estimated on-hand stock | | | +9.2% |
| Order value: cross-sell add-on (₹, mean, 90% CI) | 0 | 2,242 (1,936–2,545) | +17.7% of AOV |
| Lines that fail at fulfilment (qty > distributor stock) | 172 lines across 97 calls | 0 (validated live) | −100% |
| Retailers with an upsell (pack trade-up) opportunity | n/a | 94 | |
| Cost per order (₹) | 73 | 46 | -36% |

Reading the table:
- **Where the core uplift comes from.** (1) The status quo does not check distributor stock, so lines above available stock fail at fulfilment and are lost entirely. Saathi caps them at available stock live and offers substitutes. (2) Quantities are sized to the retailer's revealed reorder cycle at a newsvendor service level (0.75 fast / 0.60 slow movers) *minus estimated on-hand stock*. The retailer covers the whole cycle without stock-outs, and recently-stocked outlets get *less* than "repeat last order". The rest of the upside is **assortment (cross-sell)** and **cost per order**.
- The service level τ is the tunable commercial lever: a lower τ protects retailer working capital, a higher τ protects availability. It is set per SKU velocity in `app/intelligence/demand.py`.
- **Cost-per-order assumptions:** telecaller ₹32,500/month, 90 dials/day, 45% connect, 50% conversion. AI ₹10/call all-in, 55% connect (preferred window), 50% conversion, 10% escalations at ₹50.
- **Calling productivity:** a telecaller handles about 40 conversations a day. The agent is limited only by telephony concurrency (see the scale roadmap), and humans move to escalations and relationship work.
