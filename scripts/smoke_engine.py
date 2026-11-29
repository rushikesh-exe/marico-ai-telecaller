"""Smoke test: data layer, quality report, scheduler, recommender."""
import json
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.data.quality import run_checks, to_markdown
from app.data.repository import Repository
from app.intelligence.demand import DemandModel
from app.intelligence.recommender import Recommender
from app.intelligence.scheduler import Scheduler

t = time.time()
repo = Repository()
print("as_of", repo.as_of.date(), "load_s", round(time.time() - t, 2))
print(to_markdown(run_checks(repo.raw, repo.as_of)))
dm = DemandModel(repo)
sch = Scheduler(repo, dm)
rec = Recommender(repo, dm)
q = sch.queue()
print(Counter(p["decision"] for p in q))
for p in q[:5]:
    print(p)
print([p["retailer_id"] for p in q if p["decision"] == "EXCLUDE"])
rid = sys.argv[1] if len(sys.argv) > 1 else "R003"
r = rec.recommend(rid)
print(json.dumps(r, indent=1, ensure_ascii=False)[:4000])
sku = r["replenish"][0]["sku"]
print(dm.anomaly(rid, sku, 150), dm.anomaly(rid, sku, 15))
print("elapsed", round(time.time() - t, 2))
