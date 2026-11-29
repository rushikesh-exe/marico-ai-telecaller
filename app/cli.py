"""Text-mode call simulator: python -m app.cli --retailer R003"""
import argparse
import asyncio
import json
import sys

from app.agent.orchestrator import CallSession
from app.engine import get_engine


async def run(retailer_id: str, show_tools: bool):
    engine = get_engine()
    s = CallSession(engine, retailer_id)
    r = s.retailer
    print(f"\n=== Calling {r.retailer_id} {r.name} ({r.city}, {r.language}) — {s.call_id} ===\n")

    async def drive(gen):
        async for ev in gen:
            if ev["type"] == "agent_delta":
                print(ev["text"], end="", flush=True)
            elif ev["type"] == "tool" and show_tools:
                print(f"\n   [tool] {ev['name']}({json.dumps(ev['input'], ensure_ascii=False)}) -> "
                      f"{json.dumps(ev['result'], ensure_ascii=False, default=str)[:300]}")
            elif ev["type"] == "agent_done":
                print(f"\n   ({ev['lang']}, first token {ev['first_token_s']}s, turn {ev['turn_s']}s)\n")
            elif ev["type"] == "error":
                print(f"\n!! {ev['message']}")

    print("Saathi: ", end="")
    await drive(s.start())
    while not s.ended:
        try:
            text = input("Retailer> ")
        except (EOFError, KeyboardInterrupt):
            break
        if not text.strip():
            continue
        if text.strip() == "/state":
            print(json.dumps(s.snapshot(), indent=2, ensure_ascii=False, default=str))
            continue
        conf = None
        if text.startswith("/lowconf "):
            text, conf = text[len("/lowconf "):], 0.35
        print("Saathi: ", end="")
        await drive(s.user_turn(text, conf))
    if s.order:
        print("\n=== ORDER RECORD (sent to OMS) ===")
        print(s.order.model_dump_json(indent=2))
    print(f"\nOutcome: {s.outcome}  |  call log: outputs/call_logs/{s.call_id}.json")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--retailer", default="R003")
    ap.add_argument("--quiet", action="store_true", help="hide tool calls")
    a = ap.parse_args()
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(run(a.retailer, not a.quiet))


if __name__ == "__main__":
    main()
