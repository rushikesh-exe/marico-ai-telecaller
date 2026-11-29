"""Runtime configuration, read from environment / .env."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

DATA_PATH = Path(os.getenv("DATA_PATH", str(ROOT / "data" / "raw" / "marico_synthetic_data.xlsx")))
PROCESSED_DB = ROOT / "data" / "processed" / "marico.db"
OUTPUT_DIR = ROOT / "outputs"
WEB_DIR = ROOT / "web"

# Claude settings. Opus 5.5 is the default; switch to claude-sonnet-5-5 / claude-haiku-5-5
# via CLAUDE_MODEL if first-token latency is too high for live voice.
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")
CLAUDE_EFFORT = os.getenv("CLAUDE_EFFORT", "low")
CLAUDE_MAX_TOKENS = int(os.getenv("CLAUDE_MAX_TOKENS", "8000"))
# Server-side refusal fallback (beta). Set CLAUDE_FALLBACKS=0 to disable.
CLAUDE_FALLBACKS = os.getenv("CLAUDE_FALLBACKS", "1") == "1"
FALLBACK_BETA = "server-side-fallback-2026-07-01"

# Model used by the evaluation harness for the simulated retailer and the judge.
SIM_MODEL = os.getenv("SIM_MODEL", CLAUDE_MODEL)

# Business assumptions (documented in docs/business_logic.md).
AS_OF_DATE = os.getenv("AS_OF_DATE")          # default: snapshot date inferred from data
LEAD_TIME_DAYS = 2                             # distributor delivery lead time
CALL_COST_INR = 10.0                           # all-in AI cost per call (assumption)
CONTRIBUTION_MARGIN = 0.05                     # contribution margin on order value (assumption)
HUMAN_HANDOFF_COST_INR = 50.0                  # cost of a human rep handling an escalation
CROSS_SELL_MIN_PROB = 0.25
MAX_OFFERS_PER_CALL = 2
ANOMALY_TAIL_PROB = 0.01
