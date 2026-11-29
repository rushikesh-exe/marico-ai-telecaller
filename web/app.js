// Marico Saathi call console: queue, WebSocket call, browser STT/TTS, live order and explanations.
const $ = (id) => document.getElementById(id);
const state = { queue: [], selected: null, ws: null, inCall: false, handsFree: false, locale: "hi-IN",
  agentBubble: null, sentenceBuf: "", speaking: 0, recog: null, listening: false, busy: false };

const fmtINR = (v) => "₹" + Number(v || 0).toLocaleString("en-IN", { maximumFractionDigits: 0 });
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// ---------------- queue ----------------
async function loadMeta() {
  try {
    const h = await (await fetch("/api/health")).json();
    $("meta").innerHTML = `${esc(h.provider)} · <b>${esc(h.model)}</b> · effort ${esc(h.effort)} · data as of ${esc(h.as_of)} · ${h.retailers} retailers · ${h.skus} SKUs<br>Spend guard: $${h.spend.spent_usd.toFixed(2)} of $${h.spend.cap_usd.toFixed(0)} cap`;
  } catch { $("meta").textContent = "server not reachable"; }
}
async function loadQueue() {
  state.queue = await (await fetch("/api/queue")).json();
  renderQueue();
}
function renderQueue() {
  const f = $("queueFilter").value.toLowerCase();
  $("queueList").innerHTML = state.queue
    .filter((p) => !f || JSON.stringify(p).toLowerCase().includes(f))
    .map((p) => `<div class="q-item ${p.decision === "EXCLUDE" ? "excluded" : ""} ${state.selected === p.retailer_id ? "selected" : ""}" data-id="${p.retailer_id}">
      <div class="q-top"><b>${esc(p.retailer_id)} · ${esc(p.name)}</b><span class="chip ${p.decision}">${p.decision.replace(/_/g, " ")}</span></div>
      <div class="q-sub">${esc(p.city)} · ${esc(p.language)} · ${esc(p.calling_window)} · P(due) ${p.p_due} · EV ${fmtINR(p.expected_value_inr)}</div>
      <div class="q-sub">${esc(p.reason)}</div></div>`).join("");
  document.querySelectorAll(".q-item").forEach((el) => el.addEventListener("click", () => selectRetailer(el.dataset.id)));
}
$("queueFilter").addEventListener("input", renderQueue);

async function selectRetailer(id) {
  if (state.inCall) return;
  const plan = state.queue.find((p) => p.retailer_id === id);
  state.selected = id; renderQueue();
  const d = await (await fetch(`/api/retailers/${id}`)).json();
  const r = d.retailer;
  state.locale = r.locale;
  $("retailerCard").classList.remove("empty");
  $("retailerCard").innerHTML = `<h3>${esc(r.name)} <span class="chip">${esc(r.retailer_id)}</span></h3>
    <div class="muted">${esc(r.outlet_type)} · ${esc(r.city)}, ${esc(r.state)} · Segment ${esc(r.segment)} · Distributor ${esc(r.distributor_id)}</div>
    <div class="muted">Language <b>${esc(r.language)}</b> (${esc(r.locale)}) · Window ${esc(r.calling_window)} · every ~${r.purchase_frequency_days} d · typical ${fmtINR(r.typical_order_value)}</div>
    <div class="muted">Brands: ${esc(r.preferred_brands.join(", "))} · CRM: ${esc(r.cross_sell_opportunity)}${r.do_not_call ? ' · <b style="color:var(--bad)">DO NOT CALL</b>' : ""}</div>`;
  $("startBtn").disabled = r.do_not_call;
  renderWhy(d, plan);
  if (!r.do_not_call) fetch(`/api/prewarm/${id}`, { method: "POST" }).then(() => loadMeta()).catch(() => {});
}

function renderWhy(d, plan) {
  const rec = d.recommendations;
  const rows = rec.replenish.map((i) => `<tr><td>${esc(i.product)}</td><td class="num">${i.last_order_units}/${i.previous_order_units}</td>
    <td class="num">${i.days_since_last_order}d</td><td class="num">${i.p_due}</td><td class="num">${i.nb_mean}→${i.nb_quantile}</td>
    <td class="num">${i.est_on_hand_units}</td><td class="num"><b>${i.recommended_units}</b></td><td class="num">${i.available_units}</td></tr>`).join("");
  const oos = rec.unavailable_usual_skus.map((i) => `<div class="flag bad">${esc(i.product)} is out of stock at the distributor → substitutes: ${esc((i.substitutes || []).map((s) => s.product_name + " " + s.pack_size).join(", ") || "none")}</div>`).join("");
  const cross = rec.cross_sell.map((c) => `<tr><td>${esc(c.product)}</td><td class="num">${c.peer_adoption}</td><td class="num">${c.p_adopt}</td>
    <td class="num">${c.starter_units}</td><td>${c.matches_opportunity ? "CRM match" : ""}${c.preferred_brand ? " pref. brand" : ""}</td></tr>`).join("");
  const up = rec.upsell.map((u) => `<div class="flag">Upsell ${esc(u.from_sku)} → ${esc(u.to_product)} (${u.per_unit_saving_pct}% cheaper per ml/g)</div>`).join("");
  $("why").classList.remove("muted");
  $("why").innerHTML = `<div class="flag">When to call: ${esc(plan ? plan.reason : d.plan.reason)} · priority ${d.plan.priority}</div>
    <h4>Replenishment (Gamma-Poisson → Negative Binomial quantile)</h4>
    <table><tr><th>SKU</th><th class="num">last/prev</th><th class="num">ago</th><th class="num">P(due)</th><th class="num">NB μ→q</th><th class="num">on-hand est</th><th class="num">rec</th><th class="num">stock</th></tr>${rows}</table>
    ${oos}
    <h4>Cross-sell (Beta-Binomial peer adoption, Thompson-ranked)</h4>
    <table><tr><th>SKU</th><th class="num">peers</th><th class="num">P(adopt)</th><th class="num">starter</th><th>signal</th></tr>${cross || '<tr><td colspan="5" class="muted">No candidate above 0.25</td></tr>'}</table>
    ${up}
    <p class="muted">Rec qty = NB quantile at service level τ (0.75 fast / 0.60 slow movers) over the retailer's revealed reorder cycle + lead time, minus estimated on-hand stock, capped at distributor stock.</p>`;
}

// ---------------- transcript ----------------
function addMsg(role, text, tag) {
  const el = document.createElement("div");
  el.className = `msg ${role}`;
  el.innerHTML = (tag ? `<span class="tag">${esc(tag)}</span>` : "") + `<span class="body">${esc(text)}</span>`;
  $("transcript").appendChild(el);
  $("transcript").scrollTop = 1e9;
  return el;
}
function setStatus(text, cls = "") { $("status").textContent = text; $("status").className = "status " + cls; }

// ---------------- TTS ----------------
let voices = [];
function loadVoices() { voices = speechSynthesis.getVoices(); }
if ("speechSynthesis" in window) { loadVoices(); speechSynthesis.onvoiceschanged = loadVoices; }
function pickVoice(locale) {
  const base = locale.split("-")[0];
  const cands = voices.filter((v) => v.lang.replace("_", "-").toLowerCase() === locale.toLowerCase());
  const loose = voices.filter((v) => v.lang.toLowerCase().startsWith(base));
  const pool = cands.length ? cands : loose;
  return pool.find((v) => /natural|online|neural/i.test(v.name)) || pool[0] || null;
}
function speak(text, locale) {
  if (!$("ttsChk").checked || !("speechSynthesis" in window) || !text.trim()) { maybeListen(); return; }
  const u = new SpeechSynthesisUtterance(text);
  u.lang = locale; const v = pickVoice(locale); if (v) u.voice = v;
  u.rate = 1.02;
  state.speaking++; setStatus("Saathi speaking…", "speaking"); stopListening();
  u.onend = u.onerror = () => { state.speaking = Math.max(0, state.speaking - 1); if (!state.speaking) maybeListen(); };
  speechSynthesis.speak(u);
}
function flushSentences(final, locale) {
  const re = /^(.+?[.!?।]+)(\s|$)/s;
  let m;
  while ((m = state.sentenceBuf.match(re))) { speak(m[1], locale); state.sentenceBuf = state.sentenceBuf.slice(m[0].length); }
  if (final && state.sentenceBuf.trim()) { speak(state.sentenceBuf, locale); state.sentenceBuf = ""; }
}

// ---------------- STT ----------------
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
function sttLocale() { return $("sttLang").value === "auto" ? state.locale : $("sttLang").value; }
function startListening() {
  if (!SR || state.listening || !state.inCall || state.busy || state.speaking) return;
  const r = new SR();
  r.lang = sttLocale(); r.interimResults = true; r.continuous = false; r.maxAlternatives = 1;
  let interimEl = null;
  r.onresult = (e) => {
    const res = e.results[e.results.length - 1];
    const text = res[0].transcript;
    if (!res.isFinal) {
      if (!interimEl) interimEl = addMsg("retailer interim", text, "…listening");
      else interimEl.querySelector(".body").textContent = text;
      return;
    }
    if (interimEl) interimEl.remove();
    const conf = res[0].confidence || null;
    sendUser(text, conf);
  };
  r.onerror = (e) => { if (interimEl) interimEl.remove(); if (e.error !== "no-speech" && e.error !== "aborted") addMsg("system", "Mic: " + e.error); };
  r.onend = () => { state.listening = false; if (state.inCall && !state.busy && !state.speaking && state.handsFree) setTimeout(startListening, 250); else if (!state.busy) setStatus(state.inCall ? "Your turn (mic idle)" : "Idle"); };
  state.recog = r; state.listening = true; setStatus(`Listening (${r.lang})…`, "listening");
  try { r.start(); } catch { state.listening = false; }
}
function stopListening() { if (state.recog && state.listening) { try { state.recog.abort(); } catch {} } state.listening = false; }
function maybeListen() { if (state.handsFree && state.inCall && !state.busy) startListening(); else if (state.inCall && !state.busy) setStatus("Your turn: speak (hands-free) or type"); }

// ---------------- call ----------------
function resetPanels() {
  $("transcript").innerHTML = ""; $("actions").innerHTML = ""; $("cart").innerHTML = '<p class="muted">No lines yet.</p>';
  $("flags").innerHTML = ""; $("orderJson").textContent = "No confirmed order yet.";
}
function startCall() {
  if (!state.selected) return;
  resetPanels();
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws/call/${state.selected}`);
  state.ws = ws; state.inCall = true; state.busy = true;
  setStatus("Dialling…"); toggleCallUi(true);
  ws.onmessage = (e) => onEvent(JSON.parse(e.data));
  ws.onclose = () => { state.inCall = false; stopListening(); toggleCallUi(false); setStatus("Call ended"); };
}
function endCall() {
  if (state.ws && state.ws.readyState === 1) state.ws.send(JSON.stringify({ type: "hangup" }));
  speechSynthesis.cancel(); stopListening();
}
function toggleCallUi(on) {
  $("startBtn").disabled = on; $("endBtn").disabled = !on; $("micBtn").disabled = !on || !SR;
  $("typeInput").disabled = !on; $("sendBtn").disabled = !on;
}
function sendUser(text, confidence) {
  if (!state.ws || state.ws.readyState !== 1 || !text.trim()) return;
  stopListening();
  addMsg("retailer", text, `Retailer${confidence ? " · ASR conf " + confidence.toFixed(2) : ""}`);
  state.busy = true; setStatus("Saathi thinking…");
  state.ws.send(JSON.stringify({ type: "user", text, confidence }));
}

function onEvent(ev) {
  switch (ev.type) {
    case "call_started":
      addMsg("system", `Call ${ev.call_id} connected to ${ev.retailer.name} (${ev.retailer.language}) · model ${ev.model}`);
      state.locale = ev.retailer.locale; break;
    case "agent_delta":
      if (!state.agentBubble) state.agentBubble = addMsg("agent", "", "Saathi");
      state.agentBubble.querySelector(".body").textContent += ev.text;
      state.sentenceBuf += ev.text; flushSentences(false, state.locale);
      $("transcript").scrollTop = 1e9; break;
    case "agent_done":
      state.locale = ev.locale || state.locale;
      if (state.agentBubble) state.agentBubble.querySelector(".tag").textContent = `Saathi · ${ev.lang} · first token ${ev.first_token_s ?? "-"}s · turn ${ev.turn_s}s`;
      else if (ev.text) addMsg("agent", ev.text, "Saathi");
      flushSentences(true, state.locale);
      state.agentBubble = null; state.busy = false; state.fillerSaid = false;
      loadMeta();
      if (!state.speaking) maybeListen();
      break;
    case "tool":
      addAction(ev);
      // Mask the tool round-trip like a human rep would ("ji…") instead of dead air.
      if (!state.agentBubble && !state.fillerSaid) {
        state.fillerSaid = true;
        const fillers = state.locale.startsWith("en") ? ["Sure.", "Okay, one moment.", "Right."]
          : state.locale.startsWith("hi") ? ["जी।", "जी, देखती हूँ।", "ठीक है।"] : [];
        if (fillers.length) speak(fillers[Math.floor(Math.random() * fillers.length)], state.locale);
        setStatus("Saathi checking…", "speaking");
      }
      break;
    case "state": renderState(ev.state); break;
    case "call_ended":
      renderState(ev.state); addMsg("system", `Call ended · outcome ${ev.outcome}`);
      state.inCall = false; stopListening(); toggleCallUi(false);
      setTimeout(() => state.ws && state.ws.close(), 300); break;
    case "error": addMsg("error", ev.message); state.busy = false; break;
  }
}

function addAction(ev) {
  const li = document.createElement("li");
  const r = ev.result || {};
  const bad = r.ok === false;
  li.innerHTML = `<code>${esc(ev.name)}</code> ${esc(JSON.stringify(ev.input))}<span class="res ${bad ? "err" : ""}">→ ${esc(JSON.stringify(r).slice(0, 400))}</span>`;
  $("actions").appendChild(li);
}

function renderState(s) {
  if (!s) return;
  const c = s.cart;
  if (c.lines.length) {
    $("cart").innerHTML = `<table><tr><th>Product</th><th class="num">Qty</th><th class="num">Price</th><th class="num">Value</th><th>Source</th></tr>
      ${c.lines.map((l) => `<tr><td>${esc(l.product)}</td><td class="num">${l.qty_units} ${esc(l.selling_unit)}</td><td class="num">${fmtINR(l.unit_price_inr)}</td><td class="num">${fmtINR(l.line_value_inr)}</td><td>${esc(l.source)}</td></tr>`).join("")}</table>
      <div class="total"><span>Total (${c.total_units} units)</span><span>${fmtINR(c.order_value_inr)}</span></div>
      <div style="margin-top:6px">${s.order ? '<span class="badge ok">CONFIRMED · sent to OMS</span>' : s.readback_done ? '<span class="badge wait">Read back · awaiting yes</span>' : '<span class="badge wait">Draft</span>'}</div>`;
  } else if (!s.order) $("cart").innerHTML = '<p class="muted">No lines yet.</p>';
  const f = [];
  f.push(`<div class="flag">Identity: ${esc(s.identity)} · language now ${esc(s.language)} · used ${esc(s.languages_used.join(" → "))}</div>`);
  if (s.callback) f.push(`<div class="flag warn">Callback: ${esc(s.callback.requested)} (${esc(s.callback.time_24h)}) · ${esc(s.callback.reason)}</div>`);
  for (const cp of s.complaints) f.push(`<div class="flag bad">Complaint ${esc(cp.ticket)}: ${esc(cp.category)}: ${esc(cp.description)}</div>`);
  if (s.escalation) f.push(`<div class="flag bad">Escalated (${esc(s.escalation.priority)}): ${esc(s.escalation.trigger)}: ${esc(s.escalation.summary)}</div>`);
  for (const o of s.offers) f.push(`<div class="flag">Offer ${esc(o.sku)}: ${esc(o.response)}</div>`);
  for (const i of s.insights) f.push(`<div class="flag">Market insight: ${esc(i.insight)}</div>`);
  if (s.do_not_call) f.push(`<div class="flag bad">Do-not-call recorded</div>`);
  if (s.outcome) f.push(`<div class="flag">Outcome: <b>${esc(s.outcome)}</b></div>`);
  $("flags").innerHTML = f.join("");
  if (s.order) $("orderJson").textContent = JSON.stringify(s.order, null, 2);
}

// ---------------- wiring ----------------
$("startBtn").addEventListener("click", startCall);
$("endBtn").addEventListener("click", endCall);
$("micBtn").addEventListener("click", () => {
  state.handsFree = !state.handsFree;
  $("micBtn").textContent = `🎙️ Hands-free: ${state.handsFree ? "on" : "off"}`;
  $("micBtn").classList.toggle("on", state.handsFree);
  if (state.handsFree) maybeListen(); else stopListening();
});
$("typeForm").addEventListener("submit", (e) => {
  e.preventDefault();
  const t = $("typeInput").value; $("typeInput").value = "";
  sendUser(t, $("lowConf").checked ? 0.35 : null);
});
document.querySelectorAll(".tab").forEach((t) => t.addEventListener("click", () => {
  document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("active", x === t));
  document.querySelectorAll(".tab-body").forEach((b) => b.classList.toggle("hidden", b.id !== "tab-" + t.dataset.tab));
}));
if (!SR) addMsg("system", "Speech recognition not available in this browser: use Edge/Chrome, or type.");
loadMeta();
loadQueue().then(() => {
  const q = new URLSearchParams(location.search);       // e.g. ?rid=R003&tab=why (demo deep link)
  if (q.get("rid")) selectRetailer(q.get("rid").toUpperCase());
  if (q.get("tab")) document.querySelector(`.tab[data-tab="${q.get("tab")}"]`)?.click();
});
