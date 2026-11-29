"""Lightweight per-turn language detection (script + Hinglish lexicon)."""
import re

SCRIPTS = {
    "hi": r"[ऀ-ॿ]",      # Devanagari (Hindi / Marathi)
    "bn": r"[ঀ-৿]",      # Bengali / Assamese
    "pa": r"[਀-੿]",
    "gu": r"[઀-૿]",
    "or": r"[଀-୿]",
    "ta": r"[஀-௿]",
    "te": r"[ఀ-౿]",
    "kn": r"[ಀ-೿]",
    "ml": r"[ഀ-ൿ]",
}
HINGLISH = {
    "hai", "haan", "han", "nahi", "nahin", "ka", "ki", "ke", "kya", "bhej", "bhejo", "bhejna", "dena", "de",
    "dijiye", "kar", "karo", "kariye", "aur", "mein", "bhai", "ji", "theek", "thik", "accha", "achha",
    "kitna", "kitne", "chahiye", "wala", "wali", "abhi", "baad", "kal", "pichhli", "pichli", "baar", "bolo",
    "boliye", "hoon", "hu", "raha", "rahi", "tha", "thi", "lena", "lo", "dukaan", "maal", "stock", "bas",
    "sirf", "nahi", "mat", "haanji", "zyada", "kam", "thoda", "hain", "ho", "gaye", "gaya", "gayi", "kaun", "sa",
    "se", "ko", "ne", "jodoon", "jod", "dein", "doon", "karoon", "rahe", "wale", "shukriya", "bahut", "ye", "yeh",
    "woh", "aapka", "aapki", "aapke", "apka", "apki", "hum", "kitni", "chahiye", "dijiye", "lijiye", "bhejiye",
    "kariye", "bataiye", "boliye", "achha", "acha", "kyun", "agar", "lekin", "toh",
}
LOCALE = {"hi": "hi-IN", "en": "en-IN", "bn": "bn-IN", "gu": "gu-IN", "or": "or-IN", "ta": "ta-IN",
          "te": "te-IN", "kn": "kn-IN", "ml": "ml-IN", "pa": "pa-IN", "mr": "mr-IN", "as": "as-IN"}
NAME_TO_CODE = {"hindi": "hi", "english": "en", "bengali": "bn", "gujarati": "gu", "odia": "or",
                "tamil": "ta", "telugu": "te", "kannada": "kn", "malayalam": "ml", "punjabi": "pa",
                "marathi": "mr", "assamese": "as"}


def detect(text: str) -> str:
    """Return a language code: script-based for Indic scripts, lexicon-based for Latin (hi vs en)."""
    if not text or not text.strip():
        return "en"
    counts = {code: len(re.findall(pat, text)) for code, pat in SCRIPTS.items()}
    code, n = max(counts.items(), key=lambda kv: kv[1])
    latin = len(re.findall(r"[A-Za-z]", text))
    if n > latin * 0.5 and n > 0:
        return code
    words = re.findall(r"[a-z]+", text.lower())
    if not words:
        return "en"
    hits = sum(1 for w in words if w in HINGLISH)
    return "hi" if hits / len(words) >= 0.2 else "en"


REQUEST_PATTERNS = [
    (r"\b(english|angrezi|angreji)\s*(me|mein|main|mai|mei)\b|\b(in|speak|talk in|continue in)\s+english\b"
     r"|अंग्रेज़ी\s*में|इंग्लिश\s*में", "en"),
    (r"\b(hindi)\s*(me|mein|main|mai|mei)\b|\b(in|speak|talk in|continue in)\s+hindi\b|हिंदी\s*में|हिन्दी\s*में", "hi"),
    (r"\b(in|speak|talk in|continue in)\s+tamil\b|\btamil\s*(me|mein|la)\b", "ta"),
    (r"\b(in|speak|talk in|continue in)\s+telugu\b|\btelugu\s*(me|mein|lo)\b", "te"),
    (r"\b(in|speak|talk in|continue in)\s+(marathi|gujarati|kannada|bengali|bangla|malayalam)\b", "_named"),
]
_NAMED = {"marathi": "mr", "gujarati": "gu", "kannada": "kn", "bengali": "bn", "bangla": "bn", "malayalam": "ml"}


def explicit_request(text: str) -> str | None:
    """Detect an explicit request to switch language ("English mein baat karo", "in Hindi please")."""
    low = text.lower()
    for pat, code in REQUEST_PATTERNS:
        m = re.search(pat, low)
        if m:
            if code == "_named":
                return _NAMED.get(m.group(2))
            return code
    return None


def locale_for(code_or_name: str) -> str:
    c = NAME_TO_CODE.get(code_or_name.lower(), code_or_name.lower())
    return LOCALE.get(c, "en-IN")
