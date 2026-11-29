"""Order state machine + deterministic validator. Every change to the order goes through here.

Guarantees: known SKU only; quantities in whole selling units; never above distributor stock;
box/case quantities never guessed; unusual quantities re-confirmed; confirmation only after the
current order has been read back in full.
"""
import uuid
from dataclasses import dataclass, field
from datetime import datetime

from app.data.repository import Repository
from app.integration.schemas import OrderLine, OrderRecord
from app.intelligence.demand import DemandModel
from app.nlu.quantity import to_selling_units


@dataclass
class Line:
    sku: str
    qty: int
    source: str
    recommended_units: int | None = None


@dataclass
class OrderState:
    repo: Repository
    demand: DemandModel
    retailer_id: str
    call_id: str
    lines: dict[str, Line] = field(default_factory=dict)
    changes: list[dict] = field(default_factory=list)
    identity: str = "unverified"
    readback_signature: tuple | None = None
    readback_text: str = ""
    confirmed: OrderRecord | None = None
    recommended: dict[str, int] = field(default_factory=dict)
    recommender: object = None

    # ---------- helpers ----------
    @property
    def retailer(self):
        return self.repo.retailer(self.retailer_id)

    def signature(self) -> tuple:
        return tuple(sorted((s, l.qty) for s, l in self.lines.items()))

    def _resolve_sku(self, sku: str):
        try:
            return self.repo.product(sku), None
        except KeyError:
            return None, {"ok": False, "error": "UNKNOWN_SKU",
                          "message": f"SKU '{sku}' is not in the catalogue. Use search_products first."}

    # ---------- mutations ----------
    def apply(self, action: str, sku: str, quantity: float, unit: str, source: str,
              confirmed_unusual_quantity: bool = False) -> dict:
        if self.confirmed:
            return {"ok": False, "error": "ORDER_ALREADY_CONFIRMED",
                    "message": "The order is already placed. Any change needs a new order or a human rep."}
        product, err = self._resolve_sku(sku)
        if err:
            return err
        sku = product.sku
        if action == "remove":
            if sku in self.lines:
                del self.lines[sku]
                self.readback_signature = None
                self.changes.append({"action": "remove", "sku": sku})
            return {"ok": True, "removed": sku, "cart": self.cart()}

        conv = to_selling_units(quantity, unit, product)
        if not conv.ok:
            return {"ok": False, "error": "NEEDS_CLARIFICATION", "message": conv.note,
                    "product": product.label}
        units = conv.units
        if action == "add" and sku in self.lines:
            units += self.lines[sku].qty
        if units < product.moq:
            return {"ok": False, "error": "BELOW_MOQ", "message": f"Minimum order is {product.moq} units."}

        stock = self.repo.stock_for_retailer(self.retailer_id, sku)
        if stock["available_units"] <= 0:
            subs = self.recommender.substitutes(self.retailer_id, sku) if self.recommender else []
            return {"ok": False, "error": "OUT_OF_STOCK", "product": product.label,
                    "message": f"{product.label} is out of stock at distributor {stock['distributor_id']}. "
                               "Do not add it. Offer one relevant in-stock alternative without pressure.",
                    "substitutes": subs}
        if units > stock["available_units"]:
            return {"ok": False, "error": "EXCEEDS_STOCK", "product": product.label,
                    "requested_units": units, "available_units": stock["available_units"],
                    "message": f"Only {stock['available_units']} units available. Tell the retailer and ask "
                               "whether to take the available quantity (rest as a follow-up) or change it."}

        anomaly = self.demand.anomaly(self.retailer_id, sku, units)
        if anomaly["flag"] and not confirmed_unusual_quantity:
            return {"ok": False, "error": "UNUSUAL_QUANTITY", "product": product.label,
                    "requested_units": units, "typical_units": anomaly["typical_units"],
                    "tail_probability": anomaly["tail_prob"],
                    "message": "This is far above the retailer's usual order (possible mis-hearing). Repeat the "
                               "number back and ask them to confirm; if confirmed, call again with "
                               "confirmed_unusual_quantity=true."}

        prev = self.lines.get(sku)
        self.lines[sku] = Line(sku, units, prev.source if prev and source == "retailer_request" else source,
                               self.recommended.get(sku))
        self.readback_signature = None
        self.changes.append({"action": action, "sku": sku, "units": units, "note": conv.note})
        warn = []
        if stock["stock_status"].lower().startswith("low"):
            warn.append(f"Low stock at distributor ({stock['available_units']} units)")
        return {"ok": True, "line": self._line_dict(sku), "conversion_note": conv.note, "warnings": warn,
                "cart": self.cart()}

    # ---------- views ----------
    def _line_dict(self, sku: str) -> dict:
        l, p = self.lines[sku], self.repo.product(sku)
        return {"sku": sku, "product": p.label, "qty_units": l.qty, "selling_unit": p.selling_unit,
                "unit_price_inr": p.price, "line_value_inr": round(l.qty * p.price, 2), "source": l.source}

    def cart(self) -> dict:
        lines = [self._line_dict(s) for s in self.lines]
        return {"lines": lines, "total_units": sum(l["qty_units"] for l in lines),
                "order_value_inr": round(sum(l["line_value_inr"] for l in lines), 2)}

    def summary(self, mark_readback: bool = True) -> dict:
        cart = self.cart()
        if not cart["lines"]:
            return {"ok": False, "error": "EMPTY_ORDER", "message": "No lines in the order yet."}
        text = "; ".join(f"{l['product']} x {l['qty_units']} ({l['selling_unit']})" for l in cart["lines"])
        text += f". Total ₹{cart['order_value_inr']:,.0f} at distributor billing price"
        if mark_readback:
            self.readback_signature = self.signature()
            self.readback_text = text
        return {"ok": True, **cart, "readback_text": text,
                "instruction": "Read back EVERY line and the total in the retailer's language, then ask for "
                               "explicit confirmation. Only call confirm_order after a clear yes."}

    def confirm(self, utterance: str, language: str) -> dict:
        if not self.lines:
            return {"ok": False, "error": "EMPTY_ORDER", "message": "Nothing to confirm."}
        if self.readback_signature != self.signature():
            return {"ok": False, "error": "READBACK_REQUIRED",
                    "message": "The order changed (or was never read back). Call get_order_summary, read the "
                               "full order back and get a fresh explicit confirmation."}
        if self.confirmed:
            return {"ok": True, "already_confirmed": True, "order_id": self.confirmed.order_id}
        r = self.retailer
        now = datetime.now().astimezone()
        lines = []
        for s, l in self.lines.items():
            p = self.repo.product(s)
            lines.append(OrderLine(sku=s, product_name=p.name, brand=p.brand, pack_size=p.pack_size,
                                   qty_units=l.qty, selling_unit=p.selling_unit, unit_billing_price_inr=p.price,
                                   line_value_inr=round(l.qty * p.price, 2), mrp_inr=p.mrp, source=l.source,
                                   recommended_units=l.recommended_units))
        stock_date = self.repo.stock(r.distributor_id, lines[0].sku)["last_updated"]
        self.confirmed = OrderRecord(
            order_id=f"ORD-{now:%Y%m%d}-{r.retailer_id}-{uuid.uuid4().hex[:6].upper()}",
            call_id=self.call_id, retailer_id=r.retailer_id, retailer_name=r.name,
            distributor_id=r.distributor_id, created_at=now, language=language, lines=lines,
            total_units=sum(l.qty_units for l in lines),
            order_value_inr=round(sum(l.line_value_inr for l in lines), 2),
            confirmation_status="CONFIRMED", confirmation_utterance=utterance, readback_text=self.readback_text,
            cross_sell_lines=sum(1 for l in lines if l.source in ("cross_sell", "upsell")),
            stock_validated_at=stock_date,
        )
        return {"ok": True, "order": self.confirmed}
