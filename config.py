"""Hardcoded constants for the rig demo.

Everything the user is likely to tweak based on their actual hardware/OS lives
here, at the top of one file. See spec §4.2.
"""

# --- MIDI input: the foot controller ---------------------------------------
# Transport is BLE-primary (spec §2.2/§7.2): pair the Chocolate Plus over
# Bluetooth and bridge it into Windows MIDI with "Perfect Bluetooth MIDI for
# Windows". The bridge exposes it as a normal Windows MIDI input; its name is
# whatever the bridge advertises. USB U-mode is the documented fallback and
# appears as something like "MIDIIN2 (Chocolate Plus)". Either way, confirm the
# exact name and paste it here:
#     python -c "import mido; print(mido.get_input_names())"
# Transport is transparent to the rest of the system — only this string changes.
# Resolved bring-up path (BLE): Chocolate Plus --BLE--> MIDIberry (Bluetooth MIDI
# IN) --routes to--> LoopBe Internal MIDI, which our process reads over WinMM.
# MIDIberry must be running with that route active for footswitches to arrive.
# Names are matched by base — the trailing rtmidi index (" 0", " 4", ...) is
# ignored — so just write the stable part of the name.
FOOTCTRL_MIDI_IN = "LoopBe Internal MIDI"

# --- Plugins (the amp/effect VSTs) -----------------------------------------
# One registry per plugin: the loopMIDI port we send Program Changes to (create
# it in loopMIDI, named exactly like this — rtmidi's trailing index is matched
# by base name), the REAPER track number (1-indexed, for the OSC volume
# crossfade), a UI label, the preset folder (config builder scan), and which
# preset .xml field reflects each stomp block.
#
# Add a plugin = add a row here + create its loopMIDI port + REAPER track.
# TRACK NUMBERS must match your REAPER track order (top track = 1) — update if
# you reorder tracks.
PLUGINS = {
    "petrucci": {
        "label": "Petrucci X", "midi_out": "Petrucci-In", "track": 4,
        "expr_default": "whacky",   # default expression effect for this plugin
        "preset_dir": r"C:\ProgramData\Neural DSP\Archetype Petrucci X",
        "blocks": [
            {"label": "DRIVE",  "field": "overdriveActive"},
            {"label": "DELAY",  "field": "delayActive"},
            {"label": "REVERB", "field": "reverbActive"},
        ],
    },
    "mayer": {
        "label": "John Mayer X", "midi_out": "Mayer-In", "track": 5,
        "expr_default": "wah",
        "preset_dir": r"C:\ProgramData\Neural DSP\Archetype John Mayer X",
        "blocks": [
            {"label": "DRIVE",  "field": "overdriveActive"},
            {"label": "DELAY",  "field": "delayActive"},
            {"label": "REVERB", "field": "reverbActive"},
        ],
    },
    "plini": {
        "label": "Plini X", "midi_out": "Plini-In", "track": 6,
        "expr_default": "whacky",
        "preset_dir": r"C:\ProgramData\Neural DSP\Archetype Plini",
        # Plini (non-X) preset fields differ from the X-series amps: binary-double
        # params named '...ActiveID' (1.0 = engaged).
        "blocks": [
            {"label": "DRIVE",  "field": "overDrivePedalActiveID"},
            {"label": "DELAY",  "field": "delayActiveID"},
            {"label": "REVERB", "field": "reverbActiveID"},
        ],
    },
    "fortin": {
        "label": "Fortin NTS", "midi_out": "Fortin-In", "track": 7,
        "expr_default": "whacky",
        "preset_dir": r"C:\ProgramData\Neural DSP\Fortin NTS Suite",
        # Fortin's three onboard pedals (signal order, left→right in the plugin).
        # Fields are doubles in the preset (1.0 = engaged); reader handles that.
        "blocks": [
            {"label": "ZUUL",     "field": "zuul_bypass"},     # noise gate
            {"label": "HEXDRIVE", "field": "ts_bypass"},       # overdrive
            {"label": "GRIND",    "field": "booster_bypass"},  # clarity/boost
        ],
    },
}
VALID_PLUGINS = set(PLUGINS)

# Expression bus: the WAH track holds two expression FX in series — a wah (NA Wah)
# and a whammy (Whacky II). The expression pedal (CC 11) is forwarded to Wah-In so
# whichever is active responds; map CC 11 to the wah position AND the Whacky pitch
# bar inside each plugin. Per patch we pick which one is active by FX-bypassing the
# other over OSC (see EXPR / WAH_FX below).
WAH_MIDI_OUT = "Wah-In"

# The WAH track and the 1-based FX index of each expression pedal on it.
WAH_TRACK = 8
WAH_FX = {"wah": 1, "whacky": 2}   # NA Wah = fx 1, Whacky II = fx 2
# Per-patch expression effect: "wah" | "whacky" | "off" (both bypassed). A patch's
# own "expr" wins; otherwise the plugin's "expr_default" (above); else "off".
EXPR_MODES = ["off", "wah", "whacky"]

# --- REAPER OSC ------------------------------------------------------------
# REAPER's OSC control surface listens here (Preferences -> Control/OSC/web).
# Must match REAPER's OSC "Local IP" + "Local listen port". REAPER's Local IP
# dropdown only offers detected interfaces, so we match its LAN IP here rather
# than forcing it to 127.0.0.1. If this PC's LAN IP changes, update this.
REAPER_OSC_HOST = "192.168.1.3"
REAPER_OSC_PORT = 8000

# (Per-plugin REAPER track numbers now live in the PLUGINS registry above.)

# Click track: a dedicated audio click track in REAPER (NOT the REAPER metronome).
# Enabling/disabling the click toggles this track's MUTE over OSC; the BPM control
# sets the project tempo (/tempo/raw). Update if the click track moves.
CLICK_TRACK = 1

# --- Looper (Super8 on a dedicated track) ----------------------------------
# Super8 (REAPER's built-in JSFX looper) lives on LOOPER_TRACK, fed by the guitar
# rig's audio. We drive it with MIDI notes through the LOOPER_MIDI_OUT loopMIDI
# port -> the looper track's MIDI input -> Super8. Per Super8's source, only three
# per-cell functions are MIDI-assignable; map these notes on the Super8 GUI (cell 1):
#   note1 = record/overdub/play cycle, note2 = play/stop, note4 = reverse.
LOOPER_TRACK    = 2
LOOPER_MIDI_OUT = "Looper-In"
# Cell-1 triggers. rec/play match Super8's DEFAULT assignments (seen on its GUI:
# rec=36, ply=37). reverse + clear(kill) are unassigned by default — assign them
# on the Super8 GUI (ctrl+right-click the box, then tap the function so it grabs
# the note) to use S3=reverse / S4=clear.
LOOPER_NOTES = {"rec": 36, "play": 37, "reverse": 60, "clear": 61}
# Super8's sync slider (slider1) is the first FX param. REAPER OSC fxparam values
# are NORMALIZED (0..1) over the slider's range (0..2 here): free=0 -> 0.0,
# project=1 -> 0.5. FX param index is 1-based (verify on bring-up).
LOOPER_FX_INDEX        = 1   # 1-based: Super8 is the first FX on the looper track
LOOPER_SYNC_FXPARAM    = 1   # 1-based: slider1 (sync)
LOOPER_SYNC_VALUE      = 0.5  # normalized value for "project tempo" sync
# CLEAR is not MIDI-mappable in Super8 ("kill" is GUI-only). We clear by firing a
# REAPER action (set the looper track's FX offline+online to re-init) over OSC.
# 0 = disabled (find/confirm the action id on bring-up).
LOOPER_CLEAR_ACTION = 0
# Count-in (sync mode only): beats of click before a record/overdub actually starts.
# 0 disables. Play/stop never count in.
LOOPER_COUNTIN_BEATS = 3

# CPU optimization: a REAPER track still runs its FX even when MUTED or faded to
# silence, so all amp sims process all the time by default. To save CPU we bypass
# the amp FX on plugin tracks the active bank (setup) doesn't use, and re-enable
# them when a bank that needs them is selected (instant — the plugin stays
# loaded). The Neural amp is the first FX on each plugin track.
BYPASS_UNUSED_AMPS = True
AMP_FX_INDEX = 1   # 1-based FX slot of the amp on each plugin track

# --- Foot controller CC mapping --------------------------------------------
# CC numbers the Chocolate Plus footswitches send (configured in CubeSuite).
# Use distinct CCs on a single channel. Map each CC -> patch index (0-based).
#   CC 20 -> patch 0 (S1), CC 21 -> patch 1 (S2), etc.
CC_PATCH = {20: 0, 21: 1, 22: 2, 23: 3}

# S1 long-press (CC 24) toggles the tuner from anywhere.
CC_TUNER = 24
# S2 long-press (CC 25) toggles Stomp Mode for the current patch.
CC_STOMP = 25
# S3 long-press (CC 26) toggles Loop Mode (Super8 looper).
CC_LOOP = 26
# S4 long-press (CC 27) toggles the universal wah on/off.
CC_WAH = 27
# CC sent to the wah VST (via Wah-In) to enable/disable it (127 = on, 0 = off).
# Map this CC to the wah's bypass/active in the wah VST.
WAH_TOGGLE_CC = 43

# All footswitch CCs we care about (taps 20-23 + holds 24-27). Anything else on
# the wire is ignored.
FOOTCTRL_CCS = set(CC_PATCH) | {24, 25, 26, 27}

# Expression pedal (TRS into the Chocolate Plus) sends CC 11. We forward it,
# value and all, to the currently-active plugin's port — map CC 11 to wah /
# volume / etc. inside each plugin's MIDI Mappings.
EXPRESSION_CC = 11

# Stomp Mode: while active, S2/S3/S4 taps toggle the active plugin's three blocks
# (defined per plugin in PLUGINS[...]["blocks"], in this slot order). Each tap
# sends the slot's CC (below) to the ACTIVE plugin's port; map that CC to the
# corresponding block as a 'CC Toggle' in that plugin's MIDI Mappings. The CCs are
# the same across plugins — they're routed to a specific plugin's port, so e.g.
# CC 40 means DRIVE on Petrucci and ZUUL on Fortin.
#   slot 0 = S2, slot 1 = S3, slot 2 = S4
STOMP_SLOT_CC = [40, 41, 42]

# Per-plugin block list (label + preset .xml field), straight from the registry.
# Lets the UI label each switch and show the real per-patch pedal state.
PLUGIN_BLOCKS = {k: v["blocks"] for k, v in PLUGINS.items()}

# MIDI channel the footswitch sends on. mido channels are 0-indexed, so
# "channel 1" in the CubeSuite UI is 0 here. Set to None to accept any channel.
FOOTCTRL_CHANNEL = 0

# --- Crossfade timing ------------------------------------------------------
# When a patch crosses plugins we ramp one track's volume up and the other's
# down over CROSSFADE_MS in CROSSFADE_STEPS linear steps (~5 ms per step).
# Tune by ear in Phase D if 30 ms clicks (may need 50-80 ms).
CROSSFADE_MS    = 30
CROSSFADE_STEPS = 6

# Normalized OSC volume that = 0 dB (unity) on REAPER's fader. REAPER's
# /track/N/volume is a normalized fader POSITION, not linear gain — 1.0 is the
# fader maximum (clipping-hot), not unity. Calibrated on this rig; adjust if the
# fader range differs. "Off" stays 0.0 (silence).
UNITY_VOL = 0.716

# --- Webserver -------------------------------------------------------------
HTTP_HOST = "0.0.0.0"   # bind all interfaces so a tablet on the LAN can reach
HTTP_PORT = 8765

# --- Neural DSP preset scanning (config builder) ---------------------------
# Root folder where each plugin stores its preset .xml files (filename = preset
# name). The builder UI scans these so you pick real preset names instead of
# typing PC numbers. The PC# itself is assigned in the plugin's MIDI Mappings
# (0-based "PC #n") and mirrored into our library.
NEURAL_PRESET_DIRS = {k: v["preset_dir"] for k, v in PLUGINS.items()}

# --- Data ------------------------------------------------------------------
# rig.json lives next to this file (project root of /rig).
import os
RIG_JSON_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rig.json")
