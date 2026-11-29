"""FastAPI app: call console, WebSocket call channel, engine APIs and a mock distributor OMS."""
import logging
import os
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import config
from app.agent.orchestrator import CallSession
from app.engine import get_engine
from app.integration.schemas import OrderRecord
from app.spend import BudgetExceeded, ledger

logging.basicConfig(level=logging.INFO)
app = FastAPI(title="Marico Saathi: AI Telecalling Agent")
app.mount("/static", StaticFiles(directory=config.WEB_DIR), name="static")


@app.on_event("startup")
def _warm():
    get_engine()


@app.get("/")
def index():
    return FileResponse(config.WEB_DIR / "index.html")


@app.get("/api/health")
def health():
    e = get_engine()
    return {"model": config.CLAUDE_MODEL, "effort": config.CLAUDE_EFFORT, "provider": config.CLAUDE_PROVIDER,
            "as_of": str(e.repo.as_of.date()), "spend": ledger.status(),
            "retailers": len(e.repo.retailers), "skus": len(e.repo.products)}


@app.get("/api/queue")
def queue():
    return get_engine().scheduler.queue()


@app.get("/api/retailers/{rid}")
def retailer(rid: str):
    e = get_engine()
    try:
        r = e.repo.retailer(rid)
    except KeyError:
        raise HTTPException(404, "unknown retailer")
    hist = e.repo.history(rid)
    return {"retailer": r.to_dict(), "plan": e.scheduler.plan(rid).to_dict(),
            "recommendations": e.recommender.recommend(rid),
            "history": hist.drop(columns=["Transaction_ID"], errors="ignore").to_dict(orient="records")}


@app.post("/api/prewarm/{rid}")
async def prewarm(rid: str):
    e = get_engine()
    try:
        if e.repo.retailer(rid).do_not_call:
            return {"ok": False, "error": "do-not-call"}
        return await CallSession(e, rid).prewarm()
    except KeyError:
        raise HTTPException(404, "unknown retailer")
    except BudgetExceeded as ex:
        return {"ok": False, "error": str(ex)}


@app.get("/api/data-quality")
def data_quality():
    return get_engine().quality


@app.get("/api/products")
def products():
    return [p.to_dict() for p in get_engine().repo.products.values()]


@app.post("/oms/orders")
def oms_submit(order: OrderRecord):
    return get_engine().oms.submit(order)


@app.get("/oms/orders")
def oms_list():
    return get_engine().oms.list_orders()


ALLOWED_ORIGINS = {o.strip() for o in os.getenv(
    "ALLOWED_ORIGINS", "http://127.0.0.1:8000,http://localhost:8000").split(",") if o.strip()}


@app.websocket("/ws/call/{rid}")
async def call(ws: WebSocket, rid: str):
    # Browsers don't apply CORS to WebSockets: without this check any website open in the same
    # browser could drive calls against this server and spend the operator's API credits.
    origin = ws.headers.get("origin")
    same_origin = origin is not None and urlparse(origin).netloc == ws.headers.get("host")
    if origin is not None and not same_origin and origin not in ALLOWED_ORIGINS:
        await ws.close(code=1008)
        return
    await ws.accept()
    e = get_engine()
    try:
        session = CallSession(e, rid)
    except KeyError:
        await ws.send_json({"type": "error", "message": f"Unknown retailer {rid}"})
        await ws.close()
        return
    r = session.retailer
    if r.do_not_call:
        await ws.send_json({"type": "error", "message": f"{r.name} is on the do-not-call list. Call blocked."})
        await ws.close()
        return
    await ws.send_json({"type": "call_started", "call_id": session.call_id, "retailer": r.to_dict(),
                        "model": config.CLAUDE_MODEL, "state": session.snapshot()})
    try:
        async for ev in session.start():
            await ws.send_json(ev)
        while True:
            msg = await ws.receive_json()
            if msg.get("type") == "user" and msg.get("text", "").strip():
                async for ev in session.user_turn(msg["text"], msg.get("confidence")):
                    await ws.send_json(ev)
                if session.ended:
                    await ws.send_json({"type": "call_ended", "outcome": session.outcome,
                                        "state": session.snapshot()})
            elif msg.get("type") == "hangup":
                if not session.ended:
                    session.end("NO_ORDER" if not session.order else "ORDER_PLACED", "Retailer hung up")
                await ws.send_json({"type": "call_ended", "outcome": session.outcome, "state": session.snapshot()})
                break
    except WebSocketDisconnect:
        if not session.ended:
            session.end("DISCONNECTED", "Connection dropped")
