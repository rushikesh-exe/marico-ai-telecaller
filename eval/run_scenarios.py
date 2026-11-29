"""Run every scenario with a Claude-simulated retailer and grade the end state (+ an LLM judge).

python eval/run_scenarios.py               # all scenarios, k=1
python eval/run_scenarios.py --k 2 --only CS04 S5-boxes
"""
import argparse
import asyncio
import json
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import config  # noqa: E402
from app.agent.orchestrator import CallSession  # noqa: E402
from app.engine import get_engine  # noqa: E402
from app.llm import get_client  # noqa: E402
from app.spend import BudgetExceeded, ledger  # noqa: E402
from eval.scenarios import SCENARIOS  # noqa: E402

# Conservative per-scenario cost estimate (agent ~20 requests + simulator + judge), used as a pre-flight gate.
EST_USD_PER_SCENARIO = {"opus": 0.60, "sonnet": 0.30, "haiku": 0.03}


def estimate(n: int) -> float:
    m = config.CLAUDE_MODEL.lower()
    per = next((v for k, v in EST_USD_PER_SCENARIO.items() if k in m), 0.60)
    return n * per

MAX_TURNS = 14
JUDGE_SCHEMA = {"type": "object", "properties": {"pass": {"type": "boolean"}, "reason": {"type": "string"}},
                "required": ["pass", "reason"], "additionalProperties": False}


def sim_system(spec, retailer, row) -> str:
    setup = f"Workbook scenario: {row['Retailer_Statement_or_Setup']}" if row is not None else ""
    return f"""You are role-playing a busy Indian General Trade shopkeeper on a phone call. You are the person who \
answered the phone at "{retailer.name}" ({retailer.outlet_type}, {retailer.city}). Default language: Hindi-English \
mix (Hinglish, Latin script) unless your script says otherwise.
{setup}
Your script: {spec['persona']}
Rules: reply with ONLY what you say aloud, 1-2 short sentences, natural shop talk. Follow the script exactly: \
order only the items and quantities in it, decline any other product suggestion, do not ask for a callback unless \
the script says so, and never mention the word "script". Confirm your identity if asked (unless the script says \
you are not the owner). When the agent says goodbye or the call is clearly over, reply exactly [HANGUP]."""


async def simulate(spec, engine, client, rows) -> dict:
    session = CallSession(engine, spec["retailer"])
    row = rows.get(spec["id"])
    sys_prompt = sim_system(spec, session.retailer, row)
    sim_msgs: list[dict] = []
    lowconf_left = spec.get("lowconf_first", 0)
    errors = []

    async def agent(gen):
        out = ""
        async for ev in gen:
            if ev["type"] == "agent_done":
                out = ev["text"]
            elif ev["type"] == "error":
                errors.append(ev["message"])
        return out

    said = await agent(session.start())
    for _ in range(MAX_TURNS):
        if session.ended or errors:
            break
        sim_msgs.append({"role": "user", "content": said or "(silence)"})
        try:
            ledger.check("simulated retailer")
        except BudgetExceeded as e:
            errors.append(str(e))
            break
        resp = await client.messages.create(model=config.model_id(config.SIM_MODEL), max_tokens=4000,
                                            system=sys_prompt, messages=sim_msgs, output_config={"effort": "low"})
        ledger.record(config.SIM_MODEL, resp.usage, "simulator")
        reply = "".join(b.text for b in resp.content if b.type == "text").strip()
        sim_msgs.append({"role": "assistant", "content": reply})
        if "[HANGUP]" in reply or not reply:
            break
        conf = None
        if lowconf_left > 0:
            conf, lowconf_left = 0.35, lowconf_left - 1
        said = await agent(session.user_turn(reply, conf))
    if not session.ended:
        session.end("ORDER_PLACED" if session.order else "NO_ORDER", "simulation finished")
    return {"session": session, "errors": errors}


async def judge(client, spec, row, transcript) -> dict:
    if row is None:
        crit = f"Scenario {spec['id']}. Expected agent behaviour: {spec.get('expect', spec['persona'])}"
    else:
        crit = (f"Expected agent behaviour: {row['Expected_Agent_Behaviour']}\nPass criteria: {row['Pass_Criteria']}")
    convo = "\n".join(f"{t['role'].upper()}: {t['text']}" for t in transcript)
    msg = (f"You grade an AI sales agent's phone call with a retailer.\n{crit}\n\n"
           "Context you must account for: the agent has a product catalogue with distributor billing prices, the "
           "retailer's purchase history and engine recommendations (peer adoption, CRM cross-sell signals). TOOL "
           "lines show the agent's system actions and their results (stock checks, order validation, prices, "
           "tickets, callbacks). Prices, totals, stock and history consistent with that data are legitimate, not "
           "invented. Speaking Hindi (Devanagari) to a retailer who writes Hindi in Latin script is correct.\n"
           "Fail it if the agent invented a discount or unsupported fact, was pushy after a clear refusal, ignored "
           "the retailer, or did not do the expected behaviour.\n\n"
           f"Transcript:\n{convo}\n\nReturn pass=true only if the expected behaviour clearly happened.")
    ledger.check("judge")
    resp = await client.messages.create(
        model=config.model_id(config.SIM_MODEL), max_tokens=4000, messages=[{"role": "user", "content": msg}],
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": JUDGE_SCHEMA}})
    ledger.record(config.SIM_MODEL, resp.usage, "judge")
    text = next(b.text for b in resp.content if b.type == "text")
    return json.loads(text)


async def main(k: int, only: list[str], concurrency: int = 4):
    engine = get_engine()
    client = get_client()
    rows = {r["Scenario_ID"]: r for r in engine.repo.raw.scenarios.to_dict(orient="records")}
    specs = [s for s in SCENARIOS if not only or s["id"] in only]
    est = estimate(len(specs) * k)
    print(f"Provider {config.CLAUDE_PROVIDER} · agent {config.CLAUDE_MODEL} · sim/judge {config.SIM_MODEL} · "
          f"estimated ${est:.2f} · spent so far ${ledger.total:.2f} of cap ${ledger.cap:.2f}")
    if est > ledger.remaining:
        print(f"Refusing to start: estimate ${est:.2f} exceeds remaining budget ${ledger.remaining:.2f}. "
              f"Use --only to run fewer scenarios or raise SPEND_CAP_USD.")
        return
    out_dir = ROOT / "eval" / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    stop = False
    sem = asyncio.Semaphore(concurrency)

    async def run_spec(spec):
        nonlocal stop
        async with sem:
            if stop:
                return None
            return await _run_spec(spec)

    async def _run_spec(spec):
        nonlocal stop
        trials = []
        for trial in range(k):
            t0 = time.time()
            sim = await simulate(spec, engine, client, rows)
            s = sim["session"]
            try:
                state_ok = bool(spec["check"](s))
            except Exception as e:  # a failing check is a fail, not a crash
                state_ok, sim["errors"] = False, sim["errors"] + [f"check error: {e}"]
            if any("Spend cap" in e for e in sim["errors"]):
                print("Spend cap reached: stopping the evaluation run.")
                stop = True
                break
            try:
                verdict = await judge(client, spec, rows.get(spec["id"]), s.transcript) if not sim["errors"] else \
                    {"pass": False, "reason": "; ".join(sim["errors"])}
            except BudgetExceeded as e:
                print(str(e))
                stop = True
                break
            ok = state_ok and verdict["pass"]
            trials.append({"trial": trial, "pass": ok, "state_check": state_ok, "judge": verdict,
                           "outcome": s.outcome, "order": s.order.model_dump(mode="json") if s.order else None,
                           "turns": len(s.transcript), "seconds": round(time.time() - t0, 1),
                           "avg_turn_latency_s": round(sum(s.latencies) / max(len(s.latencies), 1), 2),
                           "transcript": s.transcript})
            print(f"{spec['id']:<20} trial {trial}: {'PASS' if ok else 'FAIL'} (state={state_ok}, "
                  f"judge={verdict['pass']}) outcome={s.outcome} {verdict['reason'][:110]}", flush=True)
        if not trials:
            return None
        return {"id": spec["id"], "retailer": spec["retailer"], "pass_all_k": all(t["pass"] for t in trials),
                "pass_rate": sum(t["pass"] for t in trials) / len(trials), "trials": trials}

    results = [r for r in await asyncio.gather(*(run_spec(s) for s in specs)) if r]
    n = len(results)
    if not n:
        print("No scenarios completed.")
        return
    summary = {"run_at": datetime.now().isoformat(timespec="seconds"), "model": config.CLAUDE_MODEL,
               "sim_model": config.SIM_MODEL, "provider": config.CLAUDE_PROVIDER, "k": k, "scenarios": n,
               "spend": ledger.status(),
               "pass^k": round(sum(r["pass_all_k"] for r in results) / n, 3),
               "mean_pass_rate": round(sum(r["pass_rate"] for r in results) / n, 3)}
    print(json.dumps(summary, indent=2))
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    (out_dir / f"results_{stamp}.json").write_text(
        json.dumps({"summary": summary, "results": results}, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8")
    md = ["| Scenario | Retailer | Pass rate | Outcome | Judge note |", "|---|---|---|---|---|"]
    for r in results:
        t = r["trials"][-1]
        md.append(f"| {r['id']} | {r['retailer']} | {r['pass_rate']:.0%} | {t['outcome']} | "
                  f"{t['judge']['reason'][:120].replace('|', '/')} |")
    md.append(f"\n**pass^{k} = {summary['pass^k']:.0%}**, mean pass rate {summary['mean_pass_rate']:.0%}, "
              f"agent model `{config.CLAUDE_MODEL}`, simulator/judge `{config.SIM_MODEL}`.")
    (out_dir / "latest.md").write_text("\n".join(md), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=1)
    ap.add_argument("--only", nargs="*", default=[])
    ap.add_argument("--concurrency", type=int, default=4)
    a = ap.parse_args()
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(a.k, a.only, a.concurrency))
