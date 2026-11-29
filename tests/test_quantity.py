import pytest

from app.nlu.language import detect
from app.nlu.quantity import parse_quantity, to_selling_units


@pytest.mark.parametrize("text,value,unit", [
    ("500 ml ke 15 aur 200 ml ke 10 de dijiye", 10, "unspecified"),
    ("dedh darjan bhej do", 1.5, "dozen"),
    ("pandrah piece", 15, "piece"),
    ("10 boxes", 10, "box"),
    ("2 peti", 2, "box"),
    ("१२ पीस", 12, "piece"),
    ("बारह पीस भेज दीजिए", 12, "piece"),
    ("dhai litre", 2.5, "litre"),
    ("send twenty pieces", 20, "piece"),
    ("sawa do darjan", 2.25, "dozen"),
])
def test_parse_primary(text, value, unit):
    q = parse_quantity(text).primary
    assert q is not None
    assert q.value == pytest.approx(value)
    assert q.unit == unit


def test_parse_keeps_all_mentions():
    q = parse_quantity("500 ml ke 15 aur 200 ml ke 10")
    assert [m.value for m in q.mentions] == [500, 15, 200, 10]


def test_relative_quantity_flagged():
    assert parse_quantity("send a few more than last time").relative == "few_more"
    assert parse_quantity("pichhli baar se thoda zyada bhej do").relative == "few_more"
    assert parse_quantity("utna hi bhej do jitna pichhli baar").relative == "same_as_last"


def test_conversions(engine):
    p001 = engine.repo.product("P001")            # Parachute 500 ml
    p006 = engine.repo.product("P006")            # Saffola Gold 1 litre
    p007 = engine.repo.product("P007")            # Saffola Gold 5 litre
    assert to_selling_units(1.5, "dozen", p001).units == 18
    assert to_selling_units(10, "litre", p006).units == 10      # README: 10 litres = 10 units
    assert to_selling_units(10, "litre", p007).units == 2
    assert not to_selling_units(7, "litre", p007).ok             # not a whole number of 5 L packs
    box = to_selling_units(10, "box", p001)
    assert not box.ok and box.needs_clarification               # never guess box size (CS07)
    assert not to_selling_units(2, "kg", p001).ok                # kg makes no sense for oil in ml


@pytest.mark.parametrize("text,code", [
    ("Theek hai, lekin abhi se hum English mein baat karenge", "en"),
    ("Can we continue in English please", "en"),
    ("ab Hindi mein boliye", "hi"),
    ("please speak in Tamil", "ta"),
    ("Parachute 500 ml ke 6 piece", None),
])
def test_explicit_language_request(text, code):
    from app.nlu.language import explicit_request
    assert explicit_request(text) == code


@pytest.mark.parametrize("text,lang", [
    ("Haan bataiye, Parachute ka stock thoda kam hai", "hi"),
    ("हाँ बताइए, पैराशूट का स्टॉक कम है", "hi"),
    ("Actually let's continue in English, I need fifteen bottles", "en"),
    ("Parachute Coconut Oil 500 ml, 12 piece add ho gaye hain. Aur kaun sa item chahiye?", "hi"),
    ("Your order is placed with the distributor. Thank you and have a good day.", "en"),
    ("Send it to me", "en"),
    ("Please add 4 Saffola Gold 1 litre as well", "en"),
    ("ஆமாம், பாராசூட் வேண்டும்", "ta"),
])
def test_language(text, lang):
    assert detect(text) == lang
