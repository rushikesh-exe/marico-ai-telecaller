"""Deterministic parser for colloquial Hindi / English / Hinglish quantities and units.

Examples: "dedh darjan" -> 18 pieces, "dhai litre" -> 2.5 litre, "10 boxes" -> box (needs
clarification: Product_Master has no units-per-box), "pandrah" -> 15, "१२ पीस" -> 12 pieces.
"""
import re
from dataclasses import dataclass, field

from app.data.repository import Product

DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

NUMBER_WORDS = {
    # English
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "twenty five": 25,
    "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
    "hundred": 100, "a hundred": 100,
    # Hindi (romanised)
    "ek": 1, "do": 2, "teen": 3, "tin": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6,
    "chhah": 6, "che": 6, "saat": 7, "aath": 8, "nau": 9, "das": 10, "gyarah": 11, "gyara": 11,
    "barah": 12, "bara": 12, "terah": 13, "chaudah": 14, "pandrah": 15, "pandra": 15, "solah": 16,
    "satrah": 17, "atharah": 18, "unnis": 19, "bees": 20, "bis": 20, "pachchis": 25, "pachees": 25,
    "pachchees": 25, "tees": 30, "chalis": 40, "chaalis": 40, "pachaas": 50, "pachas": 50, "saath": 60,
    "sattar": 70, "assi": 80, "nabbe": 90, "sau": 100, "ek sau": 100,
    # Hindi (Devanagari)
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "छह": 6, "छः": 6, "सात": 7, "आठ": 8,
    "नौ": 9, "दस": 10, "ग्यारह": 11, "बारह": 12, "तेरह": 13, "चौदह": 14, "पंद्रह": 15, "पन्द्रह": 15,
    "सोलह": 16, "सत्रह": 17, "अठारह": 18, "उन्नीस": 19, "बीस": 20, "पच्चीस": 25, "तीस": 30,
    "चालीस": 40, "पचास": 50, "साठ": 60, "सत्तर": 70, "अस्सी": 80, "नब्बे": 90, "सौ": 100,
}

FRACTIONS = {"dedh": 1.5, "डेढ़": 1.5, "डेढ": 1.5, "dhai": 2.5, "dhaai": 2.5, "ढाई": 2.5,
             "aadha": 0.5, "adha": 0.5, "आधा": 0.5, "half": 0.5}
MODIFIERS = {"sawa": 0.25, "सवा": 0.25, "saadhe": 0.5, "sadhe": 0.5, "साढ़े": 0.5, "paune": -0.25,
             "पौने": -0.25}

UNIT_WORDS = {
    "piece": ["piece", "pieces", "pcs", "pc", "pis", "peece", "nag", "पीस", "नग", "unit", "units",
              "bottle", "bottles", "botal", "बोतल", "packet", "packets", "pack", "packs", "pouch", "pouches",
              "sachet", "sachets", "jar", "jars", "dabbi", "tube"],
    "dozen": ["dozen", "dozens", "darjan", "darjen", "दर्जन"],
    "box": ["box", "boxes", "dabba", "dabbe", "डब्बा", "डिब्बा", "डब्बे", "peti", "petti", "पेटी", "case",
            "cases", "carton", "cartons", "crate", "crates", "outer", "outers"],
    "litre": ["litre", "litres", "liter", "liters", "ltr", "l", "लीटर"],
    "kg": ["kg", "kgs", "kilo", "kilos", "किलो"],
    "ml": ["ml", "एमएल"],
    "g": ["g", "gm", "gms", "gram", "grams", "ग्राम"],
}
UNIT_LOOKUP = {w: u for u, words in UNIT_WORDS.items() for w in words}

RELATIVE_PATTERNS = [
    (r"(few|thoda|thode|kuch)\s+(more|zyada|jyada|adhik)", "few_more"),
    (r"(same|utna|utne|wahi|vahi)\s*(as|hi)?\s*(last|pichhli|pichli|pichhle)?", "same_as_last"),
    (r"(double|dugna|dogna)", "double"),
    (r"थोड़ा\s*(ज़्यादा|ज्यादा)|कुछ\s*(ज़्यादा|ज्यादा)", "few_more"),
    (r"उतना\s*ही|पिछली\s*बार\s*जितना", "same_as_last"),
]


@dataclass
class QuantityMention:
    value: float
    unit: str            # piece | dozen | box | litre | kg | ml | g | unspecified
    text: str


@dataclass
class ParsedQuantity:
    mentions: list[QuantityMention] = field(default_factory=list)
    relative: str | None = None

    @property
    def primary(self) -> QuantityMention | None:
        counts = [m for m in self.mentions if m.unit in ("piece", "dozen", "box", "unspecified")]
        return (counts or self.mentions or [None])[-1]


def _tokens(text: str) -> list[str]:
    t = text.lower().translate(DEVANAGARI_DIGITS)
    t = re.sub(r"(\d)([a-zA-Zऀ-ॿ])", r"\1 \2", t)
    return re.findall(r"\d+(?:\.\d+)?|[a-z]+|[ऀ-ॿ]+", t)


def _number_at(tokens: list[str], i: int) -> tuple[float | None, int]:
    """Return (value, tokens consumed) for a number starting at tokens[i]."""
    tok = tokens[i]
    if re.fullmatch(r"\d+(?:\.\d+)?", tok):
        return float(tok), 1
    if tok in FRACTIONS:
        if i + 1 < len(tokens) and tokens[i + 1] in ("sau", "सौ", "hundred"):
            return FRACTIONS[tok] * 100, 2
        return FRACTIONS[tok], 1
    if tok in MODIFIERS and i + 1 < len(tokens):
        base, used = _number_at(tokens, i + 1)
        if base is not None:
            scale = 100 if base >= 100 else 1          # "sawa sau" = 125, "sawa do" = 2.25
            return base + MODIFIERS[tok] * scale, used + 1
        if tokens[i + 1] in UNIT_LOOKUP:   # "sawa darjan" -> 1.25 x
            return 1 + MODIFIERS[tok], 1
    if i + 1 < len(tokens) and f"{tok} {tokens[i + 1]}" in NUMBER_WORDS:
        return float(NUMBER_WORDS[f"{tok} {tokens[i + 1]}"]), 2
    if tok in NUMBER_WORDS:
        # "do" is also an English word; only accept it as 2 when followed by a unit or number context
        if tok == "do" and not (i + 1 < len(tokens) and (tokens[i + 1] in UNIT_LOOKUP or tokens[i + 1] in ("sau",))):
            return None, 0
        return float(NUMBER_WORDS[tok]), 1
    return None, 0


def parse_quantity(text: str) -> ParsedQuantity:
    out = ParsedQuantity()
    low = text.lower()
    for pat, label in RELATIVE_PATTERNS:
        if re.search(pat, low):
            out.relative = label
            break
    tokens = _tokens(text)
    i = 0
    while i < len(tokens):
        val, used = _number_at(tokens, i)
        if val is None:
            i += 1
            continue
        j = i + used
        unit = "unspecified"
        if j < len(tokens) and tokens[j] in UNIT_LOOKUP:
            unit = UNIT_LOOKUP[tokens[j]]
            j += 1
            # "2 darjan piece" -> dozen
        out.mentions.append(QuantityMention(val, unit, " ".join(tokens[i:j])))
        i = j
    return out


@dataclass
class Conversion:
    ok: bool
    units: int = 0
    note: str = ""
    needs_clarification: bool = False


def to_selling_units(value: float, unit: str, product: Product) -> Conversion:
    """Convert a spoken quantity into the product's selling units. Never guess box sizes."""
    unit = (unit or "piece").lower()
    if unit in ("piece", "pieces", "unit", "units", "unspecified", "pack", "packet", "bottle", "pouch",
                "sachet", "jar"):
        units = value
        note = ""
    elif unit == "dozen":
        units = value * 12
        note = f"{value:g} dozen = {value * 12:g} units"
    elif unit in ("box", "case", "carton", "peti", "crate"):
        return Conversion(False, needs_clarification=True,
                          note=("Units per box/case are not defined in Product_Master. Ask the retailer how "
                                "many pieces they mean; do not assume a box size."))
    elif unit in ("litre", "liter", "l", "ml", "kg", "g", "gram"):
        base = value * (1000 if unit in ("litre", "liter", "l", "kg") else 1)
        base_unit = "ml" if unit in ("litre", "liter", "l", "ml") else "g"
        if product.pack_base_unit != base_unit or product.pack_amount <= 0:
            return Conversion(False, needs_clarification=True,
                              note=f"'{unit}' does not match pack size {product.pack_size}; ask how many packs.")
        units = base / product.pack_amount
        note = f"{value:g} {unit} of {product.pack_size} packs = {units:g} units"
    else:
        return Conversion(False, needs_clarification=True, note=f"Unknown unit '{unit}'.")
    if abs(units - round(units)) > 1e-6:
        return Conversion(False, needs_clarification=True,
                          note=f"{value:g} {unit} is {units:g} packs of {product.pack_size}, not a whole number; "
                               "ask the retailer to choose a whole quantity.")
    units = int(round(units))
    if units <= 0:
        return Conversion(False, needs_clarification=True, note="Quantity must be positive.")
    return Conversion(True, units=units, note=note)
