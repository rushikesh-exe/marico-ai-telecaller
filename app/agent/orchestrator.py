"""Call session: Claude streaming tool loop over the deterministic tools."""
import logging
import re
import time
import uuid
from datetime import datetime
from typing import AsyncIterator

import anthropic

from app import config
from app.agent.order_state import OrderState
from app.agent.prompts import call_context, system_blocks
from app.agent.tools import TOOLS, ToolExecutor, tool_result_text
from app.engine import Engine
from app.integration.schemas import CallOutcome
from app.llm import get_client as client
from app.nlu.language import detect, explicit_request, locale_for
from app.spend import BudgetExceeded, ledger

log = logging.getLogger("saathi")
MAX_TOOL_ROUNDS = 8
LOW_CONFIDENCE = 0.6
LANG_NAMES = {"hi": "Hindi (Devanagari script)", "en": "English", "ta": "Tamil", "te": "Telugu", "gu": "Gujarati",
              "mr": "Marathi", "kn": "Kannada", "ml": "Malayalam", "bn": "Bengali", "or": "Odia", "as": "Assamese",
              "pa": "Punjabi"}
_auto_cache = True          # top-level cache_control; switched off if a provider rejects it


class CallSession:
    def __init__(self, engine: Engine, retailer_id: str, call_id: str | None = None):
        self.engine = engine
        self.retailer = engine.repo.retailer(retailer_id)
        self.call_id = call_id or f"CALL-{uuid.uuid4().hex[:8].upper()}"
        self.started_at = datetime.now().astimezone()
        self.recs = engine.recommender.recommend(self.retailer.retailer_id)
        self.state = OrderState(engine.repo, engine.demand, self.retailer.retailer_id, self.call_id,
                                recommender=engine.recommender)
        self.state.recommended = {i["sku"]: i["recommended_units"] for i in self.recs["replenish"]}
        self.tools = ToolExecutor(engine, self.state, self)
        self.messages: list[dict] = []
        self.transcript: list[dict] = []
        self.events: list[dict] = []
        self.callback = None
        self.complaints: list[dict] = []
        self.escalation = None
        self.offers: list[dict] = []
        self.insights: list[dict] = []
        self.do_not_call = False
        self.order = None
        self.outcome: str | None = None
        self.summary = ""
        self.ended = False
        self.current_language = self._lang_code(self.retailer.language)
        self.languages_used = [self.current_language]
        self.lang_lock: str | None = None
        self.use_fallbacks = config.CLAUDE_FALLBACKS
        self.latencies: list[float] = []

    @staticmethod
    def _lang_code(name: str) -> str:
        from app.nlu.language import NAME_TO_CODE
        return NAME_TO_CODE.get(name.lower(), "hi")

    def _refine(self, code: str) -> str:
        """Script-based detection cannot tell Marathi from Hindi or Assamese from Bengali."""
        pref = self._lang_code(self.retailer.language)
        if code == "hi" and pref == "mr":
            return "mr"
        if code == "bn" and pref == "as":
            return "as"
        return code

    # ----- lifecycle -----
    def end(self, outcome: str, summary: str):
        self.outcome, self.summary, self.ended = outcome, summary, True
        self.engine.oms.save_call(self.outcome_record())

    def outcome_record(self) -> CallOutcome:
        return CallOutcome(
            call_id=self.call_id, retailer_id=self.retailer.retailer_id, retailer_name=self.retailer.name,
            outcome=self.outcome or "IN_PROGRESS", started_at=self.started_at,
            ended_at=datetime.now().astimezone() if self.ended else None, summary=self.summary,
            languages_used=self.languages_used, order_id=self.order.order_id if self.order else None,
            order_value_inr=self.order.order_value_inr if self.order else 0.0, callback=self.callback,
            complaints=self.complaints, escalation=self.escalation, do_not_call_requested=self.do_not_call,
            market_insights=self.insights, offers=self.offers, transcript=self.transcript)

    def snapshot(self) -> dict:
        return {"call_id": self.call_id, "retailer_id": self.retailer.retailer_id, "identity": self.state.identity,
                "cart": self.state.cart(), "readback_done": self.state.readback_signature == self.state.signature()
                and bool(self.state.lines), "order": self.order.model_dump(mode="json") if self.order else None,
                "callback": self.callback, "complaints": self.complaints, "escalation": self.escalation,
                "offers": self.offers, "insights": self.insights, "do_not_call": self.do_not_call,
                "outcome": self.outcome, "ended": self.ended, "language": self.current_language,
                "locale": locale_for(self.current_language), "languages_used": self.languages_used}

    # ----- turns -----
    def _opening(self) -> dict:
        ctx = call_context(self.engine, self.retailer.retailer_id, self.recs)
        return {"role": "user", "content": [
            {"type": "text", "text": ctx},
            {"type": "text", "text": "[The call has connected and the retailer has picked up. Start the call.]"}]}

    async def prewarm(self) -> dict:
        """max_tokens=0 request: writes the prompt cache for this call's exact opening prefix so the
        greeting has warm-cache latency. Zero output tokens; one small cache write (~$0.001 on Haiku)."""
        ledger.check("prewarm")
        p = {**self._params(), "messages": [self._opening()], "max_tokens": 0}
        try:
            if self.use_fallbacks:
                resp = await client().beta.messages.create(**p, betas=[config.FALLBACK_BETA],
                                                           extra_body={"fallbacks": "default"})
            else:
                resp = await client().messages.create(**p)
        except anthropic.APIError as e:
            return {"ok": False, "error": str(e)[:200]}
        ledger.record(config.CLAUDE_MODEL, resp.usage, "prewarm")
        return {"ok": True, "cache_write": resp.usage.cache_creation_input_tokens,
                "cache_read": resp.usage.cache_read_input_tokens}

    async def start(self) -> AsyncIterator[dict]:
        self.messages.append(self._opening())
        async for ev in self._run():
            yield ev

    async def user_turn(self, text: str, confidence: float | None = None) -> AsyncIterator[dict]:
        text = text.strip()
        lang = self._refine(detect(text))
        if lang == "en" and len(text.split()) < 3:      # "OK" / "yes" alone is not a language switch
            lang = self.current_language
        requested = explicit_request(text)
        if requested:                                   # explicit request wins and stays until changed
            lang = self.lang_lock = requested
        elif self.lang_lock and lang != self.lang_lock:
            # keep the requested language unless the retailer clearly switched script (e.g. Devanagari)
            if not re.search(r"[ऀ-ൿ]", text):
                lang = self.lang_lock
            else:
                self.lang_lock = None
        switched = lang != self.current_language
        if lang != self.current_language:
            self.current_language = lang
            if lang not in self.languages_used:
                self.languages_used.append(lang)
        self.transcript.append({"role": "retailer", "text": text, "lang": lang, "confidence": confidence,
                                "t": datetime.now().isoformat(timespec="seconds")})
        content = [{"type": "text", "text": text}]
        pref = self._lang_code(self.retailer.language)
        if lang == "hi" and not re.search(r"[ऀ-ॿ]", text):
            # typed / romanised Hindi: keep replies in Devanagari so the hi-IN voice pronounces them well
            content.append({"type": "text", "text": "[Reply in Hindi written in Devanagari script.]"})
        elif switched or lang != pref:
            # Deterministic language steering: the model mirrors the retailer's current language.
            name = LANG_NAMES.get(lang, "the retailer's language")
            content.append({"type": "text", "text": f"[Language: the retailer is now speaking {name}. "
                                                    f"Reply only in {name}.]"})
        if confidence is not None and confidence < LOW_CONFIDENCE:
            self.tools.signals.low_confidence_turns += 1
            advice = self.engine.escalation.advise(self.tools.signals)
            content.append({"type": "text", "text": f"[Speech-recognition warning: confidence {confidence:.2f}. "
                                                    f"{advice}]"})
        self.messages.append({"role": "user", "content": content})
        async for ev in self._run():
            yield ev

    def _params(self) -> dict:
        p = dict(model=config.model_id(config.CLAUDE_MODEL), max_tokens=config.CLAUDE_MAX_TOKENS,
                 system=system_blocks(self.engine), tools=TOOLS, messages=self.messages,
                 output_config={"effort": config.CLAUDE_EFFORT})
        if _auto_cache:
            p["cache_control"] = {"type": "ephemeral"}
        thinking = config.thinking_param(config.CLAUDE_MODEL)
        if thinking:
            p["thinking"] = thinking
        return p

    def _stream(self):
        params = self._params()
        if self.use_fallbacks:
            return client().beta.messages.stream(**params, betas=[config.FALLBACK_BETA],
                                                 extra_body={"fallbacks": "default"})
        return client().messages.stream(**params)

    async def _run(self) -> AsyncIterator[dict]:
        global _auto_cache
        spoken: list[str] = []
        t0 = time.perf_counter()
        first_token = None
        for _ in range(MAX_TOOL_ROUNDS):
            try:
                ledger.check("agent turn")
                final, deltas = None, []
                async with self._stream() as stream:
                    async for event in stream:
                        if event.type == "text":
                            if first_token is None:
                                first_token = time.perf_counter() - t0
                            deltas.append(event.text)
                            yield {"type": "agent_delta", "text": event.text}
                    final = await stream.get_final_message()
                ledger.record(config.CLAUDE_MODEL, final.usage, "agent")
            except BudgetExceeded as e:
                yield {"type": "error", "message": str(e)}
                return
            except anthropic.BadRequestError as e:
                if self.use_fallbacks and "fallback" in str(e).lower():
                    log.warning("fallbacks rejected, retrying without: %s", e)
                    self.use_fallbacks = False
                    continue
                if _auto_cache and "cache_control" in str(e).lower():
                    log.warning("top-level cache_control rejected, using system breakpoint only: %s", e)
                    _auto_cache = False
                    continue
                yield {"type": "error", "message": f"Claude API error: {e.message}"}
                return
            except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as e:
                hint = ("Check AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY / AWS_REGION in .env and that Claude "
                        "model access is enabled in the Bedrock console." if config.CLAUDE_PROVIDER == "bedrock"
                        else "Set ANTHROPIC_API_KEY in .env or run `ant auth login`.")
                yield {"type": "error", "message": f"Claude credentials rejected ({e.status_code}). {hint}"}
                return
            except anthropic.APIConnectionError as e:
                yield {"type": "error", "message": f"Network error talking to Claude: {e}"}
                return
            except anthropic.APIStatusError as e:
                yield {"type": "error", "message": f"Claude API status {e.status_code}: {e.message}"}
                return
            except Exception as e:  # e.g. no credentials configured at all; never drop the call silently
                log.exception("agent turn failed")
                yield {"type": "error", "message": f"Claude is not available ({type(e).__name__}: {str(e)[:140]}). "
                                                   "Set ANTHROPIC_API_KEY in .env (see README) and restart."}
                return

            self.messages.append({"role": "assistant", "content": final.content})
            text = "".join(b.text for b in final.content if getattr(b, "type", "") == "text")
            if text.strip():
                spoken.append(text.strip())
            if final.stop_reason == "refusal":
                yield {"type": "error", "message": "The model declined this turn; escalating to a human."}
                self.escalation = {"trigger": "other", "summary": "model refusal", "priority": "medium"}
                break
            tool_uses = [b for b in final.content if getattr(b, "type", "") == "tool_use"]
            if not tool_uses:
                break
            results = []
            for tu in tool_uses:
                res = self.tools.execute(tu.name, dict(tu.input))
                self.transcript.append({"role": "tool", "text": f"{tu.name}({tool_result_text(dict(tu.input))}) -> "
                                                                f"{tool_result_text(res)[:400]}",
                                        "t": datetime.now().isoformat(timespec="seconds")})
                yield {"type": "tool", "name": tu.name, "input": dict(tu.input), "result": res}
                results.append({"type": "tool_result", "tool_use_id": tu.id, "content": tool_result_text(res)})
            self.messages.append({"role": "user", "content": results})
            yield {"type": "state", "state": self.snapshot()}

        reply = " ".join(spoken).strip()
        reply_lang = self._refine(detect(reply)) if reply else self.current_language
        self.transcript.append({"role": "agent", "text": reply, "lang": reply_lang,
                                "t": datetime.now().isoformat(timespec="seconds")})
        total = time.perf_counter() - t0
        self.latencies.append(total)
        yield {"type": "agent_done", "text": reply, "lang": reply_lang, "locale": locale_for(reply_lang),
               "first_token_s": round(first_token, 2) if first_token else None, "turn_s": round(total, 2)}
        yield {"type": "state", "state": self.snapshot()}
