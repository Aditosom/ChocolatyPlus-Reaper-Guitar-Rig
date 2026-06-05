// Config builder (spec §5.4, extended).
//
// Two layers:
//   1. Preset Library  — mirror of each plugin's MIDI Mappings: preset name -> PC#.
//      Preset names are scanned from disk (GET /api/presets/{plugin}); the user
//      assigns the same PC# they set inside the plugin.
//   2. Setups          — built by picking presets from the library by name; the
//      PC# rides along into rig.json. No blind PC numbers.
//
// Explicit Save PUTs the whole rig (setups + library). No auto-save.

const PLUGINS = [
  { value: "petrucci", label: "Petrucci X" },
  { value: "mayer", label: "John Mayer X" },
  { value: "plini", label: "Plini X" },
  { value: "fortin", label: "Fortin NTS" },
];
const PLUGIN_LABEL = Object.fromEntries(PLUGINS.map(p => [p.value, p.label]));
// Per-plugin default expression effect (mirrors config.py expr_default).
const EXPR_DEFAULTS = { petrucci: "whacky", mayer: "wah", plini: "whacky", fortin: "whacky" };

let rig = null;                 // working copy { ..., setups, library }
let scanned = Object.fromEntries(PLUGINS.map(p => [p.value, []]));   // {name, category}[] from disk
let dirty = false;

const el = {
  library: document.getElementById("library"),
  setups: document.getElementById("setups"),
  save: document.getElementById("save"),
  addSetup: document.getElementById("add-setup"),
  rescan: document.getElementById("rescan"),
  unsaved: document.getElementById("unsaved-note"),
  toast: document.getElementById("toast"),
};

// --- Load -------------------------------------------------------------------
async function load() {
  const res = await fetch("/api/rig");
  rig = await res.json();
  if (!rig.library || typeof rig.library !== "object") rig.library = {};
  for (const p of PLUGINS) if (!Array.isArray(rig.library[p.value])) rig.library[p.value] = [];
  dirty = false;
  await scanAll();
  render();
  updateDirty();
}

async function scanAll() {
  await Promise.all(PLUGINS.map(async (p) => {
    try {
      const res = await fetch(`/api/presets/${p.value}`);
      const data = await res.json();
      scanned[p.value] = Array.isArray(data.presets) ? data.presets : [];
    } catch (e) {
      scanned[p.value] = [];
    }
  }));
}

function markDirty() { dirty = true; updateDirty(); }
function updateDirty() {
  el.save.disabled = !dirty;
  el.unsaved.textContent = dirty ? "Unsaved changes" : "";
}

function render() {
  renderLibrary();
  renderSetups();
}

// --- Shared: a <select> of scanned preset names (grouped by category) --------
function presetNameSelect(pluginKey, selectedName, onChange) {
  const sel = document.createElement("select");
  const blank = document.createElement("option");
  blank.value = ""; blank.textContent = scanned[pluginKey].length ? "— pick preset —" : "(no presets found — Rescan)";
  sel.appendChild(blank);

  let groupName = null, group = null;
  for (const pr of scanned[pluginKey]) {
    if (pr.category !== groupName) {
      groupName = pr.category;
      group = document.createElement("optgroup");
      group.label = groupName;
      sel.appendChild(group);
    }
    const opt = document.createElement("option");
    opt.value = pr.name;
    opt.textContent = pr.name;
    if (pr.name === selectedName) opt.selected = true;
    group.appendChild(opt);
  }
  // Selected name not in scan (e.g. renamed/removed) — keep it visible.
  if (selectedName && !scanned[pluginKey].some(p => p.name === selectedName)) {
    const opt = document.createElement("option");
    opt.value = selectedName;
    opt.textContent = `${selectedName} (not found on disk)`;
    opt.selected = true;
    sel.insertBefore(opt, sel.children[1] || null);
  }
  sel.onchange = () => onChange(sel.value);
  return sel;
}

// --- Preset Library ---------------------------------------------------------
function renderLibrary() {
  el.library.innerHTML = "";
  for (const plug of PLUGINS) {
    const entries = rig.library[plug.value];
    const card = document.createElement("div");
    card.className = "setup-card";

    const head = document.createElement("div");
    head.className = "setup-card-head";
    const title = document.createElement("div");
    title.className = "setup-name";
    title.textContent = plug.label;
    const add = document.createElement("button");
    add.className = "btn-accent";
    add.textContent = "+ Add preset";
    add.onclick = () => { entries.push({ preset: "", pc: nextFreePc(entries) }); markDirty(); render(); };
    head.append(title, add);
    card.appendChild(head);

    if (!entries.length) {
      const empty = document.createElement("div");
      empty.className = "switch-tag";
      empty.style.padding = "var(--s2) 0";
      empty.textContent = "No presets in library yet — Add preset, then set its PC# to match the plugin.";
      card.appendChild(empty);
    }

    entries.forEach((entry, i) => {
      const row = document.createElement("div");
      row.className = "lib-row";

      const sel = presetNameSelect(plug.value, entry.preset, (v) => { entry.preset = v; markDirty(); });

      const pcWrap = document.createElement("div");
      pcWrap.className = "pc-field";
      const pcTag = document.createElement("span");
      pcTag.className = "pc-tag"; pcTag.textContent = "PC #";
      const pc = document.createElement("input");
      pc.type = "number"; pc.min = "0"; pc.max = "127"; pc.value = entry.pc;
      pc.oninput = () => { entry.pc = parseInt(pc.value, 10); markDirty(); };
      pcWrap.append(pcTag, pc);

      const del = document.createElement("button");
      del.className = "icon-btn"; del.textContent = "✕";
      del.onclick = () => { entries.splice(i, 1); markDirty(); render(); };

      row.append(sel, pcWrap, del);
      card.appendChild(row);
    });

    el.library.appendChild(card);
  }
}

function nextFreePc(entries) {
  const used = new Set(entries.map(e => e.pc));
  let n = 0; while (used.has(n)) n++;
  return n;
}

// --- Setups -----------------------------------------------------------------
function renderSetups() {
  el.setups.innerHTML = "";
  rig.setups.forEach((setup, si) => el.setups.appendChild(setupCard(setup, si)));
}

function setupCard(setup, si) {
  const card = document.createElement("div");
  card.className = "setup-card";

  const head = document.createElement("div");
  head.className = "setup-card-head";
  const nameInput = document.createElement("input");
  nameInput.type = "text"; nameInput.value = setup.name;
  nameInput.style.maxWidth = "320px";
  nameInput.oninput = () => { setup.name = nameInput.value; markDirty(); };
  const nameWrap = document.createElement("div");
  nameWrap.className = "setup-name"; nameWrap.style.flex = "1";
  nameWrap.appendChild(nameInput);

  const up = iconBtn("↑", () => moveSetup(si, -1)); up.disabled = si === 0;
  const down = iconBtn("↓", () => moveSetup(si, +1)); down.disabled = si === rig.setups.length - 1;
  head.append(nameWrap, up, down);
  card.appendChild(head);

  setup.patches.forEach((patch, pi) => card.appendChild(patchRow(setup, patch, pi)));
  return card;
}

function patchRow(setup, patch, pi) {
  const row = document.createElement("div");
  row.className = "patch-edit-row builder";

  const tag = document.createElement("div");
  tag.className = "switch-tag"; tag.textContent = `S${pi + 1}`;

  const name = document.createElement("input");
  name.type = "text"; name.value = patch.name; name.placeholder = "Display name";
  name.oninput = () => { patch.name = name.value; markDirty(); };

  const plugin = document.createElement("select");
  for (const p of PLUGINS) {
    const opt = document.createElement("option");
    opt.value = p.value; opt.textContent = p.label;
    if (p.value === patch.plugin) opt.selected = true;
    plugin.appendChild(opt);
  }

  // Preset picker, sourced from the library for the chosen plugin.
  const presetSel = document.createElement("select");
  function fillPresetSel() {
    presetSel.innerHTML = "";
    const lib = rig.library[patch.plugin] || [];
    const blank = document.createElement("option");
    blank.value = ""; blank.textContent = lib.length ? "— pick from library —" : "(library empty)";
    presetSel.appendChild(blank);
    lib.forEach((entry, idx) => {
      const opt = document.createElement("option");
      opt.value = String(idx);
      opt.textContent = `${entry.preset || "(unnamed)"} — PC ${entry.pc}`;
      if (entry.pc === patch.preset_pc) opt.selected = true;
      presetSel.appendChild(opt);
    });
    // Current PC not represented in library → show it so nothing is hidden.
    if (!lib.some(e => e.pc === patch.preset_pc)) {
      const opt = document.createElement("option");
      opt.value = "raw"; opt.textContent = `PC ${patch.preset_pc} (not in library)`;
      opt.selected = true;
      presetSel.appendChild(opt);
    }
  }
  fillPresetSel();
  presetSel.onchange = () => {
    if (presetSel.value === "" || presetSel.value === "raw") return;
    const entry = rig.library[patch.plugin][parseInt(presetSel.value, 10)];
    patch.preset_pc = entry.pc;
    patch.preset = entry.preset;
    if (!patch.name || patch.name.startsWith("S" + (pi + 1)) || patch.name === "") patch.name = entry.preset;
    markDirty(); render();
  };

  plugin.onchange = () => { patch.plugin = plugin.value; markDirty(); render(); };

  // Small read-out of the actual PC# that will be sent.
  const pcTag = document.createElement("span");
  pcTag.className = "pc-tag pc-readout";
  pcTag.textContent = `PC ${patch.preset_pc}`;

  // Per-patch expression: the TYPE (wah/whacky) + whether it ENGAGES on load.
  // Type until set shows the plugin default (prefixed with •). The on-flag defaults
  // off — when off, the expression resets to off each time this patch loads.
  const exprCell = document.createElement("div");
  exprCell.className = "expr-cell";

  const exprBtn = document.createElement("button");
  exprBtn.type = "button";
  exprBtn.title = "Expression effect for this patch (wah / whacky)";
  const effExpr = () => patch.expr || EXPR_DEFAULTS[patch.plugin] || "wah";
  function paintExpr() {
    exprBtn.className = "wah-toggle on";
    exprBtn.textContent = (patch.expr ? "" : "• ") + effExpr().toUpperCase();
  }
  paintExpr();
  exprBtn.onclick = () => {
    patch.expr = effExpr() === "wah" ? "whacky" : "wah";
    paintExpr(); markDirty();
  };

  const exprOnBtn = document.createElement("button");
  exprOnBtn.type = "button";
  exprOnBtn.title = "Engage the expression effect when this patch loads";
  function paintOn() {
    exprOnBtn.className = "wah-toggle" + (patch.expr_on ? " on" : "");
    exprOnBtn.textContent = patch.expr_on ? "ON" : "OFF";
  }
  paintOn();
  exprOnBtn.onclick = () => { patch.expr_on = !patch.expr_on; paintOn(); markDirty(); };

  exprCell.append(exprBtn, exprOnBtn);

  // Reorder this patch among S1..S4.
  const moves = document.createElement("div");
  moves.className = "patch-moves";
  const up = iconBtn("↑", () => movePatch(setup, pi, -1));
  up.disabled = pi === 0;
  const down = iconBtn("↓", () => movePatch(setup, pi, +1));
  down.disabled = pi === setup.patches.length - 1;
  moves.append(up, down);

  row.append(tag, name, plugin, presetSel, pcTag, exprCell, moves);
  return row;
}

function movePatch(setup, index, delta) {
  const j = index + delta;
  if (j < 0 || j >= setup.patches.length) return;
  const [p] = setup.patches.splice(index, 1);
  setup.patches.splice(j, 0, p);
  markDirty();
  render();
}

function iconBtn(label, onClick) {
  const b = document.createElement("button");
  b.className = "icon-btn"; b.textContent = label; b.onclick = onClick;
  return b;
}

function moveSetup(index, delta) {
  const j = index + delta;
  if (j < 0 || j >= rig.setups.length) return;
  const [s] = rig.setups.splice(index, 1);
  rig.setups.splice(j, 0, s);
  markDirty(); render();
}

function addSetup() {
  let n = rig.setups.length + 1, id = `setup${n}`;
  const ids = new Set(rig.setups.map(s => s.id));
  while (ids.has(id)) { n++; id = `setup${n}`; }
  rig.setups.push({
    id, name: `Setup ${n}`,
    patches: [0, 1, 2, 3].map(() => ({ name: "", plugin: "petrucci", preset_pc: 0 })),
  });
  markDirty(); render();
}

// --- Save -------------------------------------------------------------------
async function save() {
  // Coerce blank PCs to numbers; drop library entries with no preset chosen.
  for (const s of rig.setups)
    for (const p of s.patches) {
      if (!Number.isInteger(p.preset_pc)) p.preset_pc = 0;
      if (p.expr && !["wah", "whacky"].includes(p.expr)) delete p.expr;
      p.expr_on = !!p.expr_on;
      delete p.wah;   // legacy flag, superseded by expr/expr_on
    }
  for (const plug of PLUGINS)
    rig.library[plug.value] = (rig.library[plug.value] || []).filter(e => e.preset);

  try {
    const res = await fetch("/api/rig", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(rig),
    });
    if (res.ok) {
      dirty = false; updateDirty(); render();
      toast("Saved", "ok");
    } else {
      const err = await res.json().catch(() => ({}));
      toast(err.error || `Save failed (${res.status})`, "err");
    }
  } catch (e) {
    toast("Save failed: network error", "err");
  }
}

let toastTimer = null;
function toast(msg, kind) {
  el.toast.textContent = msg;
  el.toast.className = `toast show ${kind || ""}`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.toast.className = "toast"; }, 2400);
}

// --- Wire up ----------------------------------------------------------------
el.save.onclick = save;
el.addSetup.onclick = addSetup;
el.rescan.onclick = async () => { await scanAll(); render(); toast("Rescanned plugin presets", "ok"); };
window.addEventListener("beforeunload", (e) => { if (dirty) { e.preventDefault(); e.returnValue = ""; } });

load();
