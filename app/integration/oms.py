"""Mock distributor OMS adapter: idempotent order submission + audit files (JSONL / CSV)."""
import csv
import json
import threading
from pathlib import Path

from app import config
from app.integration.schemas import CallOutcome, OrderRecord

CSV_FIELDS = ["order_id", "call_id", "created_at", "retailer_id", "retailer_name", "distributor_id", "sku",
              "product_name", "pack_size", "qty_units", "unit_billing_price_inr", "line_value_inr", "source",
              "order_value_inr", "confirmation_status"]


class OMS:
    def __init__(self, out_dir: Path | None = None):
        self.dir = Path(out_dir or config.OUTPUT_DIR)
        (self.dir / "call_logs").mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.orders: dict[str, dict] = {}
        jsonl = self.dir / "orders.jsonl"
        if jsonl.exists():
            for line in jsonl.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    rec = json.loads(line)
                    self.orders[rec["order_id"]] = rec

    def submit(self, order: OrderRecord) -> dict:
        with self._lock:
            if order.order_id in self.orders:
                return {"status": "DUPLICATE_IGNORED", "order_id": order.order_id}
            rec = json.loads(order.model_dump_json())
            self.orders[order.order_id] = rec
            with open(self.dir / "orders.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            csv_path = self.dir / "orders.csv"
            new = not csv_path.exists()
            with open(csv_path, "a", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=CSV_FIELDS)
                if new:
                    w.writeheader()
                for line in order.lines:
                    w.writerow({**{k: rec[k] for k in ["order_id", "call_id", "created_at", "retailer_id",
                                                       "retailer_name", "distributor_id", "order_value_inr",
                                                       "confirmation_status"]},
                                **line.model_dump(include={"sku", "product_name", "pack_size", "qty_units",
                                                           "unit_billing_price_inr", "line_value_inr", "source"})})
        return {"status": "ACCEPTED", "order_id": order.order_id, "oms_ref": f"OMS-{order.order_id[-12:]}"}

    def save_call(self, outcome: CallOutcome) -> Path:
        path = self.dir / "call_logs" / f"{outcome.call_id}.json"
        path.write_text(outcome.model_dump_json(indent=2), encoding="utf-8")
        for key, fname in [("callback", "callbacks.jsonl"), ("escalation", "escalations.jsonl")]:
            val = getattr(outcome, key)
            if val:
                with open(self.dir / fname, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"call_id": outcome.call_id, "retailer_id": outcome.retailer_id, **val},
                                       ensure_ascii=False, default=str) + "\n")
        for c in outcome.complaints:
            with open(self.dir / "complaints.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps({"call_id": outcome.call_id, "retailer_id": outcome.retailer_id, **c},
                                   ensure_ascii=False, default=str) + "\n")
        return path

    def list_orders(self) -> list[dict]:
        return list(self.orders.values())
