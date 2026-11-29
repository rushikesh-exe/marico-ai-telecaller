"""Scripted live call (fixed retailer lines) to check the agent end to end at minimal cost.

python scripts/live_smoke.py R003 "line 1" "line 2" ...
"""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.agent.orchestrator import CallSession  # noqa: E402
from app.engine import get_engine  # noqa: E402
from app.spend import ledger  # noqa: E402

DEFAULT = [
    "Haan ji, main hi bol raha hoon. Bataiye.",
    "Parachute 500 ml ka stock kam hai, 12 piece bhej do.",
    "Aur Saffola Gold 1 litre, 10 litre bhej dena.",
    "Nahi, abhi aur kuch nahi chahiye.",
    "Haan sahi hai, confirm kar do.",
    "Theek hai, dhanyavaad.",
]


async def main(rid: str, lines: list[str]):
    s = CallSession(get_engine(), rid)
    start = ledger.total

    async def drive(gen):
        async for ev in gen:
            if ev["type"] == "tool":
                print(f"   [tool] {ev['name']} {json.dumps(ev['input'], ensure_ascii=False)} -> "
                      f"{json.dumps(ev['result'], ensure_ascii=False, default=str)[:160]}")
            elif ev["type"] == "agent_done":
                print(f"AGENT ({ev['lang']}, ttft {ev['first_token_s']}s, turn {ev['turn_s']}s): {ev['text']}")
            elif ev["type"] == "error":
                print("ERROR:", ev["message"])

    await drive(s.start())
    for line in lines:
        if s.ended:
            break
        print(f"\nRETAILER: {line}")
        await drive(s.user_turn(line))
    print("\nOUTCOME:", s.outcome, "| order:", s.order.order_id if s.order else None,
          "| value:", s.order.order_value_inr if s.order else 0)
    if s.order:
        print(json.dumps({l.sku: l.qty_units for l in s.order.lines}))
    print(f"SPEND this call ${ledger.total - start:.4f} | total ${ledger.total:.4f} of cap ${ledger.cap:.2f}")


if __name__ == "__main__":
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf-8")
    rid = sys.argv[1] if len(sys.argv) > 1 else "R003"
    asyncio.run(main(rid, sys.argv[2:] or DEFAULT))
