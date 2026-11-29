"""Retailer-SKU demand as a Gamma-Poisson (Negative Binomial) model with empirical-Bayes pooling.

Each retailer has only last / previous / average-monthly quantities per SKU, too little for a
per-retailer forecast. We pool retailers by SKU x segment:

    lambda_rs ~ Gamma(alpha_g, beta_g)            monthly rate, prior fitted by method of moments
    lambda_hat = (alpha_g + E * xbar_rs) / (beta_g + E)        posterior mean, E = months of evidence
    D_H ~ NegBin(k_g, mu = lambda_hat * H / 30)  predictive demand over horizon H days

k_g (overdispersion) comes from last-vs-previous order spread in the pool: Var = mu + mu^2 / k.
"""
from dataclasses import dataclass
from math import ceil

import numpy as np
from scipy import stats

from app import config
from app.data.repository import Repository

EVIDENCE_MONTHS = 3.0      # assumption: Average_Monthly_Quantity_Units summarises ~3 months
MIN_POOL = 4
K_BOUNDS = (0.5, 200.0)


@dataclass
class Prior:
    alpha: float
    beta: float
    k: float
    n: int

    @property
    def mean(self) -> float:
        return self.alpha / self.beta


@dataclass
class DemandEstimate:
    retailer_id: str
    sku: str
    lam_month: float           # posterior mean monthly units
    k: float                   # NB dispersion
    last_qty: int
    prev_qty: int
    avg_monthly: float
    days_since: int
    est_on_hand: float
    days_to_stockout: float
    in_history: bool

    def nb(self, horizon_days: float):
        mu = max(self.lam_month * horizon_days / 30.0, 1e-6)
        return nb_dist(mu, self.k)

    def to_dict(self) -> dict:
        return {k: (round(v, 2) if isinstance(v, float) else v) for k, v in self.__dict__.items()}


def nb_dist(mu: float, k: float):
    """scipy NB with mean mu and dispersion k (Var = mu + mu^2/k)."""
    p = k / (k + mu)
    return stats.nbinom(k, p)


def _gamma_prior(x: np.ndarray, k: float) -> tuple[float, float]:
    """Method of moments on observed monthly averages; subtract expected sampling noise."""
    m = float(np.mean(x))
    v_obs = float(np.var(x, ddof=1)) if len(x) > 1 else m
    noise = (m + m * m / k) / EVIDENCE_MONTHS      # variance of a 3-month average under NB
    v_between = max(v_obs - noise, 0.05 * m * m, 1e-3)
    return m * m / v_between, m / v_between


def _dispersion(last: np.ndarray, prev: np.ndarray) -> float:
    mu = float(np.mean((last + prev) / 2.0))
    s2 = float(np.mean((last - prev) ** 2 / 2.0))
    excess = s2 - mu
    if excess <= 1e-6:
        return K_BOUNDS[1]
    return float(np.clip(mu * mu / excess, *K_BOUNDS))


class DemandModel:
    def __init__(self, repo: Repository):
        self.repo = repo
        h = repo.raw.history.merge(
            repo.raw.retailers[["Retailer_ID", "Retailer_Segment"]], on="Retailer_ID", how="left")
        self.h = h
        self.sku_priors: dict[str, Prior] = {}
        self.pool_priors: dict[tuple[str, str], Prior] = {}
        for sku, g in h.groupby("SKU_ID"):
            k = _dispersion(g["Last_Order_Quantity_Units"].to_numpy(float),
                            g["Previous_Order_Quantity_Units"].to_numpy(float))
            a, b = _gamma_prior(g["Average_Monthly_Quantity_Units"].to_numpy(float), k)
            self.sku_priors[sku] = Prior(a, b, k, len(g))
            for seg, gg in g.groupby("Retailer_Segment"):
                if len(gg) >= MIN_POOL:
                    kk = _dispersion(gg["Last_Order_Quantity_Units"].to_numpy(float),
                                     gg["Previous_Order_Quantity_Units"].to_numpy(float))
                    aa, bb = _gamma_prior(gg["Average_Monthly_Quantity_Units"].to_numpy(float), kk)
                    self.pool_priors[(sku, seg)] = Prior(aa, bb, kk, len(gg))
        self._cache: dict[tuple[str, str], DemandEstimate] = {}

    def prior(self, sku: str, segment: str) -> Prior:
        return self.pool_priors.get((sku, segment)) or self.sku_priors.get(sku) or Prior(1.0, 0.2, 5.0, 0)

    def estimate(self, retailer_id: str, sku: str) -> DemandEstimate:
        key = (retailer_id, sku)
        if key in self._cache:
            return self._cache[key]
        r = self.repo.retailer(retailer_id)
        pr = self.prior(sku, r.segment)
        rows = self.h[(self.h["Retailer_ID"] == r.retailer_id) & (self.h["SKU_ID"] == sku)]
        if rows.empty:
            est = DemandEstimate(r.retailer_id, sku, pr.mean, pr.k, 0, 0, 0.0, 999, 0.0, 0.0, False)
        else:
            row = rows.iloc[0]
            xbar = float(row["Average_Monthly_Quantity_Units"])
            lam = (pr.alpha + EVIDENCE_MONTHS * xbar) / (pr.beta + EVIDENCE_MONTHS)
            last, prev = int(row["Last_Order_Quantity_Units"]), int(row["Previous_Order_Quantity_Units"])
            days = int(row["Days_Since_Last_Order"])
            on_hand = max(0.0, last - lam * days / 30.0)
            daily = max(lam / 30.0, 1e-6)
            est = DemandEstimate(r.retailer_id, sku, lam, pr.k, last, prev, xbar, days,
                                 on_hand, on_hand / daily, True)
        self._cache[key] = est
        return est

    def service_level(self, est: DemandEstimate) -> float:
        """Newsvendor critical ratio: fast movers carry a higher stock-out cost relative to holding cost."""
        return 0.75 if est.lam_month >= 8 else 0.60

    def order_cycle_days(self, retailer_id: str, est: DemandEstimate) -> float:
        """Revealed reorder cycle for this SKU: days of demand the retailer's usual order covers,
        bounded below by the CRM purchase frequency and above by 45 days."""
        crm = self.repo.retailer(retailer_id).purchase_frequency_days
        if not est.in_history or est.lam_month <= 0:
            return float(crm)
        implied = 30.0 * ((est.last_qty + est.prev_qty) / 2.0) / est.lam_month
        return float(np.clip(implied, crm, 45))

    def recommend_qty(self, retailer_id: str, sku: str, on_hand: float | None = None,
                      available: int | None = None) -> dict:
        est = self.estimate(retailer_id, sku)
        product = self.repo.product(sku)
        horizon = self.order_cycle_days(retailer_id, est) + config.LEAD_TIME_DAYS
        tau = self.service_level(est)
        dist = est.nb(horizon)
        quantile = int(dist.ppf(tau))
        stock_on_hand = est.est_on_hand if on_hand is None else on_hand
        q = max(quantile - int(round(stock_on_hand)), 0)
        if est.in_history and q == 0 and est.days_to_stockout < horizon:
            q = max(int(round(est.lam_month * horizon / 30.0)) - int(round(stock_on_hand)), product.moq)
        q = int(ceil(q / product.moq) * product.moq) if q > 0 else 0
        capped = False
        if available is not None and q > available:
            q, capped = available, True
        return {
            "sku": sku, "recommended_units": q, "service_level": tau, "horizon_days": round(horizon, 1),
            "nb_mean": round(float(dist.mean()), 1), "nb_quantile": quantile,
            "est_on_hand": round(stock_on_hand, 1), "capped_by_stock": capped,
            "last_order_units": est.last_qty, "lam_month": round(est.lam_month, 1),
        }

    def anomaly(self, retailer_id: str, sku: str, qty: int) -> dict:
        """Tail probability of an order this large vs. the retailer's own history (speech-error guard)."""
        est = self.estimate(retailer_id, sku)
        ref = (max(est.last_qty, est.prev_qty, est.avg_monthly, 1) if est.in_history
               else max(est.lam_month, 1))           # never bought: compare with the peer-pool rate
        # order-size distribution: NB centred on the largest of last / previous / monthly quantity
        dist = nb_dist(float(ref), est.k)
        tail = float(dist.sf(qty - 1)) if qty > 0 else 1.0
        flagged = tail < config.ANOMALY_TAIL_PROB and qty >= 2 * ref
        return {"tail_prob": round(tail, 5), "typical_units": int(ref), "flag": bool(flagged)}
