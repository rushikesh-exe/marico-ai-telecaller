# Future roadmap: prototype → production (deliverable E)

| Phase | Weeks | What | Exit criterion |
|---|---|---|---|
| 0. Hardening | 0–4 | Telephony integration (SIP + LiveKit), streaming Indic STT/TTS, consent and AI-disclosure script, PII redaction, load test at 500 concurrent calls | p95 first-audio < 1.5 s; zero orders above stock in 1,000 simulated calls |
| 1. Pilot | 4–10 | 1 distributor, ~500 outlets, Hindi + one regional language; 100% human QA in week 1, then a 10% sample; shadow mode against human telecallers | Order accuracy ≥ 99%, conversion within 10% of humans, retailer CSAT ≥ 4/5 |
| 2. Integrate | 8–16 | Live DMS/OMS APIs, credit limits, schemes and promotions engine, delivery-slot confirmation, WhatsApp order summary and payment link | Orders flow without manual re-keying |
| 3. Learn | 12–24 | A/B rollout by territory; contextual bandit for offers, call timing and service level τ; uplift models; weekly re-fit of demand priors | Measured AOV, assortment and cost-per-order uplift vs control |
| 4. Scale | 24+ | 10 languages and regional voices, multi-distributor, 5 lakh calls/day architecture, fine-tuned domain ASR (brand names, pack sizes, numbers) | Cost per order and conversion at target across regions |

Governance throughout: escalation SLAs, a conversation-audit dashboard, red-team tests (abuse, prompt injection over voice, discount fishing), model and prompt versioning with regression evals (`eval/run_scenarios.py`).
