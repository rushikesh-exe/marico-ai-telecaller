from app.agent.order_state import OrderState
from app.nlu.product_matcher import search


def make(engine, rid="R003"):
    return OrderState(engine.repo, engine.demand, rid, "CALL-TEST", recommender=engine.recommender)


def test_add_set_remove_and_readback_guard(engine):
    s = make(engine)
    assert s.apply("add", "P001", 10, "piece", "retailer_request")["ok"]
    assert s.apply("set", "P001", 15, "piece", "retailer_request")["ok"]          # CS04: 10 -> 15
    assert s.lines["P001"].qty == 15
    assert s.apply("add", "P002", 1, "dozen", "retailer_request")["ok"]
    assert s.lines["P002"].qty == 12
    assert s.confirm("haan", "hi")["error"] == "READBACK_REQUIRED"
    s.summary()
    s.apply("set", "P002", 10, "piece", "retailer_request")                       # CS17 correction
    assert s.confirm("haan", "hi")["error"] == "READBACK_REQUIRED"
    s.summary()
    res = s.confirm("haan confirm", "hi")
    assert res["ok"]
    order = res["order"]
    assert {l.sku: l.qty_units for l in order.lines} == {"P001": 15, "P002": 10}
    assert order.order_value_inr == 15 * 176 + 10 * 84                          # billing price, not MRP
    assert order.distributor_id == engine.repo.retailer("R003").distributor_id


def test_box_needs_clarification(engine):
    r = make(engine).apply("add", "P001", 2, "box", "retailer_request")          # CS07
    assert r["error"] == "NEEDS_CLARIFICATION"


def test_out_of_stock_blocked_with_substitutes(engine):
    # D001 has P012 (Livon Serum 100 ml) at zero stock; R002 maps to D001
    r = make(engine, "R002").apply("add", "P012", 5, "piece", "retailer_request")  # CS03
    assert r["error"] == "OUT_OF_STOCK"
    assert r["substitutes"] and all(x["available_units"] > 0 for x in r["substitutes"])


def test_stock_cap(engine):
    st = engine.repo.stock_for_retailer("R003", "P009")["available_units"]
    r = make(engine).apply("add", "P009", st + 5, "piece", "retailer_request", True)  # CS13
    assert r["error"] == "EXCEEDS_STOCK" and r["available_units"] == st


def test_unusual_quantity_needs_reconfirmation(engine):
    s = make(engine)
    r = s.apply("add", "P001", 120, "piece", "retailer_request")
    assert r["error"] == "UNUSUAL_QUANTITY"
    assert s.apply("add", "P001", 120, "piece", "retailer_request", True)["ok"]


def test_product_search_ambiguity(engine):
    res = search(engine.repo, "Parachute small bottle")                          # CS12
    assert res["ambiguous"]
    res2 = search(engine.repo, "Parachute coconut oil 500 ml")
    assert res2["candidates"][0]["sku"] == "P001"
    res3 = search(engine.repo, "saffola gold 5 litre")
    assert res3["candidates"][0]["sku"] == "P007"
    res4 = search(engine.repo, "nariyal tel 200 ml")
    assert {c["sku"] for c in res4["candidates"]} >= {"P002"}
