# Marico Saathi: AI General Trade Telecalling Agent

A working prototype of an AI sales representative that calls a General Trade retailer, verifies who it is speaking to, talks in the retailer's language (Hindi / English / regional), personalises the call from purchase history, recommends **what** and **how much** from probability distributions estimated on the data, checks **live distributor stock**, captures colloquial quantities, cross-sells politely, reads the order back, gets explicit confirmation, and emits a **structured order record** to a distributor OMS. When it cannot help, it escalates.

> Built for the Marico × IIT Madras candidate challenge. All data is the synthetic companion workbook; calls are simulated in the browser (no real outbound calling).

## Quick start (Windows)
```powershell
git clone <this repo>; cd marico-ai-telecaller
copy .env.example .env      # set ANTHROPIC_API_KEY=... (or leave it unset and run `ant auth login`)
.\run.ps1                   # creates the venv, installs deps, serves http://127.0.0.1:8000
```
Open **http://127.0.0.1:8000 in Microsoft Edge** (best Hindi/English neural voices) or Chrome. Pick a retailer from the call queue → **Start call** → turn on **Hands-free** and talk, or type in the box.

Other entry points:
```powershell
.\.venv\Scripts\python.exe -m app.cli --retailer R003      # text-mode call in the terminal (/lowconf <text> simulates bad ASR)
.\.venv\Scripts\python.exe -m pytest -q                    # 30 deterministic tests (units, NB model, guards)
.\.venv\Scripts\python.exe eval\run_scenarios.py           # 19 workbook + 6 surprise scenarios, Claude-simulated retailer + judge
.\.venv\Scripts\python.exe scripts\simulate_impact.py      # simulated A/B → docs/business_impact_simulation.md
```

## What maps to the brief
| Deliverable | Where |
|---|---|
| A. Working prototype | `app/` (FastAPI + Claude tool loop), `web/` (voice call console), `app/cli.py` |
| B. Architecture + 5-lakh-calls/day roadmap | [docs/architecture.md](docs/architecture.md) |
| C. Business logic: when to call, what, how much, cross-sell, escalation | [docs/business_logic.md](docs/business_logic.md), `app/intelligence/` |
| D. Business impact | [docs/business_impact_simulation.md](docs/business_impact_simulation.md) |
| E. Future roadmap | [docs/future_roadmap.md](docs/future_roadmap.md) |
| Evaluation | `eval/` → `eval/results/latest.md` |

| Agent capability (brief §3) | How |
|---|---|
| Outbound call, identify retailer | Ranked call queue; identity + consent check before any history is disclosed (`verify_identity`) |
| Preferred language, switching | Starts in Retailer_Preferences.Language; per-turn detection; replies, TTS voice and STT locale follow the retailer |
| Stock & replenishment | Asks about shelf stock; estimates depletion Ŝ = max(0, q_last − λ̂·d/30) |
| Recommendations from history | Negative Binomial service-level quantity per SKU, capped at mapped-distributor stock |
| Product / price / pack questions | `search_products` (Hinglish aliases, pack disambiguation); billing price only |
| Colloquial quantities | dedh/dhai/sawa/paune/darjan, Devanagari numerals; **boxes are never guessed** (no case size in data) |
| Cross-sell / upsell | Beta–Binomial peer adoption + CRM signal, ≤ 2 offers, only after core order |
| Summary, explicit confirmation | Confirmation is blocked unless the *current* order was read back in full |
| Structured order | `OrderRecord` (Pydantic) → `POST /oms/orders` + `outputs/orders.jsonl` / `orders.csv` |
| Escalation & exceptions | Callback, complaint ticket, human escalation, DNC, wrong person, market insight |

## Design in one paragraph
**The LLM talks, code decides.** Claude handles language, intent and which tool to call (all tools use strict JSON schemas). Deterministic code owns every number and rule: SKU resolution, unit conversion, stock caps, unusual-quantity re-confirmation, read-back-before-confirm, billing-price totals. Research on tool agents (τ-bench) shows LLMs that must apply business rules themselves are unreliable, so the rules live in code that checks every change before it is saved (ReacTOD-style validation) and errors go back to the model so it corrects itself.

## Repository layout
```
app/
  main.py            FastAPI: console, /ws/call/{id}, /api/queue, /api/retailers/{id}, /api/data-quality, /oms/orders
  engine.py          builds the data layer + engines once
  data/              loader.py (xlsx → pandas → SQLite) · quality.py (FK / count / staleness checks) · repository.py
  intelligence/      demand.py (Gamma-Poisson / NB, EB) · scheduler.py (hazard) · recommender.py · escalation.py
  nlu/               quantity.py · product_matcher.py · language.py
  agent/             prompts.py · tools.py · order_state.py · orchestrator.py
  integration/       schemas.py (OrderRecord, CallOutcome) · oms.py (mock OMS)
  cli.py             terminal call
web/                 index.html · app.js (Web Speech STT/TTS, WebSocket) · styles.css
eval/                scenarios.py · run_scenarios.py · results/
tests/               test_quantity.py · test_demand.py · test_order_state.py
scripts/             simulate_impact.py · smoke_engine.py
docs/                architecture · business_logic · business_impact_simulation · future_roadmap
data/raw/            companion workbook (synthetic)
```

## Data-quality findings (from `/api/data-quality`)
- Distributor_Inventory has **200** rows (README says 100) and Call_Scenarios has **19** (README says 20). Both are handled.
- **No units-per-box/case** in Product_Master, so the agent asks rather than converting (CS07).
- 3 retailers are **Do-Not-Call** (R001, R025, R082). Note that R001 "Sharma Traders" is the retailer in the brief's example script, so the scheduler blocks it.
- 16 distributor-SKU pairs are out of stock; 43 are low stock. The inventory snapshot date (2026-11-20) equals the history snapshot date.
- 10 languages across retailers (Hindi 30, Tamil 15, Gujarati/Marathi/Telugu 10 each, …).

## Configuration
`CLAUDE_MODEL` (default `claude-opus-5-5`; use `claude-haiku-5-5` for the lowest voice latency), `CLAUDE_EFFORT` (default `low`), `CLAUDE_FALLBACKS` (server-side refusal fallback, on by default), `DATA_PATH`, `SIM_MODEL`.
