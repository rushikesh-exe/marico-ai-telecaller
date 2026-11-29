"""Claude tool definitions (strict JSON schemas) and their deterministic handlers."""
import json
from datetime import datetime

from app.agent.order_state import OrderState
from app.engine import Engine
from app.intelligence.escalation import EscalationSignals
from app.nlu import product_matcher


def _tool(name: str, description: str, props: dict) -> dict:
    return {"name": name, "description": description, "strict": True,
            "input_schema": {"type": "object", "properties": props, "required": list(props),
                             "additionalProperties": False}}


S = {"type": "string"}
TOOLS = [
    _tool("verify_identity",
          "Record whether the person on the phone is the named retailer (owner/manager). Call before "
          "discussing any purchase history, prices or order. wrong_person => disclose nothing and end politely.",
          {"status": {"type": "string", "enum": ["confirmed", "wrong_person", "unsure"]}, "note": S}),
    _tool("search_products",
          "Find catalogue SKUs from the retailer's words (Hinglish/brand/pack). Returns candidates and whether "
          "the request is ambiguous. If ambiguous, ask which pack size/product before adding.",
          {"query": S}),
    _tool("check_stock",
          "Stock of one SKU at the retailer's mapped distributor (Retailer_Master -> Distributor_Inventory).",
          {"sku": S}),
    _tool("get_recommendations",
          "Engine output: replenishment quantities (Negative Binomial quantile), cross-sell candidates "
          "(Beta-Binomial peer adoption) and upsell. Use to personalise suggestions.", {}),
    _tool("update_order",
          "Add, set or remove an order line. 'add' = new line or increase; 'set' = replace with the final "
          "quantity (use when the retailer changes a number); 'remove' = delete the line. Pass the quantity "
          "and unit exactly as the retailer said it (e.g. 2 + dozen, 10 + litre, 3 + box); the system converts "
          "and validates (stock cap, units, unusual quantity). Never guess box/case sizes.",
          {"action": {"type": "string", "enum": ["add", "set", "remove"]},
           "sku": S,
           "quantity": {"type": "number"},
           "unit": {"type": "string", "enum": ["piece", "dozen", "box", "litre", "kg", "ml", "g"]},
           "source": {"type": "string",
                      "enum": ["retailer_request", "recommendation", "cross_sell", "upsell", "substitute"]},
           "retailer_words": S,
           "confirmed_unusual_quantity": {"type": "boolean"}}),
    _tool("get_order_summary",
          "Current order with line values and total. Call immediately before reading the order back; it "
          "marks the read-back. After any change you must call it again and re-read the full order.", {}),
    _tool("confirm_order",
          "Finalise the order ONLY after you read back the full current order and the retailer clearly said "
          "yes. Generates the structured order record and sends it to the distributor OMS.",
          {"retailer_confirmation": S}),
    _tool("schedule_callback",
          "Book a callback when the retailer is busy, wants time, or prefers to talk later. Use their words "
          "for the time; give HH:MM 24h if known else empty string.",
          {"requested_time_text": S, "callback_time_24h": S,
           "reason": {"type": "string", "enum": ["busy", "check_stock_first", "not_now", "wants_human", "other"]},
           "notes": S}),
    _tool("log_complaint",
          "Record a complaint about a previous order/delivery/product. Returns a ticket id to share.",
          {"category": {"type": "string", "enum": ["wrong_quantity", "wrong_product", "damaged", "late_delivery",
                                                   "billing_pricing", "quality", "other"]},
           "description": S, "related_sku": S}),
    _tool("escalate_to_human",
          "Hand the retailer to a human sales representative (callback by a person).",
          {"trigger": {"type": "string", "enum": ["human_requested", "complaint_money_quality", "abuse_or_anger",
                                                  "policy_exception", "repeated_misunderstanding", "stock_dispute",
                                                  "other"]},
           "summary": S}),
    _tool("record_offer_response",
          "Record the retailer's response to a cross-sell/upsell suggestion (feeds the learning loop).",
          {"sku": S, "response": {"type": "string", "enum": ["accepted", "declined", "deferred"]}}),
    _tool("record_do_not_call",
          "The retailer asked not to be called again. Record it, apologise and end the call.",
          {"retailer_words": S}),
    _tool("log_market_insight",
          "Record useful market intelligence (competitor promotion, demand signal, new product ask).",
          {"insight": S, "competitor": S, "sku": S}),
    _tool("end_call",
          "Close the call with its outcome. Call this before your final goodbye sentence.",
          {"outcome": {"type": "string", "enum": ["ORDER_PLACED", "NO_ORDER", "CALLBACK_SCHEDULED", "ESCALATED",
                                                  "WRONG_PERSON", "DO_NOT_CALL"]},
           "summary": S}),
]


class ToolExecutor:
    def __init__(self, engine: Engine, state: OrderState, session):
        self.engine, self.state, self.session = engine, state, session
        self.signals = EscalationSignals()

    def execute(self, name: str, args: dict) -> dict:
        handler = getattr(self, f"t_{name}", None)
        if handler is None:
            return {"ok": False, "error": "UNKNOWN_TOOL"}
        try:
            return handler(**args)
        except TypeError as e:
            return {"ok": False, "error": "BAD_ARGUMENTS", "message": str(e)}
        except KeyError as e:
            return {"ok": False, "error": "NOT_FOUND", "message": str(e)}

    # ----- identity & discovery -----
    def t_verify_identity(self, status: str, note: str = "") -> dict:
        self.state.identity = status
        if status == "wrong_person":
            return {"ok": True, "instruction": "Apologise, do NOT share any retailer details, and end the call "
                                               "with outcome WRONG_PERSON."}
        return {"ok": True, "identity": status}

    def t_search_products(self, query: str) -> dict:
        res = product_matcher.search(self.engine.repo, query)
        for c in res["candidates"]:
            st = self.engine.repo.stock_for_retailer(self.state.retailer_id, c["sku"])
            c["available_units"], c["stock_status"] = st["available_units"], st["stock_status"]
        return res

    def t_check_stock(self, sku: str) -> dict:
        p = self.engine.repo.product(sku)
        st = self.engine.repo.stock_for_retailer(self.state.retailer_id, p.sku)
        out = {"ok": True, "product": p.label, **st}
        if st["available_units"] <= 0:
            out["substitutes"] = self.engine.recommender.substitutes(self.state.retailer_id, p.sku)
        return out

    def t_get_recommendations(self) -> dict:
        rec = self.engine.recommender.recommend(self.state.retailer_id)
        for item in rec["replenish"]:
            self.state.recommended[item["sku"]] = item["recommended_units"]
        return rec

    # ----- order -----
    def t_update_order(self, action: str, sku: str, quantity: float, unit: str, source: str,
                       retailer_words: str, confirmed_unusual_quantity: bool) -> dict:
        res = self.state.apply(action, sku, quantity, unit, source, confirmed_unusual_quantity)
        if res.get("error") == "NEEDS_CLARIFICATION":
            self.signals.clarification_turns += 1
        if res.get("error") == "EXCEEDS_STOCK":
            self.session.events.append({"type": "stock_constraint", "sku": sku})
        return res

    def t_get_order_summary(self) -> dict:
        return self.state.summary(mark_readback=True)

    def t_confirm_order(self, retailer_confirmation: str) -> dict:
        res = self.state.confirm(retailer_confirmation, self.session.current_language)
        if not res.get("ok") or res.get("already_confirmed"):
            return res
        order = res["order"]
        ack = self.engine.oms.submit(order)
        self.session.order = order
        return {"ok": True, "order_id": order.order_id, "order_value_inr": order.order_value_inr,
                "total_units": order.total_units, "oms": ack,
                "instruction": "Tell the retailer the order is placed with the distributor and thank them."}

    # ----- exceptions -----
    def t_schedule_callback(self, requested_time_text: str, callback_time_24h: str, reason: str, notes: str) -> dict:
        r = self.engine.repo.retailer(self.state.retailer_id)
        slot = callback_time_24h or r.calling_window.split("-")[0]
        self.session.callback = {"requested": requested_time_text, "time_24h": slot, "reason": reason,
                                 "notes": notes, "preferred_window": r.calling_window,
                                 "created_at": datetime.now().isoformat(timespec="seconds")}
        return {"ok": True, "callback": self.session.callback}

    def t_log_complaint(self, category: str, description: str, related_sku: str) -> dict:
        ticket = f"TKT-{self.state.call_id[-6:].upper()}-{len(self.session.complaints) + 1}"
        last = self.engine.repo.history(self.state.retailer_id)
        ref = None
        if related_sku and not last[last["SKU_ID"] == related_sku.upper()].empty:
            row = last[last["SKU_ID"] == related_sku.upper()].iloc[0]
            ref = {"sku": row["SKU_ID"], "last_order_date": str(row["Order_Date"]),
                   "last_order_units": int(row["Last_Order_Quantity_Units"])}
        self.session.complaints.append({"ticket": ticket, "category": category, "description": description,
                                        "related_order": ref})
        self.signals.complaint_open = True
        money = category in ("wrong_quantity", "wrong_product", "damaged", "billing_pricing", "quality")
        if money:
            self.signals.triggers.append("complaint_money_quality")
        decision = self.engine.escalation.evaluate(
            self.signals, self.engine.repo.retailer(self.state.retailer_id).typical_order_value)
        return {"ok": True, "ticket_id": ticket, "previous_order_reference": ref, "escalation_advice": decision,
                "instruction": ("Share the ticket id, say a human representative will follow up"
                                + (" (call escalate_to_human with complaint_money_quality)" if decision["escalate"] else "")
                                + ", then ask whether they still want to place today's order.")}

    def t_escalate_to_human(self, trigger: str, summary: str) -> dict:
        self.signals.triggers.append(trigger)
        decision = self.engine.escalation.evaluate(
            self.signals, self.engine.repo.retailer(self.state.retailer_id).typical_order_value)
        self.session.escalation = {"trigger": trigger, "summary": summary, "priority": decision["priority"],
                                   "decision": decision, "sla": "Sales representative call-back within 2 working hours"}
        return {"ok": True, "escalation": self.session.escalation}

    def t_record_offer_response(self, sku: str, response: str) -> dict:
        self.session.offers.append({"sku": sku, "response": response})
        declined = sum(1 for o in self.session.offers if o["response"] == "declined")
        return {"ok": True, "offers_made": len(self.session.offers),
                "instruction": "Stop cross-selling now." if declined or len(self.session.offers) >= 2 else ""}

    def t_record_do_not_call(self, retailer_words: str) -> dict:
        self.session.do_not_call = True
        return {"ok": True, "instruction": "Apologise, confirm they will not be called again, end the call."}

    def t_log_market_insight(self, insight: str, competitor: str, sku: str) -> dict:
        self.session.insights.append({"insight": insight, "competitor": competitor, "sku": sku})
        return {"ok": True}

    def t_end_call(self, outcome: str, summary: str) -> dict:
        self.session.end(outcome, summary)
        from app.agent.orchestrator import LANG_NAMES
        lang = LANG_NAMES.get(self.session.current_language, "the retailer's language")
        return {"ok": True, "instruction": f"If you have not already said goodbye in this turn, say one brief, warm "
                                           f"goodbye in {lang}; otherwise say nothing more."}


def tool_result_text(result: dict) -> str:
    return json.dumps(result, ensure_ascii=False, default=str)
