"""Runtime configuration, read from environment / .env."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
# Empty/placeholder credentials would shadow real ones (ant profile / other AWS auth), so drop them.
for _var in ("ANTHROPIC_API_KEY", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_BEARER_TOKEN_BEDROCK"):
    _val = os.environ.get(_var, "").strip()
    if not _val or _val.startswith("paste-"):
        os.environ.pop(_var, None)

DATA_PATH = Path(os.getenv("DATA_PATH", str(ROOT / "data" / "raw" / "marico_synthetic_data.xlsx")))
PROCESSED_DB = ROOT / "data" / "processed" / "marico.db"
OUTPUT_DIR = ROOT / "outputs"
WEB_DIR = ROOT / "web"

# Provider: "anthropic" (Claude API key / ant profile) or "bedrock" (Amazon Bedrock, AWS credentials).
CLAUDE_PROVIDER = os.getenv("CLAUDE_PROVIDER", "anthropic").strip().lower()
AWS_REGION = os.getenv("AWS_REGION", "us-east-1")

# Claude settings. Opus 5.5 is the default; switch to claude-sonnet-5-5 / claude-haiku-5-5
# via CLAUDE_MODEL if first-token latency is too high for live voice.
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-haiku-5-5")
CLAUDE_EFFORT = os.getenv("CLAUDE_EFFORT", "low")
# "off" turns thinking off for voice latency where the model allows it (Haiku 5.5: disabled;
# Sonnet 5.5: between_tools). Opus 5.5 always thinks; effort is its only control.
CLAUDE_THINKING = os.getenv("CLAUDE_THINKING", "adaptive").strip().lower()


def thinking_param(model: str) -> dict | None:
    if CLAUDE_THINKING != "off":
        return None
    m = model.lower()
    if "haiku-5-5" in m:
        return {"type": "disabled"}
    if "sonnet-5-5" in m:
        return {"type": "between_tools"}
    return None
CLAUDE_MAX_TOKENS = int(os.getenv("CLAUDE_MAX_TOKENS", "8000"))
# Server-side refusal fallback (beta). Not available on Bedrock. Set CLAUDE_FALLBACKS=0 to disable.
CLAUDE_FALLBACKS = os.getenv("CLAUDE_FALLBACKS", "1") == "1" and CLAUDE_PROVIDER == "anthropic"
FALLBACK_BETA = "server-side-fallback-2026-07-01"

# Model used by the evaluation harness for the simulated retailer and the judge (test scaffolding).
SIM_MODEL = os.getenv("SIM_MODEL", "claude-haiku-5-5")

# Hard spend cap across all Claude calls (USD, persistent ledger in outputs/spend_ledger.jsonl).
SPEND_CAP_USD = float(os.getenv("SPEND_CAP_USD", "4"))
SPEND_RESERVE_USD = float(os.getenv("SPEND_RESERVE_USD", "0.50"))   # headroom for one in-flight request
PRICE_SAFETY_MULTIPLIER = float(os.getenv("PRICE_SAFETY_MULTIPLIER", "1.25"))


def model_id(model: str) -> str:
    """Bedrock model IDs carry an 'anthropic.' prefix; first-party IDs are bare."""
    if CLAUDE_PROVIDER == "bedrock" and not model.startswith(("anthropic.", "us.", "eu.", "apac.", "global.")):
        return f"anthropic.{model}"
    return model

# Business assumptions (documented in docs/business_logic.md).
AS_OF_DATE = os.getenv("AS_OF_DATE")          # default: snapshot date inferred from data
LEAD_TIME_DAYS = 2                             # distributor delivery lead time
CALL_COST_INR = 10.0                           # all-in AI cost per call (assumption)
CONTRIBUTION_MARGIN = 0.05                     # contribution margin on order value (assumption)
HUMAN_HANDOFF_COST_INR = 50.0                  # cost of a human rep handling an escalation
CROSS_SELL_MIN_PROB = 0.25
MAX_OFFERS_PER_CALL = 2
ANOMALY_TAIL_PROB = 0.01
