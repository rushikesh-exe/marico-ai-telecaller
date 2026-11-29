# Business logic (deliverable C)

Design rule: **the LLM talks, code decides.** Claude handles language, intent and which tool to call. Every number (stock, price, units, quantities) and every policy is enforced in deterministic Python, so behaviour is auditable and repeatable. All decisions below come from probability distributions estimated on the workbook. The data is thin (about 1,000 retailer-SKU rows, 2–3 observations per pair), so each retailer "borrows strength" from peers through **empirical-Bayes pooling**.

Code: `app/intelligence/` (demand.py, scheduler.py, recommender.py, escalation.py), with enforcement in `app/agent/order_state.py`.

## 1. Demand model: Gamma–Poisson → Negative Binomial (`demand.py`)
- Monthly rate per retailer *r* and SKU *s*: λ_rs ~ Gamma(α_g, β_g). The pool *g* = SKU × retailer segment (falls back to SKU level when a pool has fewer than 4 retailers).
- α_g, β_g are fitted by method of moments on Average_Monthly_Quantity_Units. The expected NB sampling noise is removed, so only true between-retailer variance remains.
- Posterior mean: λ̂ = (α_g + E·x̄_rs) / (β_g + E), where E = 3 months of evidence (an assumption). Noisy retailers shrink toward their peer group.
- Overdispersion k_g comes from the last-vs-previous order spread in the pool: Var = μ + μ²/k. The workbook's median |last − previous| / mean is 0.29, which is why the model is NB rather than Poisson.
- Predictive demand over H days: D_H ~ NB(k_g, μ = λ̂·H/30).
- Estimated shelf stock when the retailer doesn't say: Ŝ = max(0, q_last − λ̂·d/30); days to stock-out = Ŝ / (λ̂/30).

## 2. When to call (`scheduler.py`)
- Inter-purchase time T ~ Gamma(a, cycle/a), with CV = 0.35 (a regular-replenishment buyer, as in the Erlang-k / BG/CNBD-k / Pareto/GGG family rather than memoryless timing).
- **P(due)** = P(order in next 3 days | silent t days) = [F(t+3) − F(t)] / [1 − F(t)].
- **Priority** = P(due) × typical order value × (1 + share of SKUs near stock-out).
- **Economic gate**: call only if P(due) × value × contribution margin (5%) exceeds the cost per call (₹10). Otherwise DEFER. At 5 lakh outlets this keeps spend proportional to expected orders.
- Hard filters: **Do_Not_Call = Yes ⇒ EXCLUDE** (R001, R025, R082). The call slot comes from Preferred_Calling_Window. A retailer's "do not call again" is recorded during the call.
- Output: a ranked queue (`GET /api/queue`). On the workbook snapshot: 69 CALL_TODAY, 28 DEFER, 3 EXCLUDE.

## 3. What to recommend (`recommender.py`)
| Type | Rule |
|---|---|
| Replenish | SKUs in the retailer's history, scored by (0.3 + P(due)) × recommended units × billing price. The SKU must be in stock at the **mapped** distributor (Retailer_Master.Distributor_ID → Distributor_Inventory). |
| Out of stock | A usual SKU at zero stock is never offered. Substitutes come in order: same product other pack → same brand and category → same category, all in stock. |
| Cross-sell | SKUs the retailer has never bought. Peer adoption is a Beta–Binomial posterior p ~ Beta(a₀ + x, b₀ + n − x) over retailers with the same segment × outlet type; the prior comes from global adoption with strength 10. The lift is ×1.6 if it matches the CRM Cross_Sell_Opportunity and ×1.2 for a preferred brand. Kept only if P(adopt) ≥ 0.25 and in stock. Ranked by a **Thompson sample** (exploration that learns from each accept/decline). |
| Upsell | Next-larger pack of the same product when its price per ml/g is lower (e.g. Parachute 200 ml → 500 ml is 16% cheaper per ml). |

## 4. How much to recommend (`demand.recommend_qty`)
- Horizon H = the retailer's **revealed reorder cycle** for the SKU, 30 × mean(last, previous) / λ̂, bounded to [CRM purchase frequency, 45 days], plus 2 days of lead time.
- **Q\* = NB⁻¹(τ; k, μ_H) − on-hand**, rounded up to MOQ and **capped at Available_Stock_Units**.
- τ is the newsvendor critical ratio c_u/(c_u + c_o): **0.75 for fast movers** (≥ 8 units/month) and **0.60 for slow movers**.
- The agent anchors the suggestion on the last order ("pichhli baar 12 liye the…"); it is never presented as pressure.

## 5. When to cross-sell
Only **after** the core replenishment lines are captured, when the mood is not negative, P(adopt) ≥ 0.25 and the SKU is in stock. **At most 2 offers per call**, one at a time, each with a reason. Stop at the first decline. Each response is recorded (`record_offer_response`) as bandit feedback.

## 6. Order guardrails (`order_state.py`)
- Unknown SKU → rejected. An ambiguous product ("Parachute small bottle") → the agent asks (CS12).
- Box / case / peti: **no units-per-box exist in Product_Master**, so the agent must ask and never guess (CS07). Dozen, litre and kg are converted exactly; "10 litres" of Saffola Gold 1 L = 10 units, as the README specifies.
- Quantity above distributor stock → rejected with the available quantity (CS13). Out of stock → rejected with substitutes (CS03).
- **Speech-error guard**: if P(order ≥ q) < 1% under the retailer's NB order-size distribution and q ≥ 2× their usual order, the agent must re-confirm (e.g. "150" heard for "15").
- **Confirmation** is only possible if the current order equals the last read-back. Any change after a read-back forces a full new read-back (CS17).
- Prices: Distributor_Billing_Price_INR only. No discounts can be applied: no tool exists for them (CS08).

## 7. When to escalate (`escalation.py`)
- Hard triggers: explicit request for a person (CS10); a complaint about money, quality or a wrong delivery (CS06); anger or abuse; a pricing or credit exception; repeated unclear speech (CS18); insisting on more than the available stock.
- Expected-loss rule: escalate when p_fail × value-at-risk > the cost of a human handoff. p_fail rises with low-ASR-confidence turns, clarification loops, an open complaint and negative sentiment.
- The escalation record carries priority (high for complaints and abuse) and an SLA (a sales rep calls back within 2 working hours).
