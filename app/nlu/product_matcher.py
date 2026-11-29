"""Fuzzy product search with Hinglish / Devanagari aliases and pack-size disambiguation."""
import re

from rapidfuzz import fuzz

from app.data.repository import Product, Repository

ALIASES = {
    "parachute": ["parachute", "parashoot", "parashut", "पैराशूट", "blue bottle", "neeli bottle", "नीली बोतल"],
    "saffola": ["saffola", "safola", "सफोला", "सफ़ोला"],
    "livon": ["livon", "lewon", "लिवॉन", "लिवोन"],
    "set wet": ["set wet", "setwet", "सेट वेट"],
    "nihar": ["nihar", "निहार"],
    "coconut oil": ["coconut oil", "nariyal tel", "nariyal ka tel", "नारियल तेल", "naariyal"],
    "edible oil": ["cooking oil", "khane ka tel", "refined", "खाने का तेल"],
    "gold": ["gold", "गोल्ड"],
    "active": ["active", "एक्टिव"],
    "oats": ["oats", "ओट्स", "jai"],
    "masala oats": ["masala oats", "मसाला ओट्स"],
    "honey": ["honey", "shahad", "shahed", "शहद", "हनी"],
    "peanut butter": ["peanut butter", "मूंगफली", "पीनट बटर"],
    "serum": ["serum", "सीरम"],
    "hair gel": ["gel", "hair gel", "जेल"],
    "deodorant": ["deo", "deodorant", "डियो", "perfume spray"],
    "hair cream": ["hair cream", "cream", "क्रीम"],
    "jasmine": ["jasmine", "chameli", "चमेली"],
    "aloe vera": ["aloe", "aloe vera", "एलोवेरा"],
}
SMALL = ["small", "chhota", "chhoti", "chota", "choti", "छोटा", "छोटी", "smallest"]
BIG = ["big", "bada", "badi", "large", "बड़ा", "बड़ी", "biggest", "jumbo"]
SIZE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(ml|l|ltr|litre|liter|g|gm|gram|kg|किलो|लीटर)", re.I)


def _canon(query: str) -> str:
    q = query.lower()
    for canon, words in ALIASES.items():
        if canon in q:
            continue
        for w in sorted(words, key=len, reverse=True):
            pat = (r"\b" + re.escape(w) + r"\b") if re.search(r"[a-z]", w) else re.escape(w)
            if re.search(pat, q):
                q = re.sub(pat, canon, q)
                break
    return q


def _size_in_query(query: str) -> tuple[float, str] | None:
    m = SIZE_RE.search(query.lower().replace("लीटर", "litre").replace("किलो", "kg"))
    if not m:
        return None
    v, u = float(m.group(1)), m.group(2).lower()
    if u in ("l", "ltr", "litre", "liter"):
        return v * 1000, "ml"
    if u == "kg":
        return v * 1000, "g"
    if u == "ml":
        return v, "ml"
    return v, "g"


PRODUCT_KEYWORDS = ["coconut oil", "gold", "active", "masala oats", "oats", "honey", "peanut butter", "serum",
                    "hair gel", "deodorant", "hair cream", "jasmine", "aloe vera", "edible oil"]
BOTTLE = ["bottle", "botal", "बोतल", "shishi"]


def _keyword_filter(q: str, pool: list[Product]) -> list[Product]:
    for kw in PRODUCT_KEYWORDS:
        if kw in q:
            hit = [p for p in pool if kw in f"{p.name} {p.category}".lower()]
            if kw == "oats" and "masala" not in q:
                hit = [p for p in hit if "masala" not in p.name.lower()] or hit
            if hit:
                pool = hit
    return pool


def search(repo: Repository, query: str, limit: int = 5) -> dict:
    q = _canon(query)
    size = _size_in_query(q)
    products = list(repo.products.values())
    brands = [b for b in {p.brand.lower() for p in products} if b in q]

    if brands:
        pool = [p for p in products if p.brand.lower() in brands]
    else:
        scored = sorted(((max(fuzz.token_set_ratio(q, f"{p.brand} {p.name} {p.category}".lower()),
                               fuzz.partial_ratio(q, p.name.lower())), p) for p in products), key=lambda x: -x[0])
        pool = [p for s, p in scored if s >= max(55, scored[0][0] - 12)]
    pool = _keyword_filter(q, pool)
    if any(w in q for w in BOTTLE):
        pool = [p for p in pool if p.pack_base_unit == "ml"] or pool
    if size:
        exact = [p for p in pool if abs(p.pack_amount - size[0]) < 1e-6 and p.pack_base_unit == size[1]]
        pool = exact or pool
    if any(w in q for w in SMALL) and pool:
        m = min(p.pack_amount for p in pool)
        pool = [p for p in pool if p.pack_amount == m]
    elif any(w in q for w in BIG) and pool:
        m = max(p.pack_amount for p in pool)
        pool = [p for p in pool if p.pack_amount == m]

    def rank(p: Product) -> float:
        return fuzz.token_set_ratio(q, f"{p.brand} {p.name} {p.pack_size}".lower())

    candidates = sorted(pool, key=lambda p: -rank(p))[:limit]
    ambiguous = len(candidates) > 1
    return {
        "query": query,
        "ambiguous": ambiguous,
        "candidates": [p.to_dict() for p in candidates],
        "hint": ("Several SKUs match. Ask the retailer which product/pack size they mean before adding."
                 if ambiguous else "Single match."),
    }
