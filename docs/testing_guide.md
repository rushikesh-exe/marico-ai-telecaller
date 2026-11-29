# What was tested, and how to check it yourself

## Three layers of testing
| Layer | What it proves | Command | Cost |
|---|---|---|---|
| **1. Unit tests (42)** | The rules that must never break: colloquial quantities (dedh darjan = 18, "10 boxes" → must ask), Negative Binomial maths matches SciPy, orders never exceed distributor stock, out-of-stock SKUs blocked with substitutes, confirmation impossible without a fresh read-back, prices = billing price, DNC excluded, spend cap blocks requests, language-switch requests detected | `.\.venv\Scripts\python.exe -m pytest -q` | free |
| **2. Scenario evaluation (25)** | The agent behaves correctly in full conversations: all 19 workbook Call_Scenarios + the 6 live "surprise" scenarios. A Claude-simulated retailer plays each script; each call is graded by (a) a code check on the final state (e.g. "final order shows 15", "no out-of-stock SKU", "callback recorded") and (b) an LLM judge against the workbook's Expected_Agent_Behaviour / Pass_Criteria | `.\.venv\Scripts\python.exe eval\run_scenarios.py` → `eval/results/latest.md` | ≈ $0.09 per full run |
| **3. End-to-end channel** | The exact path the browser uses (WebSocket) works, and a foreign website cannot drive the agent | `.\.venv\Scripts\python.exe scripts\ws_smoke.py` (server running) | ≈ $0.004 |
| + Load test | The decision layer scales (≈ 36 calls/s per process) | `.\.venv\Scripts\python.exe scripts\load_test_engine.py 2000` | free |

## 5-minute manual check in the browser
1. `.\run.ps1` → open **Edge** at `http://127.0.0.1:8000`.
2. Queue (left): R001 / R025 / R082 show **EXCLUDE** (do-not-call). The top rows show **CALL TODAY** with P(due).
3. Click **R003** → **Why these recs** tab: replenishment quantities (NB μ → quantile), stock, cross-sell P(adopt).
4. **Start call** → type (or speak with Hands-free on):
   - `Haan ji bataiye` → it should move on without asking who you are again.
   - `Parachute 500 ml ke 12 piece bhej do` → the line appears in **Live order** with a billing-price value.
   - `Livon serum 100 ml bhi 5` → it should say out of stock and offer the 50 ml pack.
   - `Nahi, bas itna hi` → one suggestion, then the read-back with the total.
   - `Haan, confirm kar do` → **Order JSON** tab shows the CONFIRMED record (retailer, distributor D001, SKUs, quantities, value).
5. Start another call and try `Let's continue in English` → replies switch to English; `10 box bhej do` → it asks how many pieces.

What "good" looks like: it never invents prices or stock, never adds a line the system rejected, never confirms without a read-back, and switches language within one turn.
