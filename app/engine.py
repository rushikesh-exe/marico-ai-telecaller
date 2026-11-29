"""Single container for the data layer and decision engines (built once per process)."""
from functools import lru_cache

from app.data.loader import export_sqlite
from app.data.quality import run_checks
from app.data.repository import Repository
from app.integration.oms import OMS
from app.intelligence.demand import DemandModel
from app.intelligence.escalation import EscalationPolicy
from app.intelligence.recommender import Recommender
from app.intelligence.scheduler import Scheduler


class Engine:
    def __init__(self):
        self.repo = Repository()
        self.demand = DemandModel(self.repo)
        self.scheduler = Scheduler(self.repo, self.demand)
        self.recommender = Recommender(self.repo, self.demand)
        self.escalation = EscalationPolicy()
        self.oms = OMS()
        self.quality = run_checks(self.repo.raw, self.repo.as_of)
        try:
            export_sqlite(self.repo.raw)
        except Exception:  # SQLite mirror is a convenience; never block the agent on it
            pass


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    return Engine()
