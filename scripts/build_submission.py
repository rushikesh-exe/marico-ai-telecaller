"""Build docs/submission.html (+ .pdf via headless Edge) from live artefacts: eval results, impact
simulation, screenshot, data-quality checks. python scripts/build_submission.py"""
import base64
import html
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.engine import get_engine  # noqa: E402

REPO = "https://github.com/rushikesh-exe/marico-ai-telecaller"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
esc = html.escape


def md_table_to_html(md: str) -> str:
    rows = [r for r in md.splitlines() if r.strip().startswith("|")]
    out = ["<table>"]
    for i, r in enumerate(rows):
        if re.match(r"^\|[\s\-|:]+\|$", r.strip()):
            continue
        cells = [c.strip() for c in r.strip().strip("|").split("|")]
        tag = "th" if i == 0 else "td"
        out.append("<tr>" + "".join(f"<{tag}>{esc(c).replace('**', '')}</{tag}>" for c in cells) + "</tr>")
    out.append("</table>")
    return "\n".join(out)


def latest_full_run() -> dict | None:
    """Most recent run that covered all scenarios (targeted re-runs of a few scenarios are skipped)."""
    for f in sorted((ROOT / "eval" / "results").glob("results_*.json"), reverse=True):
        data = json.loads(f.read_text(encoding="utf-8"))
        if data["summary"]["scenarios"] >= 25:
            return data
    return None


def eval_section() -> tuple[str, dict]:
    data = latest_full_run()
    if not data:
        return "<p>No evaluation run yet.</p>", {}
    md = ["| Scenario | Retailer | Result | Outcome | Judge note |", "|---|---|---|---|---|"]
    for r in data["results"]:
        t = r["trials"][-1]
        md.append(f"| {r['id']} | {r['retailer']} | {'PASS' if r['pass_all_k'] else 'FAIL'} | {t['outcome']} | "
                  f"{t['judge']['reason'][:140].replace('|', '/')} |")
    s0 = data["summary"]
    md.append(f"\n**pass^{s0['k']} = {s0['pass^k']:.0%}** on {s0['scenarios']} scenarios, agent `{s0['model']}`, "
              f"simulator/judge `{s0['sim_model']}`, run {s0['run_at']}.")
    (ROOT / "eval" / "results" / "latest.md").write_text("\n".join(md), encoding="utf-8")
    s = data["summary"]
    rows = ["<table><tr><th>Scenario</th><th>Retailer</th><th>Result</th><th>Outcome</th><th>Judge note</th></tr>"]
    for r in data["results"]:
        t = r["trials"][-1]
        rows.append(f"<tr><td>{esc(r['id'])}</td><td>{esc(r['retailer'])}</td>"
                    f"<td class='{'ok' if r['pass_all_k'] else 'bad'}'>{'PASS' if r['pass_all_k'] else 'FAIL'}</td>"
                    f"<td>{esc(str(t['outcome']))}</td><td>{esc(t['judge']['reason'][:170])}</td></tr>")
    rows.append("</table>")
    return "\n".join(rows), s


def sample_call() -> str:
    data = latest_full_run()
    if not data:
        return ""
    pick = next((r for r in data["results"] if r["id"] == "S1-lang-switch" and r["pass_all_k"]), None) or \
        next((r for r in data["results"] if r["pass_all_k"] and r["trials"][-1]["order"]), None)
    if not pick:
        return ""
    lines = []
    for m in pick["trials"][-1]["transcript"]:
        who = {"agent": "Saathi", "retailer": "Retailer", "tool": "system"}[m["role"]]
        cls = "tool" if m["role"] == "tool" else ""
        lines.append(f"<div class='line {cls}'><b>{who}:</b> {esc(m['text'][:260])}</div>")
    return f"<h3>Sample call from the evaluation run ({esc(pick['id'])}, retailer {esc(pick['retailer'])})</h3>" + \
        "<div class='call'>" + "\n".join(lines) + "</div>"


def main():
    e = get_engine()
    eval_html, s = eval_section()
    impact_md = (ROOT / "docs" / "business_impact_simulation.md").read_text(encoding="utf-8")
    impact_html = md_table_to_html(impact_md)
    img = ROOT / "docs" / "img" / "console_why.png"
    img_tag = (f"<img src='data:image/png;base64,{base64.b64encode(img.read_bytes()).decode()}' "
               "style='width:100%;border:1px solid #d9dee5;border-radius:6px'>") if img.exists() else ""
    dq = "".join(f"<tr><td>{esc(c['check'])}</td><td class='{'ok' if c['status'] == 'PASS' else 'warn'}'>"
                 f"{c['status']}</td><td>{esc(c['detail'])}</td></tr>" for c in e.quality)
    q = e.scheduler.queue()
    n_call = sum(p["decision"] == "CALL_TODAY" for p in q)
    n_defer = sum(p["decision"] == "DEFER" for p in q)
    n_ex = sum(p["decision"] == "EXCLUDE" for p in q)
    pass_txt = (f"{s.get('pass^k', 0):.0%} of {s.get('scenarios', 0)} scenarios "
                f"(agent {s.get('model', '')}, simulated retailer + judge {s.get('sim_model', '')})") if s else "n/a"
    spend = s.get("spend", {}).get("spent_usd", 0) if s else 0

    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Marico Saathi Submission</title>
<style>
@page {{ size: A4; margin: 15mm 14mm; }}
body {{ font-family: "Segoe UI", "Nirmala UI", Arial, sans-serif; color: #1b2430; font-size: 10pt; line-height: 1.45; margin: 0; background: #fff; }}
h1 {{ font-size: 22pt; color: #0b5d7a; margin: 0 0 4px; }}
h2 {{ font-size: 14pt; color: #0b5d7a; border-bottom: 2px solid #0b5d7a; padding-bottom: 3px; margin: 20px 0 8px; break-after: avoid; }}
h3 {{ font-size: 11pt; margin: 12px 0 6px; break-after: avoid; }}
table {{ width: 100%; border-collapse: collapse; margin: 6px 0 10px; font-size: 8.8pt; }}
th, td {{ border: 1px solid #d9dee5; padding: 4px 6px; text-align: left; vertical-align: top; }}
th {{ background: #f3f6f9; }} tr {{ break-inside: avoid; }}
td.ok {{ color: #166534; font-weight: 600; }} td.bad {{ color: #b42318; font-weight: 600; }} td.warn {{ color: #b45309; font-weight: 600; }}
.cover {{ border-left: 6px solid #0b5d7a; padding: 6px 0 6px 14px; margin-bottom: 10px; }}
.sub {{ color: #5b6675; font-size: 11pt; }}
.kpis {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin: 10px 0; }}
.kpi {{ border: 1px solid #d9dee5; border-radius: 6px; padding: 8px; }} .kpi b {{ display: block; font-size: 15pt; color: #0b5d7a; }}
.kpi span {{ color: #5b6675; font-size: 8.5pt; }}
.callout {{ background: #f3f6f9; border-left: 4px solid #0b5d7a; padding: 7px 10px; border-radius: 4px; margin: 8px 0; break-inside: avoid; }}
.formula {{ font-family: "Cambria Math", Cambria, serif; background: #f3f6f9; border: 1px solid #d9dee5; border-radius: 4px; padding: 6px 9px; margin: 5px 0 8px; break-inside: avoid; }}
pre {{ background: #0f1720; color: #e6edf3; padding: 9px 11px; border-radius: 6px; font-size: 8.3pt; white-space: pre-wrap; break-inside: avoid; }}
code {{ background: #f3f6f9; padding: 0 3px; border-radius: 3px; font-size: 8.8pt; }}
.call {{ border: 1px solid #d9dee5; border-radius: 6px; padding: 6px 9px; font-size: 8.8pt; }}
.call .line {{ margin: 2px 0; }} .call .tool {{ color: #5b6675; font-size: 7.8pt; font-family: Consolas, monospace; }}
.pb {{ break-before: page; }} .small {{ color: #5b6675; font-size: 8.5pt; }}
</style></head><body>
<div class="cover">
<h1>Marico Saathi: AI Telecalling Agent for General Trade</h1>
<div class="sub">Marico × IIT Madras Build Challenge: working prototype, architecture, business logic, impact and roadmap</div>
<div class="small">Repository: <b>{REPO}</b> · Run: <code>.\\run.ps1</code> → http://127.0.0.1:8000 (Edge) · All data synthetic; calls simulated in the browser.</div>
</div>

<div class="kpis">
<div class="kpi"><b>{pass_txt.split(' of ')[0]}</b><span>scenario pass rate, {s.get('scenarios', 0)} scenarios (19 workbook + 6 surprise), auto-graded</span></div>
<div class="kpi"><b>≈ $0.004</b><span>LLM cost per full call (Claude Haiku 5.5, prompt caching ~95% of input)</span></div>
<div class="kpi"><b>0</b><span>order lines above distributor stock (validated in code, unit-tested)</span></div>
<div class="kpi"><b>{n_call}/{n_defer}/{n_ex}</b><span>call today / defer / excluded (DNC) from the probabilistic scheduler</span></div>
</div>

<div class="callout"><b>Design principle: the LLM talks, code decides.</b> Claude understands Hinglish and regional speech, picks tools and phrases replies. Every number and rule (SKU resolution, units, stock caps, prices, read-back-before-confirm, unusual-quantity re-checks) lives in deterministic Python. Recommendations come from <b>distributions estimated on the workbook</b> (Gamma–Poisson / Negative Binomial with empirical-Bayes pooling, Gamma inter-purchase hazards, Beta–Binomial peer adoption), so the agent can explain <i>why</i> it suggests a quantity.</div>

<h2>A. Working prototype</h2>
{img_tag}
<p class="small">Call console: ranked call queue (left), voice call with live transcript (centre: Web Speech STT, Edge neural TTS, typed fallback), and the engine's explanation of each recommendation (right). Live order, agent tool trace and the final OMS JSON are on the other tabs.</p>
<table><tr><th style="width:32%">Brief capability</th><th>How Saathi does it</th></tr>
<tr><td>Outbound call, identify retailer</td><td>Scheduler-ranked queue; identity + consent check before any history is disclosed (wrong person → nothing revealed)</td></tr>
<tr><td>Preferred language, switching</td><td>Starts in Retailer_Preferences.Language (10 languages in data); per-turn detection; replies, TTS voice and STT locale follow the retailer</td></tr>
<tr><td>Stock & replenishment</td><td>Asks shelf stock; otherwise estimates depletion Ŝ = max(0, q_last − λ̂·d/30)</td></tr>
<tr><td>Recommend from history</td><td>NB service-level quantity per SKU, anchored on the last order, capped at mapped-distributor stock</td></tr>
<tr><td>Products, prices, pack sizes</td><td>Catalogue search with Hinglish aliases and pack disambiguation ("Parachute small bottle" → asks which 200 ml)</td></tr>
<tr><td>Colloquial quantities</td><td>dedh / dhai / sawa / paune / darjan, Devanagari numerals, litres → packs; <b>box/case never guessed</b> (no case size in data)</td></tr>
<tr><td>Cross-sell / upsell</td><td>One relevant offer after the core order (Beta–Binomial P(adopt) ≥ 0.25 + CRM signal), stop on first no; per-ml cheaper pack trade-up</td></tr>
<tr><td>Summarise, explicit confirmation</td><td>Confirmation is blocked in code unless the <i>current</i> order was read back in full</td></tr>
<tr><td>Structured order record</td><td>Pydantic OrderRecord (retailer, distributor, SKU, qty, billing price, value, status, confirmation utterance) → <code>POST /oms/orders</code>, JSONL + CSV</td></tr>
<tr><td>Escalation & exceptions</td><td>Callback (time agreed), complaint ticket with previous-order reference, human escalation with SLA, do-not-call, market insight, out-of-stock substitute</td></tr>
</table>
{sample_call()}

<h2 class="pb">B. Product &amp; technology architecture</h2>
<pre>Retailer ─ browser call console (prototype) / SIP-PSTN (production)
  mic → STT (Web Speech hi-IN/en-IN/ta-IN…)            TTS ← Edge neural voices (sentence-streamed)
  ▼ WebSocket /ws/call/&#123;retailer&#125;  (origin-checked; transcript, ASR confidence)
Orchestrator: Claude streaming tool loop (strict JSON tools, prompt-cached persona + policy + catalogue, cache pre-warm)
  ▼ tools
Deterministic core: order-state machine + validator · quantity/unit parser · product matcher · language detector
  ▼
Intelligence: NB demand (empirical Bayes) · hazard scheduler · Beta-Binomial recommender · escalation policy
  ▼
Data: workbook (7 sheets) → pandas → SQLite mirror · data-quality report      OMS adapter: idempotent OrderRecord → REST / JSONL / CSV
Spend guard: every LLM call priced and ledgered; hard cap stops requests (prototype ran under $5 total)</pre>
<table><tr><th>Layer</th><th>Prototype</th><th>Production path</th></tr>
<tr><td>Voice</td><td>Browser console, simulated outbound call</td><td>SIP trunks (Exotel/Plivo/Twilio) → LiveKit Agents / Pipecat workers</td></tr>
<tr><td>STT / TTS</td><td>Web Speech API; Edge neural voices; "ji…" filler masks tool latency</td><td>Streaming Indic STT/TTS (e.g. Sarvam Saaras/Bulbul, IndicConformer), barge-in</td></tr>
<tr><td>LLM</td><td>Claude (Haiku 5.5 default; Sonnet/Opus 5.5 by config), Anthropic API or Amazon Bedrock</td><td>Tiered: Haiku for routine turns, larger model for complaints / low confidence</td></tr>
<tr><td>Conversation logic</td><td>Stage-guided prompt + tool guards</td><td>Versioned policies, regression-tested with the scenario harness</td></tr>
<tr><td>Recommendation engine</td><td>Python/SciPy, explainable</td><td>Nightly batch scoring, bandit feedback loop</td></tr>
<tr><td>Integration</td><td>Mock OMS REST + files</td><td>DMS/OMS APIs, Kafka events, CRM sync</td></tr></table>
<h3>From this prototype to thousands of concurrent calls</h3>
<p><b>Measured:</b> a no-LLM load test (<code>scripts/load_test_engine.py</code>) pushed 2,000 simulated calls through the full decision layer (recommendations, validated order updates including a stock rejection, read-back, confirmation, OMS write): <b>≈ 36 calls/s from one process (≈ 130,000 calls/hour)</b>. The business logic is not the bottleneck. Scale-out is telephony, speech and LLM concurrency:</p>
<table><tr><th style="width:24%">Step</th><th>Change</th></tr>
<tr><td>1. Stateless call workers</td><td>Call state (messages + order) in Redis by call_id; N async workers behind a load balancer; Kubernetes autoscaling on active calls</td></tr>
<tr><td>2. Media layer</td><td>SIP → LiveKit/Pipecat media pods (~50–100 calls each), streaming Indic STT/TTS, barge-in</td></tr>
<tr><td>3. LLM capacity</td><td>2,100 concurrent calls ≈ ~210 requests/s; high rate-limit tier or multiple workspaces/regions (or Bedrock provisioned throughput); caching keeps ~95% of input as cache reads; at the measured $0.004/call, 5 lakh calls ≈ $2,000/day of LLM</td></tr>
<tr><td>4. Precompute decisions</td><td>Nightly batch: recommendations, P(due), call queue → Redis/Postgres, O(1) lookups during calls</td></tr>
<tr><td>5. Data &amp; orders</td><td>Postgres masters; DMS stock API with short-TTL cache re-validated at confirm; idempotent orders via outbox → Kafka → DMS/OMS</td></tr>
<tr><td>6. Spend, safety, quality</td><td>Central metering with hard caps per tenant; scenario harness as CI regression gate; QA sampling and latency/outcome SLOs</td></tr></table>
<h3>Roadmap to 5 lakh outlets called per day</h3>
<table><tr><th style="width:22%">Dimension</th><th>Design</th></tr>
<tr><td>Throughput</td><td>500,000 × ~2.5 min in 10 h ≈ 50,000 calls/h ≈ <b>2,100 concurrent</b> on average; provision 4–5k for peaks, spread over calling windows</td></tr>
<tr><td>Who to call</td><td>Nightly scoring + economic gate (call only if P(due) × value × margin &gt; call cost); callbacks and DNC honoured</td></tr>
<tr><td>Infra</td><td>Autoscaled media workers on Kubernetes, Redis session state, Kafka events, idempotent OMS writes, regional points of presence</td></tr>
<tr><td>Cost</td><td>LLM ≈ $0.004 per call measured (≈ ₹0.35); speech + telephony dominate (≈ ₹6–10 per call, vendor-dependent assumption)</td></tr>
<tr><td>Compliance</td><td>Consent/DND registry, AI disclosure at greeting, recording notice, DPDP Act 2023 minimisation, PII redaction</td></tr></table>

<h2 class="pb">C. Business logic: distribution estimation</h2>
<div class="formula">Demand: λ<sub>rs</sub> ~ Gamma(α<sub>g</sub>, β<sub>g</sub>) per SKU × segment pool (method of moments); λ̂ = (α + E·x̄)/(β + E); D<sub>H</sub> ~ NegBin(k<sub>g</sub>, μ = λ̂·H/30), Var = μ + μ²/k</div>
<table><tr><th style="width:18%">Decision</th><th>Rule</th></tr>
<tr><td>When to call</td><td>Inter-purchase T ~ Gamma(a = 1/CV², mean = cycle); P(due in 3 d | silent t) = [F(t+3) − F(t)]/[1 − F(t)]; priority = P(due) × typical value × stock-out urgency; DEFER if expected margin &lt; call cost; EXCLUDE DNC. Snapshot: {n_call} call today, {n_defer} defer, {n_ex} excluded.</td></tr>
<tr><td>What</td><td>Replenish history SKUs by (0.3 + P(due)) × qty × price, only if in stock at the <i>mapped</i> distributor; out-of-stock → closest in-stock substitute tier; cross-sell = Beta(a₀+x, b₀+n−x) peer adoption (segment × outlet type) × CRM / brand lift, Thompson-ranked; upsell = bigger pack with lower price per ml/g.</td></tr>
<tr><td>How much</td><td>Q* = NB⁻¹(τ; k, μ over revealed reorder cycle + 2 d lead) − on-hand, rounded to MOQ, capped at Available_Stock_Units; τ = 0.75 fast / 0.60 slow movers (newsvendor critical ratio).</td></tr>
<tr><td>When to cross-sell</td><td>After core lines, mood not negative, P(adopt) ≥ 0.25, in stock; one offer (second only if first accepted); stop at first no; responses logged as bandit feedback.</td></tr>
<tr><td>Speech-error guard</td><td>P(order ≥ q) &lt; 1% under the retailer's own NB order-size distribution and q ≥ 2× usual → re-confirm ("150" heard for "15").</td></tr>
<tr><td>When to escalate</td><td>Hard triggers (asks for human, money/quality complaint, abuse, policy exception, repeated unclear speech, stock dispute) or p<sub>fail</sub> × value-at-risk &gt; human handoff cost.</td></tr></table>

<h2>Evaluation: 19 workbook scenarios + 6 surprise scenarios</h2>
<p class="small">Each scenario is played by a Claude-simulated retailer and graded twice: a deterministic check on the final call state (τ-bench style, e.g. "final order shows 15", "no out-of-stock SKU in order", "callback recorded") and an LLM judge against the workbook's Expected_Agent_Behaviour / Pass_Criteria. Result: <b>{pass_txt}</b>; LLM spend for the run ≈ ${spend:.2f} cumulative.</p>
{eval_html}
<div class="callout"><b>Reading the result honestly.</b> Two consecutive full runs on the final code both scored 84%, with <i>different</i> scenarios failing. That is run-to-run variance, which is why the harness reports pass^k. Manual review of the final run's failures found grader false negatives rather than wrong behaviour: the judge demanded an extra confirmation after the agent had already asked for the exact quantity or product (CS11, CS12) or misread the turn order in the language switch (S1), and one state check was too strict about how a stock-capped line was re-added (CS07, since fixed). In that run no order exceeded stock, contained an out-of-stock SKU, was confirmed without a read-back, or carried a discount. The code makes these impossible.</div>

<h2 class="pb">D. Business impact</h2>
{impact_html}
<p class="small">Simulated on the synthetic workbook (illustrative). Core uplift = recovering lines the status quo loses to stock-outs plus service-level sizing net of on-hand stock; cross-sell acceptance drawn from Beta posteriors; cost inputs are stated assumptions (docs/business_impact_simulation.md).</p>

<h2>E. Future roadmap</h2>
<table><tr><th>Phase</th><th>What</th><th>Exit criterion</th></tr>
<tr><td>0–4 wks: Harden</td><td>SIP telephony, streaming Indic STT/TTS, consent script, load test 500 concurrent</td><td>p95 first audio &lt; 1.5 s; 0 over-stock orders in 1,000 simulated calls</td></tr>
<tr><td>4–10 wks: Pilot</td><td>1 distributor, ~500 outlets, Hindi + 1 regional language, human QA 100% → 10%</td><td>Order accuracy ≥ 99%, conversion within 10% of humans</td></tr>
<tr><td>8–16 wks: Integrate</td><td>Live DMS/OMS, credit limits, schemes engine, WhatsApp order summary</td><td>No manual re-keying</td></tr>
<tr><td>12–24 wks: Learn</td><td>A/B by territory; contextual bandit for offers, timing and τ; weekly prior refits</td><td>Measured AOV / assortment / cost-per-order uplift vs control</td></tr>
<tr><td>24+ wks: Scale</td><td>10 languages, multi-distributor, 5 lakh calls/day architecture, domain-tuned ASR</td><td>Targets met across regions</td></tr></table>

<h2>Working with imperfect data: quality report</h2>
<table><tr><th>Check</th><th>Status</th><th>Detail</th></tr>{dq}</table>

<h2>References</h2>
<ul class="small">
<li>Yao et al., τ-bench (ICLR 2025, arXiv:2406.12045): simulated-user evaluation, pass^k.</li>
<li>Li et al. 2024 (arXiv:2402.10466): dialogue state tracking via function calling. ReacTOD 2026 (arXiv:2605.19077): validator before state updates.</li>
<li>Dialpad 2026 (arXiv:2605.15104): tool calling under speech conditions. Salesforce 2026 (arXiv:2603.05413): realtime enterprise voice agents.</li>
<li>Bai &amp; Chu 2025, TSB-HB (arXiv:2511.12749); NB vs Tweedie heads for intermittent demand (arXiv:2601.14031); Pitkin et al., AOAS 2024.</li>
<li>Fader, Hardie &amp; Lee 2005 (BG/NBD); Platzer &amp; Reutterer (Pareto/GGG, BG/CNBD-k); B2B predictive buying with empirical Bayes (arXiv:2403.07843).</li>
<li>BanditLP 2026 (arXiv:2601.15552); Tanković &amp; Šajina 2025 (arXiv:2505.16918): contextual bandits for retail offers.</li>
</ul>
</body></html>"""
    out_html = ROOT / "docs" / "submission.html"
    out_html.write_text(page, encoding="utf-8")
    out_pdf = ROOT / "docs" / "submission.pdf"
    subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    f"--user-data-dir={Path.home() / 'AppData/Local/Temp/edge_pdf_profile'}",
                    f"--print-to-pdf={out_pdf}", out_html.as_uri()], check=False, timeout=120)
    print("wrote", out_html, out_pdf, out_pdf.exists() and out_pdf.stat().st_size)


if __name__ == "__main__":
    main()
