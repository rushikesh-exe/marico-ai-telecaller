import numpy as np
import pytest
from scipy import stats

from app.intelligence.demand import nb_dist
from app.intelligence.scheduler import due_probability


def test_nb_parameterisation():
    d = nb_dist(10.0, 4.0)
    assert d.mean() == pytest.approx(10.0)
    assert d.var() == pytest.approx(10 + 100 / 4)


def test_posterior_shrinks_toward_pool(engine):
    dm = engine.demand
    h = engine.repo.raw.history
    row = h.iloc[0]
    est = dm.estimate(row["Retailer_ID"], row["SKU_ID"])
    pr = dm.prior(row["SKU_ID"], engine.repo.retailer(row["Retailer_ID"]).segment)
    lo, hi = sorted([pr.mean, float(row["Average_Monthly_Quantity_Units"])])
    assert lo - 1e-9 <= est.lam_month <= hi + 1e-9


def test_recommendation_never_exceeds_stock(engine):
    for rid in list(engine.repo.retailers)[:40]:
        rec = engine.recommender.recommend(rid)
        for item in rec["replenish"]:
            assert item["recommended_units"] <= item["available_units"]
        for c in rec["cross_sell"]:
            assert c["starter_units"] <= c["available_units"]
            assert c["p_adopt"] >= 0.25


def test_quantile_matches_scipy(engine):
    rid, sku = "R003", "P001"
    est = engine.demand.estimate(rid, sku)
    h = engine.demand.order_cycle_days(rid, est) + 2
    mu = est.lam_month * h / 30
    k = est.k
    ref = stats.nbinom(k, k / (k + mu)).ppf(engine.demand.service_level(est))
    assert engine.demand.recommend_qty(rid, sku)["nb_quantile"] == int(ref)


def test_due_probability_monotone():
    ps = [due_probability(t, 14) for t in (2, 8, 12, 14, 20)]
    assert all(np.diff(ps) > 0)
    assert 0 <= ps[0] < 0.05 and ps[-1] > 0.5


def test_anomaly_guard(engine):
    assert engine.demand.anomaly("R003", "P001", 150)["flag"]
    assert not engine.demand.anomaly("R003", "P001", 14)["flag"]


def test_dnc_excluded(engine):
    q = engine.scheduler.queue()
    for p in q:
        if engine.repo.retailer(p["retailer_id"]).do_not_call:
            assert p["decision"] == "EXCLUDE"
    assert q[0]["decision"] == "CALL_TODAY"
