"""Patch change orchestration (spec §4.7).

This is the core. A patch change can be triggered three ways, all routed here:
  - foot CC          (midi_io listener thread)
  - tablet patch tap (POST /api/patch/{index}/activate)
  - setup activation (POST /api/setup/{id}/activate -> activate_setup)

The logic: if the new patch's plugin differs from the currently active one,
crossfade the REAPER tracks; always send the preset PC to the now-active
plugin; update state; broadcast.
"""

import threading
import time

import config
import midi_io
import osc_out
import presets
import state
import ws


def _track_for(plugin):
    return config.PLUGINS[plugin]["track"]


def _other_tracks(active_plugin):
    """Tracks of every plugin except the active one (the ones we pull silent)."""
    return [cfg["track"] for p, cfg in config.PLUGINS.items() if p != active_plugin]


def _crossfade_to(new_plugin):
    """Crossfade so new_plugin's track is up and every other plugin track down."""
    osc_out.crossfade(track_up=_track_for(new_plugin),
                      tracks_down=_other_tracks(new_plugin))


def _apply_bank_fx():
    """CPU saver: enable the amp FX only on plugin tracks the active bank uses,
    bypass the rest. A bank's patches only ever use its own plugins, so this runs
    just at bank-change time — patch switches within a bank never touch it.
    (Muted/faded tracks still run their FX in REAPER, so this is what frees CPU.)"""
    if not config.BYPASS_UNUSED_AMPS:
        return
    used = {p["plugin"] for p in state.current_patches()}
    for name, cfg in config.PLUGINS.items():
        osc_out.set_fx_active(cfg["track"], name in used, fx=config.AMP_FX_INDEX)
    print(f"[fx] bank uses {sorted(used)}; bypassed "
          f"{sorted(set(config.PLUGINS) - used)}")


def patch_change(new_patch_index):
    """Activate a patch by index within the current setup."""
    # While the tuner is open, a foot tap (S1-S4) just exits it — back to the
    # patch you were on, no patch change.
    if state.tuner_active():
        toggle_tuner()
        return

    patches = state.current_patches()
    if not (0 <= new_patch_index < len(patches)):
        print(f"[patch] ignoring out-of-range patch index {new_patch_index}")
        return

    new_patch = patches[new_patch_index]
    old_patch = patches[state.active_patch_index()]

    if new_patch["plugin"] != old_patch["plugin"]:
        _crossfade_to(new_patch["plugin"])

    # Always send the PC to the (now-active) plugin.
    midi_io.send_pc(new_patch["plugin"], new_patch["preset_pc"])

    state.set_active_patch_index(new_patch_index)
    # Swap the expression effect (wah/whacky/off) to this patch's choice.
    _apply_patch_expr(new_patch, broadcast=False)
    ws.broadcast_state()
    print(f"[patch] active -> S{new_patch_index + 1} "
          f"{new_patch['name']} ({new_patch['plugin']} PC {new_patch['preset_pc']})")


def activate_setup(setup_id):
    """Switch to a setup: reset to its patch 0, crossfade if that patch's
    plugin differs from the currently active plugin, send PC (spec §4.7)."""
    # Capture the currently active plugin before we move the pointer.
    old_patch = state.current_patches()[state.active_patch_index()]
    old_plugin = old_patch["plugin"]

    state.set_active_setup(setup_id)   # moves to patch 0 of the new setup

    # Enable this bank's amps (and bypass the rest) BEFORE fading up, so the
    # target amp is processing by the time its track comes up.
    _apply_bank_fx()

    new_patch = state.current_patches()[0]
    if new_patch["plugin"] != old_plugin:
        _crossfade_to(new_patch["plugin"])
    midi_io.send_pc(new_patch["plugin"], new_patch["preset_pc"])
    _apply_patch_expr(new_patch, broadcast=False)

    ws.broadcast_state()
    print(f"[patch] setup -> {setup_id} (patch 0: {new_patch['name']})")


def apply_active_volumes():
    """Set REAPER volumes to the active patch's state: active plugin's track at
    unity, the other silent. Used on startup and when exiting the tuner."""
    patch = state.current_patches()[state.active_patch_index()]
    osc_out.set_initial_volumes(_track_for(patch["plugin"]),
                                _other_tracks(patch["plugin"]))


def toggle_tuner():
    """Toggle tuner mode (triggered by S1 long-press / CC 24, from anywhere).
    Activating mutes both plugin tracks via OSC; deactivating restores the
    active patch's volumes. The guitar still reaches the tuner agent's audio
    capture while muted, so pitch detection keeps working."""
    active = state.toggle_tuner_active()
    if active:
        for cfg in config.PLUGINS.values():
            osc_out.set_track_volume(cfg["track"], 0.0)
        print("[tuner] ON — muted")
    else:
        apply_active_volumes()
        print("[tuner] OFF — restored")
    ws.broadcast_state()
    return active


# --- Footswitch dispatch (mode-aware) --------------------------------------

def footswitch(control):
    """Single entry point for every footswitch CC (20-27). Routes by current
    mode so the same physical switches mean different things in normal / tuner /
    stomp mode."""
    # Holds = mode toggles, always available.
    if control == config.CC_TUNER:        # S1 long-press
        toggle_tuner()
        return
    if control == config.CC_STOMP:        # S2 long-press
        toggle_stomp()
        return
    if control == config.CC_WAH:          # S4 long-press
        toggle_expr_on()
        return
    if control == config.CC_LOOP:         # S3 long-press
        toggle_loop()
        return

    # Taps (CC 20-23).
    if control in config.CC_PATCH:
        idx = config.CC_PATCH[control]
        if state.tuner_active():
            toggle_tuner()                # any tap exits the tuner
        elif state.loop_active():
            _loop_tap(idx)                # taps drive the looper
        elif state.stomp_active():
            _stomp_tap(idx)               # taps drive the pedalboard
        else:
            patch_change(idx)


# --- Expression pedal -------------------------------------------------------

def expression(value):
    """Forward the expression pedal (CC 11) to the universal wah bus (Wah-In),
    so one wah VST after both amps responds regardless of which plugin is live.
    No broadcast — it's a continuous passthrough."""
    midi_io.send_cc("wah", config.EXPRESSION_CC, value, quiet=True)


def _resolve_expr_type(patch):
    """Which expression TYPE (wah/whacky) a patch uses: its own 'expr', else the
    plugin's 'expr_default'. (Legacy 'wah': true is treated as 'wah'.)"""
    m = patch.get("expr")
    if m in ("wah", "whacky"):
        return m
    if patch.get("wah"):
        return "wah"
    return config.PLUGINS.get(patch["plugin"], {}).get("expr_default", "wah")


def _apply_expr(broadcast=True):
    """Reflect the current (type, on) to REAPER: if ON, enable that effect's FX on
    the WAH track and bypass the other; if OFF, bypass both. The expression pedal
    (CC 11) then colours whichever is enabled."""
    active = state.expr_type() if state.expr_on() else None
    for name, fx in config.WAH_FX.items():
        osc_out.set_fx_active(config.WAH_TRACK, name == active, fx=fx)
    if broadcast:
        ws.broadcast_state()


def _resolve_expr_on(patch):
    """Whether the expression effect engages when this patch loads. Per-patch
    'expr_on' flag, default OFF. (Legacy 'wah': true counts as on.)"""
    if "expr_on" in patch:
        return bool(patch["expr_on"])
    return bool(patch.get("wah"))


def _apply_patch_expr(patch, broadcast=True):
    """On patch load, reset the expression effect to THIS patch's settings: its
    TYPE (wah/whacky, or plugin default) and its on/off (off unless the patch's
    expr_on flag is set). S4 toggles live but a patch switch resets to the flag."""
    state.set_expr_type(_resolve_expr_type(patch))
    state.set_expr_on(_resolve_expr_on(patch))
    _apply_expr(broadcast=broadcast)


def toggle_expr_on():
    """S4 long-press / board: turn the expression effect ON or OFF (engage/bypass).
    Does NOT change which effect (wah/whacky) — that's the type switch."""
    on = state.toggle_expr_on()
    _apply_expr()
    print(f"[expr] {'ON' if on else 'OFF'} ({state.expr_type()})")
    return on


def set_expr_type(t):
    """Switch the expression effect type wah<->whacky (from the header), and persist
    it onto the active patch so it sticks."""
    state.set_expr_type(t)
    state.set_active_patch_expr(t)
    _apply_expr()
    print(f"[expr] type -> {t}")
    return t


# --- Stomp Mode -------------------------------------------------------------

_tap_times = []


def _active_plugin():
    return state.current_patches()[state.active_patch_index()]["plugin"]


def _sync_blocks_from_preset():
    """Build the stomp slots (S2/S3/S4) from the active plugin's registry blocks,
    with each on/off state read from the patch's preset .xml (resolved via the
    library: preset_pc -> preset name)."""
    patch = state.current_patches()[state.active_patch_index()]
    plugin = patch["plugin"]
    blocks = config.PLUGIN_BLOCKS.get(plugin, [])
    lib = (state.get_rig().get("library") or {}).get(plugin, [])
    name = next((e.get("preset") for e in lib if e.get("pc") == patch["preset_pc"]), None)
    states = presets.read_block_states(plugin, name) if name else {}
    state.set_stomp_slots([
        {"label": b["label"], "on": bool(states.get(b["field"], False))}
        for b in blocks
    ])


def toggle_stomp():
    """Enter/exit Stomp Mode (S2 long-press). The plugin blocks are 'CC Toggle'
    (each pulse flips them), so we can't force a state — we just reset our on/off
    view to off on entry; the first tap of a block re-syncs it if needed.

    Stomp Mode is per-plugin: a plugin with no stomp blocks defined (e.g. Fortin)
    doesn't support it, so entering is a no-op."""
    if not state.stomp_active():
        plugin = state.current_patches()[state.active_patch_index()]["plugin"]
        if not config.PLUGINS.get(plugin, {}).get("blocks"):
            print(f"[stomp] {plugin} has no stomp blocks — ignoring")
            return False
    active = state.toggle_stomp_active()
    if active:
        _sync_blocks_from_preset()   # UI = the patch's real pedal states
        print("[stomp] ON")
    else:
        print("[stomp] OFF")
    ws.broadcast_state()
    return active


def _stomp_tap(idx):
    if idx == 0:                          # S1 = tap tempo
        _tap_tempo()
        return
    _toggle_block(idx - 1)                # S2/S3/S4 -> slot 0/1/2


def _toggle_block(slot):
    if slot >= len(config.STOMP_SLOT_CC):
        return
    on = not state.get_slot(slot)
    state.set_slot(slot, on)
    # 'CC Toggle' in the plugin flips on every pulse, so always send 127.
    midi_io.send_cc(_active_plugin(), config.STOMP_SLOT_CC[slot], 127)
    ws.broadcast_state()
    print(f"[stomp] slot {slot} {'ON' if on else 'OFF'}")


def _tap_tempo():
    """Compute BPM from the last few taps and set REAPER's host tempo. Shared by
    Stomp S1 and the click UI tap."""
    global _tap_times
    now = time.monotonic()
    if _tap_times and now - _tap_times[-1] > 2.0:   # stale -> restart
        _tap_times = []
    _tap_times.append(now)
    _tap_times = _tap_times[-4:]
    if len(_tap_times) >= 2:
        intervals = [b - a for a, b in zip(_tap_times, _tap_times[1:])]
        bpm = int(max(40, min(300, round(60.0 / (sum(intervals) / len(intervals))))))
        state.set_bpm(bpm)
        osc_out.set_tempo(bpm)
        ws.broadcast_state()
        print(f"[tempo] tap -> {bpm} BPM")


# --- Click track (UI transport) --------------------------------------------

def toggle_click():
    """Enable/disable the dedicated REAPER click track by muting/unmuting it
    (does NOT touch the REAPER metronome). Click ON = track unmuted."""
    on = not state.click_active()
    state.set_click_active(on)
    osc_out.set_track_mute(config.CLICK_TRACK, not on)
    ws.broadcast_state()
    print(f"[click] {'ON' if on else 'OFF'}")
    return on


def set_bpm(bpm):
    """Set the project tempo (BPM) directly from the UI (manual set / +/-)."""
    try:
        bpm = int(round(float(bpm)))
    except (TypeError, ValueError):
        return state._bpm
    bpm = max(40, min(300, bpm))
    state.set_bpm(bpm)
    osc_out.set_tempo(bpm)
    ws.broadcast_state()
    print(f"[click] bpm -> {bpm}")
    return bpm


def click_tap():
    """Tap-tempo from the touchscreen (same engine as Stomp S1 tap)."""
    _tap_tempo()


# --- Looper (Super8) -------------------------------------------------------
# We drive Super8's cell-1 via notes on Looper-In: rec (note1) cycles
# record/overdub/play, play (note2) toggles play/stop, reverse (note4). We mirror
# Super8's state machine so the tablet can colour the loop without feedback.

def toggle_loop():
    """Enter/exit Loop Mode (S3 long-press). Exiting does NOT stop the loop — it
    keeps playing while you switch patches/banks."""
    active = state.toggle_loop_active()
    if active:
        _apply_loop_sync(state.loop_sync())
        print("[loop] mode ON")
    else:
        _cancel_countin()              # drop any pending count-in on exit
        print("[loop] mode OFF (loop keeps playing)")
    ws.broadcast_state()
    return active


def _apply_loop_sync(mode):
    """Set Super8 sync (slider1) over OSC; on 'sync', also start the click so you
    hear the count while laying the first loop."""
    osc_out.set_fx_param(config.LOOPER_TRACK, config.LOOPER_FX_INDEX,
                         config.LOOPER_SYNC_FXPARAM,
                         config.LOOPER_SYNC_VALUE if mode == "sync" else 0.0)
    if mode == "sync" and not state.click_active():
        state.set_click_active(True)
        osc_out.set_track_mute(config.CLICK_TRACK, False)


def set_loop_sync(mode):
    """UI: choose free vs tempo-sync (select-and-forget)."""
    mode = state.set_loop_sync(mode)
    _apply_loop_sync(mode)
    ws.broadcast_state()
    return mode


def _loop_tap(idx):
    if idx == 0:                  # S1 = rec/dub/play cycle
        _loop_rec()
    elif idx == 1:                # S2 = play/stop
        _loop_play()
    elif idx == 2:                # S3 = reverse
        _loop_reverse()
    elif idx == 3:                # S4 = clear
        loop_clear()


# Super8 note1 transitions, mirrored: empty->rec->dub->play, play<->dub, stopped->dub.
_REC_NEXT = {"empty": "rec", "rec": "dub", "dub": "play", "play": "dub", "stopped": "dub"}


_countin_token = 0   # bumped to cancel an in-flight count-in


def _cancel_countin():
    global _countin_token
    _countin_token += 1
    state.set_loop_countin(0)


def _fire_rec(nxt):
    midi_io.send_note("looper", config.LOOPER_NOTES["rec"])
    state.set_loop_state(nxt)
    state.set_loop_countin(0)
    ws.broadcast_state()
    print(f"[loop] rec -> {nxt}")


def _loop_rec():
    # If counting in, a second S1 cancels it (back to where we were).
    if state.loop_countin() > 0:
        _cancel_countin()
        ws.broadcast_state()
        return
    cur = state.loop_state()
    nxt = _REC_NEXT.get(cur, "dub")
    # Count-in only when STARTING a record/overdub in sync mode (not mid-record,
    # not play). empty/play/stopped -> rec/dub is a record start.
    starting = cur in ("empty", "play", "stopped") and nxt in ("rec", "dub")
    if state.loop_sync() == "sync" and starting and config.LOOPER_COUNTIN_BEATS > 0:
        _start_countin(nxt)
    else:
        _fire_rec(nxt)


def _start_countin(nxt):
    """Click for N beats, then fire the Super8 record. Runs on a daemon thread; a
    later loop action bumps the token to cancel it."""
    global _countin_token
    _countin_token += 1
    token = _countin_token
    beats = config.LOOPER_COUNTIN_BEATS
    interval = 60.0 / max(40, min(300, state._bpm))
    # Make the click audible for the count.
    if not state.click_active():
        state.set_click_active(True)
        osc_out.set_track_mute(config.CLICK_TRACK, False)

    def run():
        for b in range(beats, 0, -1):
            if token != _countin_token:
                return                      # cancelled / superseded
            state.set_loop_countin(b)
            ws.broadcast_state()
            time.sleep(interval)
        if token == _countin_token:
            _fire_rec(nxt)

    threading.Thread(target=run, daemon=True).start()
    print(f"[loop] count-in {beats} -> {nxt}")


def _loop_play():
    # Stop/play also cancels a pending count-in.
    if state.loop_countin() > 0:
        _cancel_countin()
        ws.broadcast_state()
        return
    s = state.loop_state()
    if s in ("rec", "dub", "stopped"):
        nxt = "play"
    elif s == "play":
        nxt = "stopped"
    else:                          # empty: note2 does nothing
        return
    midi_io.send_note("looper", config.LOOPER_NOTES["play"])
    state.set_loop_state(nxt)
    ws.broadcast_state()
    print(f"[loop] play/stop -> {nxt}")


def _loop_reverse():
    if state.loop_state() == "empty":
        return
    midi_io.send_note("looper", config.LOOPER_NOTES["reverse"])
    state.set_loop_reversed(not state.loop_reversed())
    ws.broadcast_state()
    print(f"[loop] reverse -> {state.loop_reversed()}")


def loop_clear():
    """Wipe the loop via Super8's "kill" (delete all), which IS MIDI-assignable —
    assign the kill button to LOOPER_NOTES['clear'] on the Super8 GUI. Falls back
    to re-initing the FX via a REAPER action if one is configured."""
    _cancel_countin()
    midi_io.send_note("looper", config.LOOPER_NOTES["clear"])
    if config.LOOPER_CLEAR_ACTION:
        osc_out.select_track_exclusive(config.LOOPER_TRACK)
        osc_out.fire_action(config.LOOPER_CLEAR_ACTION)
    state.set_loop_state("empty")
    state.set_loop_reversed(False)
    ws.broadcast_state()
    print("[loop] clear")


def startup():
    """Initialize the rig on service start (spec §4.7):
      - rig.json is already loaded by state.load() in main startup.
      - set REAPER volumes: active plugin's track = 1.0, other = 0.0.
      - send the initial PC for the active patch.
    """
    patch = state.current_patches()[state.active_patch_index()]
    _apply_bank_fx()
    osc_out.set_initial_volumes(_track_for(patch["plugin"]),
                                _other_tracks(patch["plugin"]))
    midi_io.send_pc(patch["plugin"], patch["preset_pc"])
    _apply_patch_expr(patch, broadcast=False)
    # Start with the click track OFF (muted) and the project at the default tempo
    # so the BPM readout matches reality from boot.
    state.set_click_active(False)
    osc_out.set_track_mute(config.CLICK_TRACK, True)
    osc_out.set_tempo(state._bpm)
    print(f"[patch] startup active patch: {patch['name']} "
          f"({patch['plugin']} PC {patch['preset_pc']})")
