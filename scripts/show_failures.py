"""Print judge reasons + transcripts of failed scenarios from the latest eval results."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
files = sorted((ROOT / "eval" / "results").glob("results_*.json"))
data = json.loads(files[-1].read_text(encoding="utf-8"))
only = set(sys.argv[1:])
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")
for r in data["results"]:
    t = r["trials"][-1]
    if t["pass"] or (only and r["id"] not in only):
        continue
    print("=" * 100)
    print(r["id"], r["retailer"], "state_ok=", t["state_check"], "outcome=", t["outcome"])
    print("JUDGE:", t["judge"]["reason"])
    if t["order"]:
        print("ORDER:", {l["sku"]: l["qty_units"] for l in t["order"]["lines"]})
    for m in t["transcript"]:
        print(f"  {m['role'][:3].upper()}: {m['text'][:300]}")
