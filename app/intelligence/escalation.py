"""When to escalate: hard triggers plus an expected-loss rule p_fail x value_at_risk > c_human."""
from dataclasses import dataclass, field

from app import config

HARD_TRIGGERS = {
    "human_requested": "Retailer explicitly asked for a person",
    "complaint_money_quality": "Complaint about money, quality or wrong delivery",
    "abuse_or_anger": "Retailer is angry or abusive",
    "policy_exception": "Price, credit, scheme or discount request outside policy",
    "repeated_misunderstanding": "Repeated misunderstanding / unclear speech",
    "stock_dispute": "Retailer insists on more than available stock",
    "other": "Agent cannot handle the request",
}


@dataclass
class EscalationSignals:
    low_confidence_turns: int = 0
    clarification_turns: int = 0
    complaint_open: bool = False
    negative_sentiment: bool = False
    triggers: list[str] = field(default_factory=list)


class EscalationPolicy:
    def p_fail(self, s: EscalationSignals) -> float:
        p = 0.05 + 0.15 * s.low_confidence_turns + 0.1 * s.clarification_turns
        p += 0.25 if s.complaint_open else 0.0
        p += 0.2 if s.negative_sentiment else 0.0
        return min(p, 0.95)

    def evaluate(self, s: EscalationSignals, value_at_risk: float) -> dict:
        p = self.p_fail(s)
        expected_loss = p * value_at_risk * config.CONTRIBUTION_MARGIN * 10  # relationship value multiplier
        hard = [t for t in s.triggers if t in HARD_TRIGGERS]
        escalate = bool(hard) or expected_loss > config.HUMAN_HANDOFF_COST_INR * 3
        priority = "high" if ({"complaint_money_quality", "abuse_or_anger"} & set(hard)) else (
            "medium" if escalate else "low")
        return {"escalate": escalate, "priority": priority, "p_fail": round(p, 2),
                "expected_loss_inr": round(expected_loss), "human_cost_inr": config.HUMAN_HANDOFF_COST_INR,
                "triggers": [HARD_TRIGGERS[t] for t in hard]}

    def advise(self, s: EscalationSignals) -> str | None:
        if s.low_confidence_turns >= 3:
            return ("Speech has been unclear for several turns. Offer a callback or a human sales "
                    "representative instead of guessing.")
        if s.low_confidence_turns >= 1:
            return ("The last transcript had low speech-recognition confidence. Do not add or change "
                    "order lines based on it; ask the retailer to repeat the product and quantity.")
        return None
