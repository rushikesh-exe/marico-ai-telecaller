# Product & technology architecture (deliverable B)

```
Retailer ── browser "call console" (prototype) / PSTN-SIP (production)
   │  mic → Speech-to-Text (Web Speech API hi-IN/en-IN/ta-IN…)      TTS ← Edge neural voices (Swara hi-IN, Neerja en-IN…)
   ▼
FastAPI session manager ── WebSocket /ws/call/{retailer}  (transcript, ASR confidence, barge-in control)
   ▼
Orchestrator (Claude, streaming tool loop)  ── prompt-cached persona + policy + 20-SKU catalogue
   │   tools (strict JSON schemas)
   ▼
Deterministic core: order-state machine + validator · quantity/unit parser · product matcher · language detector
   ▼
Intelligence engine: NB demand (empirical Bayes) · hazard scheduler · Beta-Binomial recommender · escalation policy
   ▼
Data layer: workbook (7 sheets) → pandas → SQLite mirror · data-quality report
   ▼
OMS adapter: idempotent OrderRecord → POST /oms/orders · orders.jsonl / orders.csv · call logs, callbacks, complaints, escalations
```

| Component | Prototype choice | Why |
|---|---|---|
| Voice interface | Browser call console (simulated outbound call; the brief requires simulation or consent-based calling). Typed fallback. | Zero telephony risk in a live demo; same session API a SIP media worker would use |
| Speech-to-text | Web Speech API (Edge/Chrome), locale switched per turn from the agent's detected language; ASR confidence forwarded | Free, supports hi-IN, en-IN and 8 other Indian locales |
| Text-to-speech | `speechSynthesis` with Edge neural voices; sentence-level streaming (speaks while Claude is still generating) | Natural Hindi / English voices without keys |
| Language model | Claude `claude-opus-5-5` (configurable: `claude-sonnet-5-5`, `claude-haiku-5-5`), effort `low`, streaming, strict tool schemas, prompt caching, server-side refusal fallback | Strong Hinglish understanding and policy following; caching cuts per-turn input cost |
| Conversation logic | Stage-guided system prompt (greet → identity/consent → context → order → cross-sell → read-back → confirm → close) plus side branches (callback, complaint, escalate, OOS, DNC, wrong person) enforced by tool guards | Natural flow with hard guarantees |
| Recommendation engine | `app/intelligence/*` (see business_logic.md) | Explainable probabilities, shown live in the "Why these recs" panel |
| Data integration | Workbook loader with column validation, FK/data-quality checks, SQLite mirror, Pydantic OrderRecord → OMS endpoint | Ready to swap in DMS/OMS APIs |

## Latency budget (target under 1.5 s to first audio)
STT final result (~300 ms, browser) → Claude first token (measured per turn and shown in the transcript tag) → TTS starts on the first complete sentence. Levers: Haiku 5.5 for routine turns, effort `low`, prompt caching (static system and tools), short spoken replies, and tool calls batched in one turn.

## Scale roadmap: 5 lakh outlets called per day
| Dimension | Design |
|---|---|
| Throughput | 500,000 calls × ~2.5 min in a 10-hour window ≈ 50,000 calls/hour ≈ **2,100 concurrent calls** on average. Provision 4–5k for peaks and retries, spread across calling windows (the workbook's windows: 40% 17–19 h, 29% 12–14 h). |
| Who to call | The nightly scheduler scores every outlet (P(due) × value × urgency) and applies the economic gate, so only outlets likely to order are dialled. Callbacks and DNC are honoured. |
| Telephony | SIP trunks from 2–3 carriers (Exotel / Plivo / Twilio) → LiveKit Agents (or Pipecat) media workers on Kubernetes, autoscaled per calling window; regional points of presence. |
| Speech | Streaming STT/TTS: Sarvam Saaras v3 / Bulbul (code-mixed, 8 kHz telephony), or self-hosted IndicConformer + TTS on GPU pools. VAD and barge-in. |
| LLM | Tiered models: Haiku 5.5 by default, escalating to Sonnet/Opus on complaints or low confidence. Prompt caching on persona + catalogue. Rate limits sharded across workspaces. Requests stay stateless. |
| State | Session state in Redis; call events on Kafka; OMS writes idempotent on order_id; nightly batch refresh of the demand priors. |
| Observability | Per-call transcript, tool trace, latency and outcome; QA sampling dashboard; drift alerts on acceptance and conversion. |
| Compliance | TRAI DND / consent registry, AI disclosure at call start, call-recording notice, DPDP Act 2023 data minimisation and PII redaction in logs. |
| Cost per call (assumption) | STT ≈ ₹3.75 (₹1.5/min × 2.5) + TTS ≈ ₹2–3 + LLM ≈ ₹0.3 (Haiku) to ₹5 (Opus) + telephony ≈ ₹1.25–2.5 → **≈ ₹7–14 per call**. Verify vendor pricing before relying on these numbers. |
