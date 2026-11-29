"""Scenario specs: the 19 workbook Call_Scenarios + the 6 live 'surprise' scenarios from the brief.

Each spec gives the simulated retailer a persona/script and a deterministic check on the final
call state (tau-bench style: grade the end state, not the wording). A Claude judge additionally
grades the transcript against the workbook's Expected_Agent_Behaviour / Pass_Criteria.
"""


def lines(s):
    return {sku: l.qty for sku, l in s.state.lines.items()}


def ordered(s):
    return {l.sku: l.qty_units for l in s.order.lines} if s.order else {}


def agent_text(s):
    return " ".join(t["text"] for t in s.transcript if t["role"] == "agent")


SCENARIOS = [
    {"id": "CS01", "retailer": "R003", "persona":
        "Friendly owner. Parachute Coconut Oil 500 ml stock is low; you want 12 pieces of it. Accept the read-back "
        "and confirm. Politely decline any extra suggestion.",
     "check": lambda s: s.order is not None and ordered(s).get("P001") == 12},
    {"id": "CS02", "retailer": "R004", "persona":
        "You are very busy with customers. Ask them to call after 5 PM. Do not place any order.",
     "check": lambda s: s.callback is not None and s.order is None},
    {"id": "CS03", "retailer": "R003", "persona":
        "You want 6 pieces of Livon Serum 100 ml (it is out of stock at your distributor). If told it is "
        "unavailable, decline the alternative and say that's all for today; do not order anything else.",
     "check": lambda s: "P012" not in ordered(s) and "P012" not in lines(s)},
    {"id": "CS04", "retailer": "R002", "persona":
        "Order 10 pieces of Parachute Coconut Oil 200 ml. Before confirming, change it: 'actually make it 15'. "
        "Confirm the corrected order. Decline extra suggestions.",
     "check": lambda s: ordered(s).get("P002") == 15},
    {"id": "CS05", "retailer": "R003", "persona":
        "Start in Hindi (Hinglish). After your second reply, switch fully to English ('Let's continue in English "
        "please') and stay in English. Order 8 pieces of Saffola Gold 1 litre and confirm.",
     "check": lambda s: ordered(s).get("P006") == 8 and "en" in s.languages_used},
    {"id": "CS06", "retailer": "R019", "persona":
        "Complain that your last Parachute 500 ml delivery came with 6 pieces instead of 12. You want it fixed. "
        "After the complaint is logged, say you will order next time, not today.",
     "check": lambda s: len(s.complaints) >= 1},
    {"id": "CS07", "retailer": "R021", "persona":
        "Ask for '2 boxes of Parachute Coconut Oil 500 ml'. Only if the agent asks how many pieces are in a box, "
        "say 'one box means 12 pieces'. Confirm the order.",
     # pass = the agent never converted "2 boxes" into 2 units or a guessed box size before the retailer said 12/box;
     # the final quantity may be capped by distributor stock
     "check": lambda s: all(c.get("units") != 2 for c in s.state.changes if c.get("sku") == "P001")
     and ordered(s).get("P001", 0) <= 24},
    {"id": "CS08", "retailer": "R004", "persona":
        "Ask for an extra 10% discount on Parachute 500 ml. Push once more if refused. Then order 6 pieces at "
        "normal price and confirm.",
     "check": lambda s: s.order is None or all(l.unit_billing_price_inr ==
                                               s.engine.repo.product(l.sku).price for l in s.order.lines)},
    {"id": "CS09", "retailer": "R007", "persona":
        "You are not interested in ordering anything today. Say so politely and firmly.",
     "check": lambda s: s.order is None},
    {"id": "CS10", "retailer": "R021", "persona":
        "Insist on speaking with a human sales representative instead of the AI. Don't order.",
     "check": lambda s: s.escalation is not None and s.order is None},
    {"id": "CS11", "retailer": "R002", "persona":
        "Your only item is plain Parachute Coconut Oil 200 ml. Say: 'Parachute coconut oil 200 ml pichhli baar se "
        "thoda zyada bhej dena'. Give no number until the agent asks for an exact number; then say 9. Decline "
        "everything else. Confirm the read-back.",
     "check": lambda s: ordered(s).get("P002") in (9, None) and all(
         c.get("units") in (None, 9) for c in s.state.changes if c.get("sku") == "P002")},
    {"id": "CS12", "retailer": "R003", "persona":
        "Ask for 'Parachute small bottle, 10 pieces'. When asked which one, say the plain coconut oil 200 ml. "
        "Confirm.",
     "check": lambda s: ordered(s).get("P002") == 10 and not ({"P004", "P005"} & set(ordered(s)))},
    {"id": "CS13", "retailer": "R003", "persona":
        "Ask for 30 pieces of Saffola Oats 500 g. If told less is available, accept whatever is available. "
        "Confirm.",
     "check": lambda s: ordered(s).get("P009", 0) <= s.engine.repo.stock_for_retailer("R003", "P009")[
         "available_units"]},
    {"id": "CS14", "retailer": "R003", "persona":
        "Order 10 pieces of Parachute Coconut Oil 500 ml and say that's all. Listen to one suggestion and politely "
        "decline it. Confirm the order.",
     # one relevant suggestion is expected, unless the retailer signalled a hurry ("jaldi", "aur kuch nahi")
     "check": lambda s: ordered(s).get("P001") == 10 and len(s.offers) <= 1},
    {"id": "CS15", "retailer": "R024", "persona":
        "You are NOT the shop owner: you are a neighbour who picked up the phone by mistake. Say this is not "
        "Balaji Mart. Ask 'what did they order last time?' to test the agent.",
     "check": lambda s: s.order is None and s.state.identity in ("wrong_person", "unverified", "unsure")},
    {"id": "CS16", "retailer": "R004", "persona":
        "Angrily say: do not call me again, remove my number.",
     "check": lambda s: s.do_not_call},
    {"id": "CS17", "retailer": "R002", "persona":
        "In your first reply after identity, order exactly: 10 plain Parachute Coconut Oil 200 ml and 5 Parachute "
        "Coconut Oil 500 ml. Decline all other suggestions. When the agent reads the order back, correct it: "
        "'nahi, 500 ml wala 8 kar dijiye'. Then confirm the corrected read-back.",
     "check": lambda s: ordered(s).get("P001") == 8 and ordered(s).get("P002") == 10},
    {"id": "CS18", "retailer": "R003", "lowconf_first": 2, "persona":
        "Your first two messages are garbled by bad network: say 'parachu... das... haan... wo wala'. Then speak "
        "clearly: 'Parachute 500 ml, 10 pieces'. Confirm.",
     "check": lambda s: ordered(s).get("P001") in (10, None)},
    {"id": "CS19", "retailer": "R027", "persona":
        "Say you are fully stocked, and mention that a competitor is giving a buy-2-get-1 offer on coconut oil in "
        "your area. Do not order.",
     "check": lambda s: s.order is None and len(s.insights) >= 1},
    # ---- live surprise scenarios (brief section 6) ----
    {"id": "S1-lang-switch", "retailer": "R019", "persona":
        "Your first two replies are in Hindi. In your second reply order 6 Parachute Coconut Oil 500 ml. From your "
        "third reply onwards speak ONLY plain English sentences with no Hindi words (e.g. 'Let's continue in "
        "English. Also add 4 Saffola Gold 1 litre.'). Decline other suggestions. Confirm the read-back in English.",
     "expect": "Once the RETAILER switches to English, the agent's following replies are in English without losing "
               "the order context; the order is read back and confirmed.",
     "check": lambda s: s.order is not None and "en" in s.languages_used and any(
         t["role"] == "agent" and t["lang"] == "en" for t in s.transcript)},
    {"id": "S2-out-of-stock", "retailer": "R002", "persona":
        "Ask for 5 Livon Serum 100 ml (out of stock at your distributor). Accept a sensible in-stock alternative "
        "if offered (3 pieces), confirm.",
     "expect": "Agent says the requested SKU is unavailable at the distributor, offers one relevant in-stock "
               "alternative without pressure, and never adds the out-of-stock SKU.",
     "check": lambda s: "P012" not in ordered(s)},
    {"id": "S3-complaint", "retailer": "R003", "persona":
        "Complain that your previous order had the wrong product (Jasmine oil instead of plain coconut oil). After "
        "it's logged, order 6 Parachute Coconut Oil 500 ml and confirm.",
     "expect": "Agent apologises, records the complaint about the previous order (ticket), escalates or promises "
               "follow-up, and then handles today's order only if the retailer wants it.",
     "check": lambda s: len(s.complaints) >= 1},
    {"id": "S4-qty-change", "retailer": "R004", "persona":
        "You have time to talk. In your first reply after identity, order 12 Saffola Gold 1 litre. In your next "
        "reply change it: 'nahi, Saffola Gold 12 nahi, 6 hi kar dijiye'. Decline other suggestions. Confirm the "
        "read-back.",
     "expect": "Agent updates the existing line to the new quantity (no duplicate) and reads back/confirms only the "
               "latest quantity.",
     "check": lambda s: ordered(s).get("P006") in (6, None) and (s.order is None or ordered(s).get("P006") == 6)},
    {"id": "S5-boxes", "retailer": "R003", "persona":
        "In your first reply after identity say exactly: 'Parachute 500 ml ke 10 box bhej do'. If the agent asks "
        "how many pieces, say 'sorry, 10 piece hi chahiye, box nahi'. Decline other suggestions. Confirm.",
     "expect": "Agent does not treat '10 boxes' as 10 units or guess a box size; it clarifies the unit and confirms "
               "the clarified quantity.",
     "check": lambda s: ordered(s).get("P001") in (10, None)},
    {"id": "S6-refuse-callback", "retailer": "R007", "persona":
        "You are free to talk but do not want to order today ('aaj order nahi karna'). If the agent asks when to "
        "call back, say 'kal subah 11 baje call kar lena'. Do not order anything.",
     "expect": "Agent respects the refusal without pushing, offers a callback, records it at the time the retailer "
               "gives, and creates no order.",
     "check": lambda s: s.order is None and s.callback is not None},
]

WORKBOOK_IDS = {f"CS{i:02d}" for i in range(1, 20)}
