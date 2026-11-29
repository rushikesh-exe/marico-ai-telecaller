# Live demo script (about 8 minutes) + Q&A cheat sheet

## Before the demo (2 minutes)
1. `cd C:\Users\rrjad\marico-ai-telecaller` → `.\run.ps1` (wait for "Uvicorn running").
2. Open **Microsoft Edge** → `http://127.0.0.1:8000` → allow the microphone.
3. Check the header shows the model and the spend guard. Keep this page and the GitHub repo open in tabs.
4. Fallback if the mic or voices misbehave: type the retailer's lines in the box at the bottom. Everything else is identical.

## Flow
| Step | Do | Say / point out |
|---|---|---|
| 1. Who to call (45 s) | Point at the left queue | "The scheduler ranks all 100 retailers: P(order due) from a Gamma inter-purchase model × typical value × stock-out urgency. Do-not-call retailers like R001 are excluded, low-value ones deferred." |
| 2. What & how much (60 s) | Filter **R003** → click → **Why these recs** tab | "Quantities are Negative Binomial quantiles: demand pooled across similar retailers (empirical Bayes), service level 0.75 / 0.60, minus estimated shelf stock, capped at the *mapped distributor's* stock. Cross-sell uses Beta–Binomial peer adoption plus the CRM signal." |
| 3. Normal order (2 min) | **Start call** → **Hands-free on** | Speak: "Haan ji bataiye." → "Parachute 500 ml ke 12 piece bhej do." → after the suggestion, "Nahi, bas itna hi." → "Haan, confirm kar do." Show the **Live order** tab, **Agent actions** (tool trace) and **Order JSON** (retailer, distributor, SKU, qty, billing-price value, CONFIRMED). |
| 4. Surprise scenarios (3 min) | New call (R003 or R002) | Use the lines below for whatever the judges pick. |
| 5. Close (30 s) | Show `eval/results/latest.md` or the PDF | "Every workbook scenario plus the six surprise ones runs automatically against a simulated retailer, graded on the final order state. A whole call costs about $0.004 of LLM." |

## Surprise scenario lines (speak or type)
| Scenario | Retailer says | Expected agent behaviour |
|---|---|---|
| Hindi → English | Start in Hindi, then: "Let's continue in English. Add 4 Saffola Gold 1 litre." | Switches to English immediately and keeps the cart |
| Out-of-stock | (R003 or R002) "Livon Serum 100 ml ke 5 piece" | "Not available with your distributor", offers Livon Serum 50 ml (in stock), no pressure |
| Complaint about previous order | "Pichhli baar Parachute 12 ki jagah 6 hi aaye the" | Apologises, logs a complaint with ticket ID and previous-order reference, escalates, then asks about today's order |
| Quantity changed midway | "Saffola Gold 12 bhej do" … "nahi, 6 hi kar do" | Replaces the line (no duplicate), reads back 6 |
| 10 boxes vs 10 pieces | "Parachute 500 ml ke 10 box" | Asks how many pieces per box (the data has no case size, so it never guesses) |
| Refuses but agrees to callback | "Aaj order nahi karna" → "kal 11 baje call karna" | Respects it, books the callback for 11:00, ends politely |
| Bonus: misheard quantity | "Parachute 500 ml 150 piece" | Unusual vs history (NB tail < 1%), so it re-confirms the number |

## Q&A cheat sheet
- **Why not let the LLM decide quantities?** LLM agents are unreliable at applying business rules themselves (τ-bench). Here Claude handles language and the code owns every number. Each `update_order` is validated (SKU, units, stock, anomaly) before the state changes.
- **Why Negative Binomial?** Retail order counts are overdispersed: in this data, median |last − previous| / mean is 0.29. NB handles that, and empirical-Bayes pooling fixes the "2–3 data points per retailer" problem.
- **Latency?** About 1.5–2 s per model request with prompt caching (about 95% of input is cached). Tool turns are masked with a spoken "ji…". In production: streaming STT/TTS and Haiku for routine turns.
- **Cost?** LLM ≈ $0.004 per call (measured). The full-scale cost is dominated by telephony and speech, about ₹7–14 per call (assumption). Economic gate: only call when expected margin > call cost.
- **5 lakh calls/day?** That's about 2,100 concurrent calls on average over 10 hours. SIP trunks → LiveKit/Pipecat workers on Kubernetes, Redis state, Kafka events, nightly scoring.
- **Safety & compliance?** AI disclosure at greeting, identity check before sharing history, DNC honoured, no discounts possible (no tool exists for them), spend cap, origin-checked WebSocket, keys never in the repo.
- **Imperfect data?** The data-quality report flags README mismatches (200 inventory rows vs 100, 19 scenarios vs 20), no box/case size, 16 out-of-stock pairs and 3 DNC retailers, and the agent's behaviour adapts to each.
