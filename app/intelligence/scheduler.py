"""When to call: hazard of the next order (Gamma inter-purchase time) x value x stock-out urgency."""
from dataclasses import dataclass

from scipy import stats

from app import config
from app.data.repository import Repository
from app.intelligence.demand import DemandModel

TIMING_CV = 0.35          # regular replenishment buyers: coefficient of variation of order gaps
DUE_WINDOW_DAYS = 3


def due_probability(days_silent: float, cycle_days: float, window: float = DUE_WINDOW_DAYS,
                    cv: float = TIMING_CV) -> float:
    """P(order within next `window` days | no order for `days_silent` days), T ~ Gamma(a, cycle/a)."""
    a = 1.0 / (cv * cv)
    dist = stats.gamma(a, scale=cycle_days / a)
    survive = dist.sf(days_silent)
    if survive < 1e-9:
        return 1.0
    return float((dist.cdf(days_silent + window) - dist.cdf(days_silent)) / survive)


@dataclass
class CallPlan:
    retailer_id: str
    name: str
    city: str
    language: str
    distributor_id: str
    calling_window: str
    days_since_last_order: int
    cycle_days: int
    p_due: float
    skus_near_stockout: int
    expected_value_inr: float
    priority: float
    decision: str
    reason: str

    def to_dict(self) -> dict:
        d = dict(self.__dict__)
        d["p_due"] = round(self.p_due, 3)
        d["priority"] = round(self.priority, 1)
        d["expected_value_inr"] = round(self.expected_value_inr)
        return d


class Scheduler:
    def __init__(self, repo: Repository, demand: DemandModel):
        self.repo, self.demand = repo, demand

    def plan(self, retailer_id: str) -> CallPlan:
        r = self.repo.retailer(retailer_id)
        h = self.repo.history(retailer_id)
        days = int(h["Days_Since_Last_Order"].min()) if not h.empty else 999
        p_due = due_probability(days, r.purchase_frequency_days)
        horizon = r.purchase_frequency_days + config.LEAD_TIME_DAYS
        near = sum(1 for sku in h["SKU_ID"]
                   if self.demand.estimate(retailer_id, sku).days_to_stockout <= horizon / 2)
        urgency = 1.0 + near / max(len(h), 1)
        ev = p_due * r.typical_order_value
        priority = ev * urgency
        margin_gain = ev * config.CONTRIBUTION_MARGIN
        if r.do_not_call:
            decision, reason = "EXCLUDE", "Do-not-call flag"
        elif margin_gain < config.CALL_COST_INR:
            decision, reason = "DEFER", f"Expected margin ₹{margin_gain:.0f} < call cost ₹{config.CALL_COST_INR:.0f}"
        elif p_due >= 0.5 or near >= 3:
            decision, reason = "CALL_TODAY", f"P(due in {DUE_WINDOW_DAYS}d)={p_due:.2f}, {near} SKUs near stock-out"
        else:
            decision, reason = "CALL_IF_CAPACITY", f"P(due)={p_due:.2f}"
        return CallPlan(r.retailer_id, r.name, r.city, r.language, r.distributor_id, r.calling_window,
                        days, r.purchase_frequency_days, p_due, near, ev, priority, decision, reason)

    def queue(self) -> list[dict]:
        plans = [self.plan(rid) for rid in self.repo.retailers]
        order = {"CALL_TODAY": 0, "CALL_IF_CAPACITY": 1, "DEFER": 2, "EXCLUDE": 3}
        plans.sort(key=lambda p: (order[p.decision], -p.priority))
        return [p.to_dict() for p in plans]
