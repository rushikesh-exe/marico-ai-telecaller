"""What to recommend: replenishment (NB quantiles), cross-sell (Beta-Binomial peer adoption), upsell."""
import hashlib

import numpy as np

from app import config
from app.data.repository import Product, Repository
from app.intelligence.demand import DemandModel
from app.intelligence.scheduler import due_probability

# Cross_Sell_Opportunity text -> SKUs it points at
OPPORTUNITY_SKUS = {
    "saffola gold": ["P006", "P007"],
    "saffola oats": ["P009", "P010", "P011"],
    "livon / set wet": ["P012", "P013", "P014", "P015"],
    "parachute 200 ml to 500 ml": ["P001"],
}
PRIOR_STRENGTH = 10.0


class Recommender:
    def __init__(self, repo: Repository, demand: DemandModel):
        self.repo, self.demand = repo, demand
        h = repo.raw.history.merge(
            repo.raw.retailers[["Retailer_ID", "Retailer_Segment", "Outlet_Type"]], on="Retailer_ID")
        self.h = h
        n_all = h["Retailer_ID"].nunique()
        self.global_adoption = (h.groupby("SKU_ID")["Retailer_ID"].nunique() / n_all).to_dict()

    # ---------- cross-sell ----------
    def adoption_posterior(self, retailer_id: str, sku: str) -> tuple[float, float]:
        """Beta(a0 + x, b0 + n - x) over peers with the same segment and outlet type."""
        r = self.repo.retailer(retailer_id)
        peers = self.h[(self.h["Retailer_Segment"] == r.segment) & (self.h["Outlet_Type"] == r.outlet_type)
                       & (self.h["Retailer_ID"] != r.retailer_id)]
        n = peers["Retailer_ID"].nunique()
        x = peers[peers["SKU_ID"] == sku]["Retailer_ID"].nunique()
        m = self.global_adoption.get(sku, 0.3)
        return m * PRIOR_STRENGTH + x, (1 - m) * PRIOR_STRENGTH + (n - x)

    def _opportunity_skus(self, text: str) -> list[str]:
        t = text.lower()
        return [s for key, skus in OPPORTUNITY_SKUS.items() if key in t for s in skus]

    def _rng(self, retailer_id: str) -> np.random.Generator:
        seed = int(hashlib.sha256(retailer_id.encode()).hexdigest()[:8], 16)
        return np.random.default_rng(seed)

    # ---------- upsell / substitutes ----------
    def upsell_for(self, sku: str) -> Product | None:
        p = self.repo.product(sku)
        bigger = [q for q in self.repo.products.values()
                  if q.name == p.name and q.pack_base_unit == p.pack_base_unit and q.pack_amount > p.pack_amount
                  and q.price / q.pack_amount < p.price / p.pack_amount]
        return min(bigger, key=lambda q: q.pack_amount) if bigger else None

    def substitutes(self, retailer_id: str, sku: str, limit: int = 3) -> list[dict]:
        """In-stock alternatives: same product other pack -> same brand & category -> same category."""
        p = self.repo.product(sku)
        r = self.repo.retailer(retailer_id)
        tiers = [
            [q for q in self.repo.products.values() if q.name == p.name and q.sku != sku],
            [q for q in self.repo.products.values() if q.brand == p.brand and q.category == p.category
             and q.name != p.name],
            [q for q in self.repo.products.values() if q.category == p.category and q.brand != p.brand],
        ]
        for tier, why in zip(tiers, ["same product, other pack", "same brand", "same category"]):
            out = []
            for q in tier:
                st = self.repo.stock(r.distributor_id, q.sku)
                if st["available_units"] > 0:
                    out.append({**q.to_dict(), "available_units": st["available_units"], "why": why})
            if out:                     # only offer the closest available tier
                return out[:limit]
        return []

    # ---------- main ----------
    def recommend(self, retailer_id: str, top_n: int | None = 6) -> dict:
        r = self.repo.retailer(retailer_id)
        hist = self.repo.history(retailer_id)
        replenish, unavailable = [], []
        for row in hist.itertuples(index=False):
            sku = row.SKU_ID
            p = self.repo.product(sku)
            est = self.demand.estimate(retailer_id, sku)
            st = self.repo.stock(r.distributor_id, sku)
            p_due = due_probability(est.days_since, r.purchase_frequency_days)
            rec = self.demand.recommend_qty(retailer_id, sku, available=st["available_units"])
            item = {
                "sku": sku, "product": p.label, "brand": p.brand, "billing_price_inr": p.price,
                "last_order_units": est.last_qty, "previous_order_units": est.prev_qty,
                "avg_monthly_units": est.avg_monthly, "days_since_last_order": est.days_since,
                "est_on_hand_units": round(est.est_on_hand, 1), "days_to_stockout": round(est.days_to_stockout, 1),
                "p_due": round(p_due, 2), "recommended_units": rec["recommended_units"],
                "nb_mean": rec["nb_mean"], "nb_quantile": rec["nb_quantile"], "service_level": rec["service_level"],
                "available_units": st["available_units"], "stock_status": st["stock_status"],
                "capped_by_stock": rec["capped_by_stock"],
            }
            item["score"] = round((0.3 + p_due) * max(rec["recommended_units"], 1) * p.price, 1)
            if st["available_units"] <= 0:
                item["substitutes"] = self.substitutes(retailer_id, sku)
                unavailable.append(item)
            else:
                replenish.append(item)
        replenish.sort(key=lambda x: -x["score"])

        bought = set(hist["SKU_ID"])
        opp = set(self._opportunity_skus(r.cross_sell_opportunity))
        rng = self._rng(retailer_id)
        cross = []
        for sku, p in self.repo.products.items():
            if sku in bought:
                continue
            st = self.repo.stock(r.distributor_id, sku)
            if st["available_units"] <= 0:
                continue
            a, b = self.adoption_posterior(retailer_id, sku)
            p_mean = a / (a + b)
            lift = 1.0 + (0.6 if sku in opp else 0.0) + (0.2 if p.brand in r.preferred_brands else 0.0)
            p_adopt = min(p_mean * lift, 0.95)
            starter = max(int(round(self.demand.prior(sku, r.segment).mean / 2)), p.moq)
            starter = max(min(starter, st["available_units"] // 2), min(p.moq, st["available_units"]))
            cross.append({
                "sku": sku, "product": p.label, "brand": p.brand, "billing_price_inr": p.price,
                "p_adopt": round(p_adopt, 2), "peer_adoption": round(p_mean, 2),
                "thompson_sample": round(float(rng.beta(a, b)) * lift, 2),
                "matches_opportunity": sku in opp, "preferred_brand": p.brand in r.preferred_brands,
                "starter_units": starter, "available_units": st["available_units"],
                "expected_value_inr": round(p_adopt * starter * p.price),
            })
        cross = [c for c in cross if c["p_adopt"] >= config.CROSS_SELL_MIN_PROB]
        cross.sort(key=lambda c: (-int(c["matches_opportunity"]), -c["thompson_sample"] * c["starter_units"]
                                  * c["billing_price_inr"]))

        upsell = []
        for item in replenish:
            big = self.upsell_for(item["sku"])
            if big and self.repo.stock(r.distributor_id, big.sku)["available_units"] > 0:
                small = self.repo.product(item["sku"])
                saving = 1 - (big.price / big.pack_amount) / (small.price / small.pack_amount)
                upsell.append({"from_sku": item["sku"], "to_sku": big.sku, "to_product": big.label,
                               "per_unit_saving_pct": round(100 * saving, 1),
                               "matches_opportunity": big.sku in opp})
        upsell.sort(key=lambda u: (-int(u["matches_opportunity"]), -u["per_unit_saving_pct"]))

        return {
            "retailer_id": r.retailer_id,
            "replenish": replenish[:top_n] if top_n else replenish,
            "unavailable_usual_skus": unavailable,
            "cross_sell": cross[: config.MAX_OFFERS_PER_CALL],
            "upsell": upsell[:1],
            "policy": {"max_offers_per_call": config.MAX_OFFERS_PER_CALL,
                       "cross_sell_min_prob": config.CROSS_SELL_MIN_PROB,
                       "cross_sell_only_after_core_order": True},
        }
