"""In-memory rig state + rig.json read/write (spec §3, §4.7).

This module is the single source of truth at runtime. `rig.json` on disk is the
persisted source of truth; on startup we load it into `_rig`, and every patch /
setup change mutates the in-memory model. Writes go back to disk atomically.

Threading note: patch changes can arrive from the MIDI listener thread, the
crossfade thread's callers, and FastAPI's async routes. All mutation of the
active pointers and the rig dict goes through this module under `_lock`.
"""

import json
import os
import threading

import config

_lock = threading.RLock()

# The full rig document (mirror of rig.json).
_rig = None
# Active pointers.
_active_setup_id = None
_active_patch_index = 0

# Tuner runtime state (not persisted). Pitch is pushed in by the tuner agent.
_tuner_active = False
_tuner_pitch = {"note": None, "cents": 0, "freq": 0.0}


def toggle_tuner_active():
    global _tuner_active
    _tuner_active = not _tuner_active
    return _tuner_active


def tuner_active():
    return _tuner_active


def set_tuner_pitch(note, cents, freq):
    _tuner_pitch["note"] = note
    _tuner_pitch["cents"] = cents
    _tuner_pitch["freq"] = freq


def tuner_dict():
    return {"active": _tuner_active, **_tuner_pitch}


# Stomp Mode runtime state (not persisted). _stomp_slots is Python's view of the
# active plugin's three blocks, in S2/S3/S4 order: each {"label", "on"}. It's
# (re)built on stomp entry from the active plugin's registry blocks + the patch's
# preset. _bpm is the tap-tempo value.
_stomp_active = False
_stomp_slots = []
_bpm = 120


def toggle_stomp_active():
    global _stomp_active
    _stomp_active = not _stomp_active
    return _stomp_active


def stomp_active():
    return _stomp_active


def set_stomp_slots(slots):
    """Replace the slot list. slots: [{"label": str, "on": bool}, ...]."""
    global _stomp_slots
    _stomp_slots = [{"label": s["label"], "on": bool(s["on"])} for s in slots]


def set_slot(i, on):
    if 0 <= i < len(_stomp_slots):
        _stomp_slots[i]["on"] = bool(on)


def get_slot(i):
    return _stomp_slots[i]["on"] if 0 <= i < len(_stomp_slots) else False


def set_bpm(bpm):
    global _bpm
    _bpm = bpm


def stomp_dict():
    return {"active": _stomp_active,
            "slots": [dict(s) for s in _stomp_slots],
            "bpm": _bpm}


# Expression pedal: which effect ("wah" | "whacky") and whether it's engaged.
# The TYPE is per-patch (set in config or switched from the header). The ON/OFF is
# a board-wide toggle (S4 long-press) and persists across patch changes.
_expr_type = "wah"
_expr_on = True


def set_expr_type(t):
    global _expr_type
    if t in ("wah", "whacky"):
        _expr_type = t
    return _expr_type


def expr_type():
    return _expr_type


def set_expr_on(on):
    global _expr_on
    _expr_on = bool(on)
    return _expr_on


def toggle_expr_on():
    global _expr_on
    _expr_on = not _expr_on
    return _expr_on


def expr_on():
    return _expr_on


def expr_dict():
    return {"type": _expr_type, "on": _expr_on,
            "active": _expr_type if _expr_on else "off"}


def set_active_patch_expr(t):
    """Persist the expression TYPE (wah/whacky) onto the ACTIVE patch in rig.json
    (so a switch from the header sticks with that patch)."""
    if t not in ("wah", "whacky"):
        return _expr_type
    with _lock:
        setup = current_setup()
        setup["patches"][_active_patch_index]["expr"] = t
        _write_unlocked()
    return t


# Click track on/off (Python's view; mirrors the REAPER click track's mute).
# BPM is the shared project tempo (_bpm, also used by Stomp tap-tempo).
_click_active = False


def set_click_active(on):
    global _click_active
    _click_active = bool(on)
    return _click_active


def click_active():
    return _click_active


def click_dict():
    return {"active": _click_active, "bpm": _bpm}


# Looper (Super8) state. _loop_active = Loop Mode entered (S3 long-press).
# _loop_state mirrors the cell: empty | rec | dub | play | stopped. _loop_sync is
# "free" or "sync" (lock to tempo). _loop_reversed is a UI flag.
_loop_active = False
_loop_state = "empty"
_loop_sync = "free"
_loop_reversed = False
_loop_countin = 0   # beats remaining in a count-in (0 = not counting in)


def toggle_loop_active():
    global _loop_active
    _loop_active = not _loop_active
    return _loop_active


def loop_active():
    return _loop_active


def set_loop_state(s):
    global _loop_state
    _loop_state = s


def loop_state():
    return _loop_state


def set_loop_sync(mode):
    global _loop_sync
    _loop_sync = "sync" if mode == "sync" else "free"
    return _loop_sync


def loop_sync():
    return _loop_sync


def set_loop_reversed(on):
    global _loop_reversed
    _loop_reversed = bool(on)


def loop_reversed():
    return _loop_reversed


def set_loop_countin(n):
    global _loop_countin
    _loop_countin = int(n)


def loop_countin():
    return _loop_countin


def loop_dict():
    return {"active": _loop_active, "state": _loop_state,
            "sync": _loop_sync, "reversed": _loop_reversed,
            "countin": _loop_countin}


# --- Validation ------------------------------------------------------------

# Derived from the plugin registry so adding a plugin in config.py is enough.
VALID_PLUGINS = set(config.VALID_PLUGINS)


def validate_rig(rig):
    """Validate a candidate rig document. Raises ValueError with a clear
    message on the first problem found (spec §4.6: exactly 4 patches per setup,
    plugin in {petrucci, mayer}, preset_pc int 1-128)."""
    if not isinstance(rig, dict):
        raise ValueError("rig must be a JSON object")
    setups = rig.get("setups")
    if not isinstance(setups, list) or not setups:
        raise ValueError("rig.setups must be a non-empty list")

    seen_ids = set()
    for i, setup in enumerate(setups):
        if not isinstance(setup, dict):
            raise ValueError(f"setup #{i} must be an object")
        sid = setup.get("id")
        if not sid or not isinstance(sid, str):
            raise ValueError(f"setup #{i} needs a non-empty string id")
        if sid in seen_ids:
            raise ValueError(f"duplicate setup id '{sid}'")
        seen_ids.add(sid)
        if not setup.get("name"):
            raise ValueError(f"setup '{sid}' needs a name")

        patches = setup.get("patches")
        if not isinstance(patches, list) or len(patches) != 4:
            raise ValueError(
                f"setup '{sid}' must have exactly 4 patches (got "
                f"{len(patches) if isinstance(patches, list) else 'none'})"
            )
        for j, p in enumerate(patches):
            label = f"setup '{sid}' patch S{j + 1}"
            if not isinstance(p, dict):
                raise ValueError(f"{label} must be an object")
            if not p.get("name"):
                raise ValueError(f"{label} needs a name")
            if p.get("plugin") not in VALID_PLUGINS:
                raise ValueError(
                    f"{label} plugin must be one of {sorted(VALID_PLUGINS)}, "
                    f"got {p.get('plugin')!r}"
                )
            pc = p.get("preset_pc")
            if not isinstance(pc, int) or isinstance(pc, bool) or not (0 <= pc <= 127):
                raise ValueError(f"{label} preset_pc must be an int 0-127 "
                                 f"(matches plugin 'PC #n'), got {pc!r}")
            # Optional per-patch expression TYPE: "wah" | "whacky". Missing -> the
            # plugin's expr_default. (Legacy bool "wah" is tolerated as expr="wah".)
            if "expr" in p and p["expr"] not in ("wah", "whacky"):
                raise ValueError(f"{label} expr must be wah/whacky, got {p['expr']!r}")
            # Optional per-patch flag: engage the expression effect on load.
            if "expr_on" in p and not isinstance(p["expr_on"], bool):
                raise ValueError(f"{label} expr_on must be true/false, got {p['expr_on']!r}")
            if "wah" in p and not isinstance(p["wah"], bool):
                raise ValueError(f"{label} wah must be true/false, got {p['wah']!r}")

    # Optional preset library: { plugin: [ {preset, pc}, ... ] } — the config
    # builder's mirror of the plugin MIDI Mappings. Validated loosely.
    lib = rig.get("library")
    if lib is not None:
        if not isinstance(lib, dict):
            raise ValueError("library must be an object keyed by plugin")
        for plug, entries in lib.items():
            if plug not in VALID_PLUGINS:
                raise ValueError(f"library plugin must be one of "
                                 f"{sorted(VALID_PLUGINS)}, got {plug!r}")
            if not isinstance(entries, list):
                raise ValueError(f"library['{plug}'] must be a list")
            for e in entries:
                if not isinstance(e, dict) or not e.get("preset"):
                    raise ValueError(f"library['{plug}'] entries need a 'preset' name")
                pc = e.get("pc")
                if not isinstance(pc, int) or isinstance(pc, bool) or not (0 <= pc <= 127):
                    raise ValueError(f"library['{plug}'] preset '{e.get('preset')}' "
                                     f"pc must be int 0-127, got {pc!r}")
    return True


# --- Disk I/O --------------------------------------------------------------

def load():
    """Load rig.json from disk into memory and reset active pointers to its
    stored active_setup_id / active_patch_index (clamped to valid range)."""
    global _rig, _active_setup_id, _active_patch_index
    with _lock:
        with open(config.RIG_JSON_PATH, "r", encoding="utf-8") as f:
            rig = json.load(f)
        validate_rig(rig)
        rig.setdefault("library", {})
        _rig = rig

        # Resolve active setup: prefer stored id, fall back to first setup.
        stored_id = rig.get("active_setup_id")
        if not any(s["id"] == stored_id for s in rig["setups"]):
            stored_id = rig["setups"][0]["id"]
        _active_setup_id = stored_id

        idx = rig.get("active_patch_index", 0)
        if not isinstance(idx, int) or not (0 <= idx <= 3):
            idx = 0
        _active_patch_index = idx
    return _rig


def _write_unlocked():
    """Persist current rig (with active pointers) to disk. Used by config save
    (replace_rig), NOT on every performance change — see set_active_* below.

    Prefers an atomic temp+rename, but on Windows os.replace raises
    PermissionError (WinError 5) if the destination is held open (e.g. an editor
    has rig.json open). Fall back to a direct in-place overwrite so a save never
    takes down the request."""
    _rig["active_setup_id"] = _active_setup_id
    _rig["active_patch_index"] = _active_patch_index
    data = json.dumps(_rig, indent=2)
    tmp = config.RIG_JSON_PATH + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(data)
        os.replace(tmp, config.RIG_JSON_PATH)
    except PermissionError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        with open(config.RIG_JSON_PATH, "w", encoding="utf-8") as f:
            f.write(data)


def replace_rig(new_rig):
    """Validate and replace the entire rig (from PUT /api/rig). Re-resolves the
    active pointers against the new document and persists. Returns the new
    in-memory state dict for broadcasting. Raises ValueError if invalid."""
    global _rig, _active_setup_id, _active_patch_index
    validate_rig(new_rig)
    with _lock:
        _rig = new_rig
        # Keep the active setup if it still exists, else go to first.
        if not any(s["id"] == _active_setup_id for s in _rig["setups"]):
            _active_setup_id = _rig["setups"][0]["id"]
            _active_patch_index = 0
        else:
            # Setup still exists but patches always number 4, so clamp index.
            if not (0 <= _active_patch_index <= 3):
                _active_patch_index = 0
        _write_unlocked()
    return state_dict()


# --- Accessors -------------------------------------------------------------

def get_rig():
    with _lock:
        return _rig


def current_setup():
    with _lock:
        for s in _rig["setups"]:
            if s["id"] == _active_setup_id:
                return s
        # Shouldn't happen — pointers are kept valid — but be defensive.
        return _rig["setups"][0]


def current_patches():
    return current_setup()["patches"]


def active_patch_index():
    with _lock:
        return _active_patch_index


def patch_at(index):
    return current_patches()[index]


def set_active_setup(setup_id):
    """Point at a setup by id, reset to its patch 0. Returns the setup dict.
    Raises KeyError if the id is unknown."""
    global _active_setup_id, _active_patch_index
    with _lock:
        if not any(s["id"] == setup_id for s in _rig["setups"]):
            raise KeyError(setup_id)
        _active_setup_id = setup_id
        _active_patch_index = 0
        # Runtime performance state — not persisted on every change (avoids disk
        # thrash and Windows file-lock failures). rig.json content is persisted
        # only on config save via replace_rig().
        return current_setup()


def set_active_patch_index(index):
    global _active_patch_index
    with _lock:
        if not (0 <= index <= 3):
            raise IndexError(index)
        _active_patch_index = index
        # Runtime state only — not persisted per change (see set_active_setup).


def reorder_patch(setup_id, frm, to):
    """Move a patch within a setup from index `frm` to index `to`. This changes
    rig content (the S1..S4 layout), so it IS persisted. If the moved patch is
    in the active setup, the active pointer follows it so the currently-playing
    patch stays active under its new switch."""
    global _active_patch_index
    if not isinstance(frm, int) or not isinstance(to, int) \
       or isinstance(frm, bool) or isinstance(to, bool):
        raise ValueError("from/to must be integers")
    with _lock:
        setup = next((s for s in _rig["setups"] if s["id"] == setup_id), None)
        if setup is None:
            raise KeyError(setup_id)
        patches = setup["patches"]
        n = len(patches)
        if not (0 <= frm < n) or not (0 <= to < n):
            raise IndexError("from/to out of range")
        active_obj = None
        if setup_id == _active_setup_id and 0 <= _active_patch_index < n:
            active_obj = patches[_active_patch_index]
        p = patches.pop(frm)
        patches.insert(to, p)
        if active_obj is not None:
            _active_patch_index = patches.index(active_obj)
        _write_unlocked()


# --- Broadcast serialization (spec §3.2) -----------------------------------

def state_dict():
    """Build the in-memory state payload broadcast over WebSocket / returned by
    GET /api/state."""
    with _lock:
        setup = current_setup()
        patches = setup["patches"]
        idx = _active_patch_index
        return {
            "active_setup_id": setup["id"],
            "active_setup_name": setup["name"],
            "active_patch_index": idx,
            "active_patch": dict(patches[idx]),
            "current_patches": [dict(p) for p in patches],
            "setups": [{"id": s["id"], "name": s["name"]} for s in _rig["setups"]],
            "tuner": tuner_dict(),
            "stomp": stomp_dict(),
            # Whether the active patch's plugin supports Stomp Mode (has blocks).
            "stomp_supported": bool(config.PLUGINS.get(patches[idx]["plugin"], {}).get("blocks")),
            "expr": expr_dict(),
            "click": click_dict(),
            "loop": loop_dict(),
        }
