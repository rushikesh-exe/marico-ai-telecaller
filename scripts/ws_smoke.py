"""End-to-end check of the browser path: WebSocket call to the running server (same messages the console
sends), plus the origin guard. python scripts/ws_smoke.py  (server must be running on :8000)"""
import asyncio
import json
import sys

import websockets

URL = "ws://127.0.0.1:8000/ws/call/R003"
TURNS = ["Haan ji, bataiye.", "Parachute 500 ml ke 12 piece bhej do.", "Nahi, bas itna hi.",
         "Haan, confirm kar do.", "Dhanyavaad."]


async def call():
    async with websockets.connect(URL, origin="http://127.0.0.1:8000") as ws:
        async def until_turn_end():
            while True:
                ev = json.loads(await ws.recv())
                if ev["type"] == "agent_done":
                    print(f"  SAATHI ({ev['lang']}, {ev['turn_s']}s): {ev['text']}")
                    return ev
                if ev["type"] == "tool":
                    print(f"    [tool] {ev['name']} ok={ev['result'].get('ok', True)}")
                if ev["type"] == "error":
                    print("  ERROR:", ev["message"])
                    return ev
                if ev["type"] == "call_started":
                    print(f"  connected: {ev['call_id']} → {ev['retailer']['name']}")
        await until_turn_end()
        last_state = None
        for t in TURNS:
            print(f"  RETAILER: {t}")
            await ws.send(json.dumps({"type": "user", "text": t, "confidence": 0.92}))
            while True:
                ev = json.loads(await ws.recv())
                if ev["type"] == "state":
                    last_state = ev["state"]
                if ev["type"] == "tool":
                    print(f"    [tool] {ev['name']} ok={ev['result'].get('ok', True)}")
                if ev["type"] == "agent_done":
                    print(f"  SAATHI ({ev['lang']}, {ev['turn_s']}s): {ev['text']}")
                if ev["type"] == "call_ended":
                    last_state = ev["state"]
                    break
                if ev["type"] == "agent_done":
                    try:
                        ev2 = json.loads(await asyncio.wait_for(ws.recv(), timeout=1.5))
                        if ev2["type"] == "state":
                            last_state = ev2["state"]
                        if ev2["type"] == "call_ended":
                            last_state = ev2["state"]
                            break
                    except asyncio.TimeoutError:
                        pass
                    break
            if last_state and last_state.get("ended"):
                break
        o = (last_state or {}).get("order")
        print("RESULT: outcome", (last_state or {}).get("outcome"), "| order",
              {l["sku"]: l["qty_units"] for l in o["lines"]} if o else None,
              "| value", o["order_value_inr"] if o else None)


async def origin_guard():
    try:
        async with websockets.connect(URL, origin="https://evil.example.com") as ws:
            await ws.recv()
            print("ORIGIN GUARD: FAILED (connection accepted)")
    except Exception as e:
        print("ORIGIN GUARD: OK (foreign origin rejected:", type(e).__name__ + ")")


if __name__ == "__main__":
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(origin_guard())
    asyncio.run(call())
