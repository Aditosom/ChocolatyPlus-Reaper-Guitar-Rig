// Performance view logic (spec §5.3, §5.5).
// Render-from-server: tap -> POST, never optimistically update; wait for the WS
// state push so foot and tablet stay in lockstep.

const PLUGIN_LABEL = {
  petrucci: "Petrucci X",
  mayer: "Mayer X",
  plini: "Plini X",
  fortin: "Fortin NTS",
};

let state = null;

// --- DOM refs ---------------------------------------------------------------
const el = {
  conn: document.getElementById("conn"),
  connLabel: document.getElementById("conn-label"),
  tabs: document.getElementById("setup-tabs"),
  patchRow: document.getElementById("patch-row"),
  ledRow: document.getElementById("led-row"),
  stActive: document.getElementById("st-active"),
  stPlugin: document.getElementById("st-plugin"),
  stPreset: document.getElementById("st-preset"),
  tunerOverlay: document.getElementById("tuner-overlay"),
  tunerNote: document.getElementById("tuner-note"),
  tunerCents: document.getElementById("tuner-cents"),
  tunerNeedle: document.getElementById("tuner-needle"),
  tunerBtn: document.getElementById("tuner-btn"),
  stompOverlay: document.getElementById("stomp-overlay"),
  stompBtn: document.getElementById("stomp-btn"),
  stompPatch: document.getElementById("stomp-patch"),
  stompBpm: document.getElementById("stomp-bpm"),
  stompBlocks: document.getElementById("stomp-blocks"),
  wahBtn: document.getElementById("wah-btn"),
  holdWah: document.getElementById("hold-wah"),
  holdWahState: document.getElementById("hold-wah-state"),
  metroBtn: document.getElementById("metro-btn"),
  hdrBpm: document.getElementById("hdr-bpm"),
  metroOverlay: document.getElementById("metro-overlay"),
  metroClose: document.getElementById("metro-close"),
  clickToggle: document.getElementById("click-toggle"),
  clickState: document.getElementById("click-state"),
  clickBpm: document.getElementById("click-bpm"),
  clickBpmInput: document.getElementById("click-bpm-input"),
  clickMinus: document.getElementById("click-minus"),
  clickPlus: document.getElementById("click-plus"),
  clickTap: document.getElementById("click-tap"),
  loopBtn: document.getElementById("loop-btn"),
  holdLoop: document.getElementById("hold-loop"),
  holdLoopState: document.getElementById("hold-loop-state"),
  loopOverlay: document.getElementById("loop-overlay"),
  loopRing: document.getElementById("loop-ring"),
  loopState: document.getElementById("loop-state"),
  loopSync: document.getElementById("loop-sync"),
  loopRec: document.getElementById("loop-rec"),
  loopPlay: document.getElementById("loop-play"),
  loopReverse: document.getElementById("loop-reverse"),
  loopClear: document.getElementById("loop-clear"),
};

function toggleTuner() { post("/api/tuner/toggle"); }
function toggleStomp() { post("/api/stomp/toggle"); }
// Expression pedal: header button SWITCHES the effect type (wah<->whacky);
// long-press S4 / tapping the EXPR hold-cell turns it ON/OFF.
function switchExprType() {
  const t = state && state.expr && state.expr.type === "wah" ? "whacky" : "wah";
  post(`/api/expr/type/${t}`);
}
function toggleExprOn() { post("/api/expr/toggle"); }
el.tunerBtn.onclick = toggleTuner;
el.stompBtn.onclick = toggleStomp;
el.wahBtn.onclick = switchExprType;
el.holdWah.onclick = toggleExprOn;   // S4 hold-cell = on/off (mirrors the foot)
el.holdWah.style.cursor = "pointer";

// Click track controls.
function clickBpm() { return state && state.click ? state.click.bpm : 120; }
el.clickToggle.onclick = () => post("/api/click/toggle");
el.clickTap.onclick = () => post("/api/click/tap");
el.clickMinus.onclick = () => post("/api/click/bpm", { bpm: clickBpm() - 1 });
el.clickPlus.onclick = () => post("/api/click/bpm", { bpm: clickBpm() + 1 });

// Tap the BPM number to type a value (numeric keypad on the tablet).
let editingBpm = false;
function startBpmEdit() {
  editingBpm = true;
  el.clickBpmInput.value = clickBpm();
  el.clickBpm.style.display = "none";
  el.clickBpmInput.style.display = "inline-block";
  el.clickBpmInput.focus();
  el.clickBpmInput.select();
}
function endBpmEdit(commit) {
  if (!editingBpm) return;
  editingBpm = false;
  el.clickBpmInput.style.display = "none";
  el.clickBpm.style.display = "";
  if (commit) {
    const v = parseInt(el.clickBpmInput.value, 10);
    if (!isNaN(v)) post("/api/click/bpm", { bpm: v });
  }
}
el.clickBpm.onclick = startBpmEdit;
el.clickBpmInput.onkeydown = (e) => {
  if (e.key === "Enter") { e.preventDefault(); endBpmEdit(true); }
  else if (e.key === "Escape") { e.preventDefault(); endBpmEdit(false); }
};
el.clickBpmInput.onblur = () => endBpmEdit(true);

// Metronome modal open/close.
function openMetro() { el.metroOverlay.classList.add("show"); }
function closeMetro() { endBpmEdit(false); el.metroOverlay.classList.remove("show"); }
el.metroBtn.onclick = openMetro;
el.metroClose.onclick = closeMetro;
// Tap the dim backdrop (not the modal card) to close.
el.metroOverlay.onclick = (e) => { if (e.target === el.metroOverlay) closeMetro(); };
// Tap anywhere on an overlay to exit it.
el.tunerOverlay.onclick = () => { if (state && state.tuner && state.tuner.active) toggleTuner(); };
el.stompOverlay.onclick = () => { if (state && state.stomp && state.stomp.active) toggleStomp(); };

// Looper controls.
function toggleLoop() { post("/api/loop/toggle"); }
function loopAction(name) { post(`/api/loop/action/${name}`); }
el.loopBtn.onclick = toggleLoop;
el.loopRec.onclick = () => loopAction("rec");
el.loopPlay.onclick = () => loopAction("play");
el.loopReverse.onclick = () => loopAction("reverse");
el.loopClear.onclick = () => loopAction("clear");
el.loopSync.onclick = () => {
  const next = state && state.loop && state.loop.sync === "sync" ? "free" : "sync";
  post("/api/loop/sync", { mode: next });
};
// Tap the backdrop (not a control) to exit Loop Mode; the loop keeps playing.
el.loopOverlay.onclick = (e) => { if (e.target === el.loopOverlay) toggleLoop(); };

// --- API helpers ------------------------------------------------------------
async function post(path, body) {
  try {
    await fetch(path, {
      method: "POST",
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch (e) {
    console.error("POST failed", path, e);
  }
}

function activateSetup(id) { post(`/api/setup/${encodeURIComponent(id)}/activate`); }
function activatePatch(index) { post(`/api/patch/${index}/activate`); }
function reorderPatch(from, to) {
  if (!state || !state.active_setup_id) return;
  post(`/api/setup/${encodeURIComponent(state.active_setup_id)}/reorder`, { from, to });
}

// --- Render -----------------------------------------------------------------
function renderTabs() {
  el.tabs.innerHTML = "";
  for (const s of state.setups) {
    const b = document.createElement("button");
    b.className = "setup-tab" + (s.id === state.active_setup_id ? " active" : "");
    b.textContent = s.name;
    b.onclick = () => activateSetup(s.id);
    el.tabs.appendChild(b);
  }
}

function renderPatches() {
  el.patchRow.innerHTML = "";
  el.ledRow.innerHTML = "";
  state.current_patches.forEach((p, i) => {
    const active = i === state.active_patch_index;

    const card = document.createElement("button");
    card.className = "patch" + (active ? " active" : "");
    card.dataset.index = i;
    card.innerHTML = `
      <div class="name">${escapeHtml(p.name)}</div>
      <div class="plugin">${PLUGIN_LABEL[p.plugin] || p.plugin}</div>
      <div class="pc">PC ${p.preset_pc}</div>`;
    attachPatchGesture(card, i);
    el.patchRow.appendChild(card);

    const ledCell = document.createElement("div");
    ledCell.className = "led-cell";
    ledCell.innerHTML = `<div class="led${active ? " lit" : ""}"></div>`;
    el.ledRow.appendChild(ledCell);
  });
}

function renderStatus() {
  const p = state.active_patch;
  el.stActive.textContent = p ? p.name : "—";
  el.stPlugin.textContent = p ? (PLUGIN_LABEL[p.plugin] || p.plugin) : "—";
  el.stPreset.textContent = p ? `PC ${p.preset_pc}` : "—";
}

// --- Press-and-hold drag to reorder patches (performance view) --------------
// Quick tap = activate patch (unchanged). Press-and-hold ~380ms then drag =
// reorder within the current setup. On drop we POST {from,to}; the server
// persists + broadcasts, and we re-render from the pushed state.
let drag = null;
const HOLD_MS = 380;
const MOVE_CANCEL = 12;   // px of movement before hold cancels the gesture

function attachPatchGesture(card, index) {
  card.addEventListener("contextmenu", (e) => e.preventDefault());
  card.addEventListener("pointerdown", (e) => {
    if (e.pointerType === "mouse" && e.button !== 0) return;
    const startX = e.clientX, startY = e.clientY;
    let held = false;

    const holdTimer = setTimeout(() => {
      held = true;
      const cards = Array.from(el.patchRow.querySelectorAll(".patch"));
      const centers = cards.map((c) => {
        const r = c.getBoundingClientRect();
        return r.left + r.width / 2;
      });
      const pitch = centers.length >= 2 ? centers[1] - centers[0] : 0;
      drag = { from: index, to: index, card, startX, startY, cards, centers, pitch };
      card.classList.add("dragging");
      el.patchRow.classList.add("reordering");
      card.style.pointerEvents = "none";
      document.body.classList.add("dragging-patch");
    }, HOLD_MS);

    const onMove = (ev) => {
      if (!held) return;   // ignore finger jitter before the hold fires
      drag.card.style.transform =
        `translate(${ev.clientX - drag.startX}px, ${ev.clientY - drag.startY}px) scale(1.04)`;
      const to = nearestIndex(drag.centers, ev.clientX);
      if (to !== drag.to) { drag.to = to; applyShift(); }
    };

    const onUp = (ev) => {
      clearTimeout(holdTimer);
      if (held && drag) {
        const { from, to } = drag;
        endDrag();
        if (from !== to) reorderPatch(from, to);
      } else if (Math.hypot(ev.clientX - startX, ev.clientY - startY) < MOVE_CANCEL) {
        activatePatch(index);
      }
      finish();
    };

    function finish() {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onUp);
    }

    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onUp);
  });
}

// During a drag, slide the non-dragged cards aside to open a gap at the target
// slot — a live preview of the final order.
function applyShift() {
  const { cards, from, to, pitch } = drag;
  cards.forEach((c, i) => {
    if (i === from) return;             // the lifted card follows the finger
    let shift = 0;
    if (from < to && i > from && i <= to) shift = -pitch;
    else if (from > to && i >= to && i < from) shift = pitch;
    c.style.transform = shift ? `translateX(${shift}px)` : "";
  });
}

function nearestIndex(centers, x) {
  let best = 0, bestD = Infinity;
  for (let i = 0; i < centers.length; i++) {
    const d = Math.abs(centers[i] - x);
    if (d < bestD) { bestD = d; best = i; }
  }
  return best;
}

function endDrag() {
  if (!drag) return;
  drag.cards.forEach((c) => { c.style.transform = ""; c.style.pointerEvents = ""; });
  drag.card.classList.remove("dragging");
  el.patchRow.classList.remove("reordering");
  document.body.classList.remove("dragging-patch");
  drag = null;
}

// Tuner overlay — driven by the broadcast (the agent on the PC does detection).
function renderTuner() {
  const t = state.tuner;
  el.tunerBtn.classList.toggle("active", !!(t && t.active));
  if (t && t.active) {
    el.tunerOverlay.classList.add("show");
    const cents = typeof t.cents === "number" ? t.cents : 0;
    el.tunerNote.textContent = t.note || "—";
    el.tunerCents.textContent = t.note
      ? (cents >= 0 ? "+" : "") + cents + " cents"
      : "listening…";
    el.tunerNeedle.style.left = (50 + Math.max(-50, Math.min(50, cents))) + "%";
    el.tunerOverlay.classList.toggle("intune", !!t.note && Math.abs(cents) <= 5);
  } else {
    el.tunerOverlay.classList.remove("show");
  }
}

// Stomp Mode overlay — S1 = tap-tempo, S2/S3/S4 = the active plugin's three
// blocks. Labels come from the server (DRIVE/DELAY/REVERB on the amps,
// ZUUL/HEXDRIVE/GRIND on Fortin), so the cells are built from state.stomp.slots.
const STOMP_SWITCHES = ["S2", "S3", "S4"];

function renderStompBlocks(slots) {
  const sig = JSON.stringify(slots.map(s => [s.label, s.on]));
  if (el.stompBlocks.dataset.sig !== sig) {
    el.stompBlocks.dataset.sig = sig;
    el.stompBlocks.innerHTML = "";
    slots.forEach((slot, i) => {
      const cell = document.createElement("div");
      cell.className = "stomp-cell block" + (slot.on ? " on" : "");
      cell.innerHTML =
        `<div class="sc-name">${escapeHtml(slot.label)}</div>` +
        `<div class="sc-led"></div>` +
        `<div class="sc-sw">${STOMP_SWITCHES[i] || ""}</div>`;
      el.stompBlocks.appendChild(cell);
    });
  }
}

function renderStomp() {
  const s = state.stomp;
  el.stompBtn.classList.toggle("active", !!(s && s.active));
  if (s && s.active) {
    el.stompOverlay.classList.add("show");
    el.stompPatch.textContent = state.active_patch ? state.active_patch.name : "";
    el.stompBpm.textContent = s.bpm;
    renderStompBlocks(s.slots || []);
  } else {
    el.stompOverlay.classList.remove("show");
  }
}

// Loop Mode overlay — colour-coded status ring (red rec / amber dub / green play).
const LOOP_LABEL = { empty: "EMPTY", rec: "RECORDING", dub: "OVERDUB", play: "PLAYING", stopped: "STOPPED" };
const LOOP_SHORT = { empty: "—", rec: "REC", dub: "DUB", play: "PLAY", stopped: "STOP" };

function renderLoop() {
  const l = state.loop;
  if (!l) return;
  el.loopBtn.classList.toggle("active", !!l.active);
  // Hold-row LOOP cell: lit while a loop is recording/dubbing/playing (even after
  // you exit Loop Mode), so you can see the loop is still running.
  el.holdLoop.classList.toggle("on", ["rec", "dub", "play"].includes(l.state));
  el.holdLoopState.textContent = LOOP_SHORT[l.state] || "—";

  if (l.active) {
    el.loopOverlay.classList.add("show");
    if (l.countin > 0) {
      // Count-in: show the big beat number (3..2..1) in the ring.
      el.loopState.textContent = l.countin;
      el.loopRing.className = "loop-ring countin";
    } else {
      el.loopState.textContent = LOOP_LABEL[l.state] || "—";
      el.loopRing.className = "loop-ring " + l.state;
    }
    el.loopSync.textContent = l.sync === "sync" ? "SYNC" : "FREE";
    el.loopSync.classList.toggle("on", l.sync === "sync");
    el.loopReverse.classList.toggle("on", !!l.reversed);
  } else {
    el.loopOverlay.classList.remove("show");
  }
}

// Signature of the structural state, so 15Hz tuner-pitch pushes don't rebuild
// the whole board (which would kill interaction and flicker).
function structuralSig(s) {
  return JSON.stringify([
    s.active_setup_id, s.active_patch_index,
    s.current_patches.map(p => [p.name, p.plugin, p.preset_pc]),
    s.setups.map(x => x.id + x.name),
  ]);
}
let lastSig = null;

function render() {
  if (!state) return;
  if (drag) return;   // never rebuild the DOM mid-drag
  const sig = structuralSig(state);
  if (sig !== lastSig) {
    lastSig = sig;
    renderTabs();
    renderPatches();
    renderStatus();
  }
  renderTuner();
  renderStomp();
  renderLoop();
  const ex = state.expr || { type: "wah", on: false };
  el.wahBtn.textContent = ex.type.toUpperCase();   // WAH / WHACKY (the chosen effect)
  el.wahBtn.classList.toggle("active", !!ex.on);   // lit when engaged
  el.holdWah.classList.toggle("on", !!ex.on);
  el.holdWahState.textContent = ex.on ? "ON" : "OFF";

  if (state.click) {
    const on = !!state.click.active;
    el.clickToggle.classList.toggle("on", on);
    el.clickState.textContent = on ? "ON" : "OFF";
    if (!editingBpm) el.clickBpm.textContent = state.click.bpm;
    // Header: metronome button lit when the click is on; BPM shown alongside.
    el.metroBtn.classList.toggle("active", on);
    el.hdrBpm.innerHTML = `${state.click.bpm}<small>BPM</small>`;
  }
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, c => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
  ));
}

// --- Connection indicator ---------------------------------------------------
function setConnected(connected) {
  el.conn.classList.toggle("connected", connected);
  el.connLabel.textContent = connected ? "CONNECTED" : "DISCONNECTED";
}

// --- WebSocket with exponential backoff (spec §5.5) -------------------------
let ws = null;
let backoff = 500;
const BACKOFF_MAX = 5000;

function connect() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/ws`);

  ws.onopen = () => { setConnected(true); backoff = 500; };
  ws.onmessage = (ev) => {
    try {
      state = JSON.parse(ev.data);
      render();
    } catch (e) { console.error("bad WS payload", e); }
  };
  ws.onclose = () => {
    setConnected(false);
    setTimeout(connect, backoff);
    backoff = Math.min(BACKOFF_MAX, backoff * 2);
  };
  ws.onerror = () => { try { ws.close(); } catch (e) {} };
}

// Suppress the browser's long-press menu (download / print / share / text
// callout) across the performance surface so press-and-hold drag is clean on
// tablets. Board is a kiosk view — no context menu needed here.
document.addEventListener("contextmenu", (e) => e.preventDefault());

connect();
