# Neural Rig — Build Progress & Findings

A running record of **what we built, how, and the mistakes not to repeat.** Covers
hardware, the Windows software stack, the REAPER project, and the Python service.

- **Vision / data model / UX decisions:** `../project_checkpoint_v2.md`
- **Authoritative spec:** `../rig_demo_spec (1).md` (BLE-primary)
- **Install / wiring:** [README.md](README.md) · **Day-to-day operation:** [USAGE.md](USAGE.md)

---

## Status (current)

**Stage 1 prototype — working end-to-end on real hardware with 4 amps.** A guitarist
plays through Neural DSP amps in REAPER and switches patches from the M-Vave Chocolate
Plus footswitch and/or a tablet, in sync. Built and verified this far:

- ✅ Patch switching (Program Change → in-plugin preset) across **Petrucci, Mayer, Plini, Fortin**
- ✅ Cross-plugin volume crossfade (active amp up, all others down) over OSC
- ✅ Config builder UI (`/config`): preset library from disk scan, build setups, reorder, per-patch wah flag
- ✅ Board UI (`/`): setup blocks, patch tiles, press-hold drag reorder, hold-row, live status
- ✅ Tuner (long-press S1) — mutes all, browser pitch detection, tablet overlay
- ✅ Stomp Mode (long-press S2) — tap-tempo + 3 per-plugin blocks, real per-patch states
- ✅ Universal wah — expression pedal sweep + S4-hold toggle + per-patch auto-on flag
- ✅ Per-bank amp **FX bypass** for CPU (unused amps stop processing)
- ✅ Startup / MIDI-reset scripts + docs

**Open / next:** confirm Plini/Fortin in-plugin MIDI mappings survive a REAPER project
save→reopen (non-X Plini stores them per-instance). Longer term: the v2 vision (2-chain
blend patches, setlists/songs, custom 2-switch unit, accels) is not yet implemented — the
current `/rig` is the simplified single-chain Stage 1.

---

## As-built architecture

```
 M-Vave Chocolate Plus ──BLE──► MIDIberry ──► LoopBe Internal MIDI ─┐
   (4 switches + exp pedal)                                          │  (foot CCs)
                                                                     ▼
                                              Python service (FastAPI + mido + python-osc)
                                                • owns rig.json + all patch logic
                          ┌──── MIDI Program Change / CC ────────────┤
                          ▼  (loopMIDI: Petrucci/Mayer/Plini/Fortin-In, Wah-In)
                       REAPER  ◄──── OSC: track volume + FX bypass ───┤  (192.168.1.3:8000)
                  (4 amp tracks + Wah + Guitar)                        │
                                                                       └─ HTTP + WebSocket
                                                                          ▼
                                                          Tablet board  /  Config  /  Tuner agent (PC)
```

One Python process owns everything. A **patch** = `plugin + preset_pc`. Switching sends a
PC to that plugin's loopMIDI port; if the patch crosses plugins, the service crossfades the
REAPER track volumes over OSC (no bypass clicks). A **setup** = a named bank of 4 patches.

**Vocabulary note:** the v2 doc says Setlist→Song→Bank→Patch(2-chain). The implementation
currently uses **setup** (≈ bank) → 4 **patches** (single chain each). Keep that mapping in
mind when reading the vision doc.

---

## Hardware

| Item | Role | Notes |
|------|------|-------|
| **M-Vave Chocolate Plus** | Foot controller (4 switches + TRS expression in) | BLE-primary, USB-C fallback. Configured in the **CubeSuite** app. Side switch H/U. |
| **Expression pedal** (TRS → Chocolate Plus) | Wah / continuous control | Sends **CC 11**. |
| **Audio interface (UMC1820)** | Guitar I/O | REAPER on ASIO holds it exclusively (see tuner finding). |
| **Windows 11 PC** | Hosts REAPER + the Python service | LAN IP `192.168.1.3`. |
| **Tablet** | Board UI | Same Wi-Fi; opens `http://192.168.1.3:8765/`. |

**Foot controller setup (CubeSuite):** each switch sends a CC on channel 1 (= mido channel 0).
Mode set to send distinct CCs on short/long press. Map below.

---

## Windows software stack & how it was set up

Installers live in the project root (`PerfectBluetoothMidi.exe`, the Windows MIDI Services
SDK runtime, `loopMIDISetup.exe`).

1. **loopMIDI** (Tobias Erichsen) — create virtual MIDI ports named **exactly**:
   `Petrucci-In`, `Mayer-In`, `Plini-In`, `Fortin-In`, `Wah-In`. These carry PC/CC from the
   Python service into REAPER. ⚠️ Creating a port *after* the Windows MIDI service is running
   leaves it dead (0 data) — see Findings #8.
2. **BLE bridge for the footswitch** — pair the Chocolate Plus over Bluetooth, then bring it
   into Windows MIDI. The path we settled on:
   **Chocolate Plus → (BLE) → MIDIberry → routed to → LoopBe Internal MIDI → Python.**
   - MIDIberry must have **both** its input (the BLE foot controller) **and** output (LoopBe)
     selected; a BLE idle/reconnect can silently drop the forward — re-select LoopBe.
   - `config.FOOTCTRL_MIDI_IN = "LoopBe Internal MIDI"`. **Do not** point it at the direct
     USB "FootCtrlPlus" device — a connected USB hijacks the stack (Findings #13).
3. **REAPER OSC surface** — Prefs → Control/OSC/web → add OSC (Open Sound Control):
   device port 9000, **local listen port 8000**, **Local IP `192.168.1.3`** (chosen from the
   dropdown — can't be free-typed), pattern **Default**, and ✅ **"Allow binding messages to
   REAPER actions and FX learn"** (required for FX bypass — Findings #10).
4. **Windows Firewall** — allow inbound on TCP **8765** the first time the service runs, so the
   tablet can reach it.
5. **Python env** — `python -m venv .venv` in `rig/`, `pip install -r requirements.txt`
   (fastapi, uvicorn, mido, python-rtmidi, python-osc).

---

## REAPER project setup

- **Tracks (order matters — OSC addresses by absolute number):** current layout —
  1 = **Click** (`CLICK_TRACK`), 2 = **Looper** (`LOOPER_TRACK`, hosts Super8), 3 = **Guitar rig**
  folder parent, 4 = **Petrucci**, 5 = **Mayer**, 6 = **Plini**, 7 = **Fortin**, 8 = **Wah**,
  9 = **Guitar**. ⚠️ A folder parent or any new/reordered track shifts these — they must match
  `config.PLUGINS[...]["track"]`, `CLICK_TRACK`, and `LOOPER_TRACK`. Only the 4 amp numbers +
  click + looper matter to the code (Wah/Guitar aren't OSC-addressed). Update config + restart
  after any reorder.
- Each amp track: **VST2** Neural plugin (⚠️ not VST3 — Findings #1), its loopMIDI port set as
  the track's MIDI input and **routed into the FX chain**.
- **Preset switching is configured inside each plugin**, not by list order: plugin → MIDI
  Mappings → **PC Preset** → choose preset → assign **PC #n** (0-based). Mirror those into the
  config builder's library (Findings #2, #3).
- **Fortin stomp toggles**: in the Fortin plugin's MIDI Mappings add three **CC Toggle** rows:
  **CC 40 → Zuul**, **CC 41 → Hexdrive**, **CC 42 → Grind**. (Same CC numbers carry DRIVE/DELAY/
  REVERB on the other amps — they're routed to each plugin's own port.)
- **Wah**: a wah VST on track 5; CC 11 (expression) mapped to its wah, and CC 43 to its on/off.

---

## The Python service (`rig/`)

| File | Responsibility |
|------|----------------|
| `config.py` | **Single source of tweakables.** `PLUGINS` registry (label, midi_out port, REAPER track, preset_dir, stomp blocks), CC map, OSC host, crossfade/bypass settings. |
| `main.py` | FastAPI app: startup, routes (`/`, `/config`, `/tuner-agent`, `/api/*`, `/ws`), static serving. |
| `state.py` | In-memory rig + `rig.json` read/write/validate; tuner/stomp/wah runtime state; `state_dict()` broadcast payload. |
| `patch.py` | Core orchestration: patch/setup change, crossfade, FX bypass, tuner/stomp/wah, startup. |
| `midi_io.py` | Foot CC listener (callback thread) + PC/CC sender; base-name port resolution. |
| `osc_out.py` | OSC track volume, crossfade ramp, tempo, FX bypass. |
| `presets.py` | Scans Neural preset folders for the builder; **multi-format** block-state reader. |
| `ws.py` | WebSocket manager; thread-safe broadcast from the MIDI thread. |
| `static/` | `index.html` (board) + `perf.js`, `config.html` + `config.js`, `tuner-agent.html` + `pitch-worklet.js`, `css/`. |

**Render-from-server:** taps POST to the API; the server mutates state and pushes the full
state over WebSocket; clients re-render. Foot and tablet stay in lockstep.

---

## Control map

| Foot | Tap (CC) | Hold (CC) |
|------|----------|-----------|
| S1 | Patch 1 (CC 20) | **Tuner** (CC 24) |
| S2 | Patch 2 (CC 21) | **Stomp** (CC 25) |
| S3 | Patch 3 (CC 22) | — (CC 26, reserved) |
| S4 | Patch 4 (CC 23) | **Wah** on/off (CC 27) |

- Foot channel **0** (CubeSuite "channel 1"). Expression pedal → **CC 11**.
- **Stomp block toggles** sent to the active plugin: **CC 40 / 41 / 42** = S2 / S3 / S4.
  - Petrucci / Mayer / Plini → DRIVE / DELAY / REVERB
  - Fortin → ZUUL / HEXDRIVE / GRIND
- **Expression effect** = TYPE (wah/whacky) + ON/OFF, kept separate:
  - The WAH track (`WAH_TRACK`) holds **NA Wah** (fx 1) + **Whacky II** whammy (fx 2).
  - **TYPE** is per-patch (`expr` = `wah`/`whacky`, default per plugin via
    `expr_default`; petrucci/plini/fortin = whacky, mayer = wah). Set in the config
    builder or switched live from the **header EXPR button** (persists to the patch).
  - **ON/OFF** resets per patch: each patch has an `expr_on` flag (default off) that
    decides whether the effect engages on load. **S4 long-press** (or tapping the EXPR
    hold cell) is a **live override** — but switching patches resets to the new patch's
    flag (off unless flagged). It does NOT change the type.
  - We reflect (type, on) to REAPER by FX-bypassing the inactive pedal over OSC
    (`WAH_FX`); OFF bypasses both. Expression pedal CC 11 → Wah-In drives whichever
    is active (map CC 11 to the wah position AND the Whacky pitch bar).
- **Crossfade**: `UNITY_VOL = 0.716` (≈ 0 dB), 30 ms / 6 steps, off = 0.0.
- **FX bypass**: OSC `/track/N/fx/1/bypass`, **1.0 = active, 0.0 = bypassed**.
- **Click track** (`CLICK_TRACK`): enable/disable = OSC `/track/N/mute` (1.0 = muted) on the
  click audio track — NOT the REAPER metronome. BPM = project tempo via `/tempo/raw` (tap or
  ±1). Tablet-only control (header bar); shares `_bpm` with Stomp tap-tempo. Muted on startup.
- **Looper** (`LOOPER_TRACK`, Super8 JSFX): S3 long-press → Loop Mode. We drive Super8 cell 1
  by sending notes on `Looper-In` (`LOOPER_NOTES`: rec=note1, play=note2, reverse=note4). Only
  those 3 are MIDI-mappable in Super8 — **clear ("kill") is GUI-only, no undo**. We mirror
  Super8's state machine (empty→rec→dub→play, play↔stopped) so the tablet colours the loop with
  NO feedback. Sync (free/project) = FX param `slider1` over OSC (normalized; project=0.5).
  CLEAR re-inits the FX via a REAPER action (`LOOPER_CLEAR_ACTION`, TBD). Loop is on its own
  track so it bakes the wet signal and keeps playing across patch/bank changes.
  **Count-in (sync mode only):** starting a record/overdub (S1: empty→rec or play→dub) waits
  `LOOPER_COUNTIN_BEATS` (3) beats with the click on, showing a 3-2-1 on the tablet, then fires
  Super8's record (a daemon thread, cancellable by stop/clear/exit). Play never counts in. Loop
  *length* quantization is Super8's `sync: project` job; for grid-locked *start* use Super8
  `sync: playback` + transport rolling.

---

## What we built, in order (with how)

1. **Core chain** — BLE foot → PC switch → crossfade → tablet, render-from-server. Got it
   working only after: VST2 (not VST3), in-plugin PC-Preset mappings, 0-indexed PC, and a
   REAPER restart to clear stale loopMIDI handles.
2. **Config builder** — scans `C:\ProgramData\Neural DSP\...\*.xml` for preset names; user
   builds setups by picking presets, reorders patches, saves to `rig.json`.
3. **Board polish** — setup "blocks", press-and-hold drag to reorder patches live.
4. **Tuner** — long-press S1 mutes all tracks (OSC) and shows a tuner. Pitch detection runs in
   a **browser tab on the PC** (`/tuner-agent`) via getUserMedia + an **AudioWorklet** (audio
   thread, survives backgrounding), relayed over WebSocket to the tablet overlay. Short-tap any
   switch to exit. (See Findings #12 for the dead ends.)
5. **Stomp Mode** — long-press S2: S1 = tap-tempo (sets REAPER host tempo over OSC), S2/S3/S4
   toggle the active plugin's 3 blocks via "CC Toggle" pulses. The on/off LEDs are read from the
   patch's actual preset file.
6. **Universal wah** — expression CC 11 forwarded to `Wah-In`; S4-hold toggles it; later added a
   **per-patch wah flag** (config builder) that auto-engages on load and **resets off on every
   patch change**.
7. **4-plugin generalization** — refactored hardcoded petrucci/mayer into a `PLUGINS` registry;
   added **Plini** and **Fortin NTS**; generalized crossfade to N tracks. Fortin's stomp blocks
   are its real pedals: **Zuul (gate) / Hexdrive (drive) / Grind (boost)**.
8. **Per-bank FX bypass** — on bank change, bypass the amps that bank's patches don't use; enable
   the ones they do. Big CPU saver (muting alone does nothing — Findings #10).
9. **Multi-format preset reader** — Neural stores block states three different ways; the reader
   now handles all (Findings #11).
10. **Ops tooling** — `start-rig.bat`/`.ps1`, `reset-midi.bat`/`.ps1`, `USAGE.md`, this doc.

---

## Findings — do NOT relearn these

1. **Plugins MUST be VST2, not VST3.** REAPER does not pass MIDI **Program Change** to VST3
   (CC gets through, PC does not). Preset switching silently fails on VST3.
2. **Preset switching lives INSIDE the plugin instance.** MIDI Mappings → PC Preset → PC #n
   (0-based). It saves **with the REAPER project**, not in the Neural `DefaultMidi.xml` (that
   stays empty). Swapping plugin format wipes the mappings — redo them.
3. **Everything is 0-indexed for PC.** Plugin `PC #0` == our `preset_pc 0` == wire byte 0.
4. **After creating/reordering loopMIDI ports, RESTART REAPER** — it holds stale handles and
   receives nothing until re-enumerated. (Different from #8.)
5. **OSC track volume is a normalized fader position, not gain.** `1.0` = fader max (clipping);
   `UNITY_VOL = 0.716` ≈ 0 dB on this rig. Off = `0.0`.
6. **REAPER OSC Local IP** is a dropdown of detected interfaces — set `REAPER_OSC_HOST` to match
   it (currently `192.168.1.3:8000`), don't force 127.0.0.1.
7. **rtmidi port names carry a shifting trailing index** ("Petrucci-In 4"). `midi_io` matches by
   base name, so config holds just the bare name.
8. **A loopMIDI port showing 0 data = Windows MIDI service stale-state bug (#835).** Ports created
   after `midisrv` started pass nothing. Fix: **elevated `Restart-Service midisrv -Force`** (or
   reboot), **USB unplugged**, then **restart the backend** (its handles go stale too). This is
   what `reset-midi.bat` does. Revived Plini-In/Fortin-In this way.
9. **Do NOT run uvicorn with `--reload`.** It **stalls** on this app — the MIDI listener thread +
   loopMIDI handles + port 8765 don't release, so the new worker never starts and the **old code
   keeps serving** (edits appear to do nothing). Always hard-restart.
10. **FX bypass, not mute, saves CPU — and it needs a REAPER setting.** A muted/faded track still
    runs its FX. REAPER ignores incoming `/track/N/fx/M/bypass` unless **"Allow binding messages
    to REAPER actions and FX learn"** is ticked. Polarity: **1.0 = active, 0.0 = bypassed**;
    FX numbers are **1-based** (amp = fx 1).
11. **Neural presets come in 3 on-disk formats** — the block-state reader tries each:
    - Petrucci/Mayer (X-series): binary `field<ctrl>true|false` — `overdriveActive` / `delayActive` / `reverbActive`.
    - Plini (non-X): binary 8-byte double `field␀value␀…<double>` (1.0 = on) — `overDrivePedalActiveID` / `delayActiveID` / `reverbActiveID`.
    - Fortin: User presets = binary double; **factory/Artists presets = plain-text XML** `zuul_bypass="1.0"` — `zuul_bypass` / `ts_bypass` / `booster_bypass`.
    Per-plugin field names live in `PLUGINS[...]["blocks"]`.
12. **Tuner capture:** REAPER on **ASIO** holds the interface exclusively, blocking Python/Browser
    capture of the same input. ReaTune→MIDI also failed (REAPER won't route FX-generated MIDI to
    hardware out). What worked: **browser getUserMedia on the PC** (default mic input) + an
    **AudioWorklet** (a rAF loop gets throttled when the agent tab is backgrounded — the worklet
    runs on the audio thread and doesn't).
13. **`midisrv` restart can break the live MIDI stack if USB is connected** — a direct USB
    "FootCtrlPlus" input hijacks everything. **Unplug the Chocolate Plus USB** before resetting;
    stay on the BLE→MIDIberry→LoopBe path.
14. **No per-tap `rig.json` writes** — they caused `WinError 5` on `os.replace`. Only an explicit
    config save persists; runtime state (active patch, tuner/stomp/wah) is in-memory only.
15. **Fortin `*_bypass` reads 1.0 = engaged** (verified against the "redneck" preset + the plugin's
    lit LEDs), despite the "bypass" name. Same for Plini's `...ActiveID` (1.0 = on).
16. **Plini's folder is `Archetype Plini`, not "Archetype Plini X"**, and it's the **non-X** plugin
    — its MIDI mappings store per-instance/project (confirm they survive a project reopen).
17. **Cache-bust static assets** with `?v=N` (bumped on every frontend change) — hard-refresh the
    tablet after updates.

---

## Files & scripts quick reference

- `start-rig.bat` / `start-rig.ps1` — start backend (no `--reload`), open tuner agent + board, print URLs.
- `reset-midi.bat` / `reset-midi.ps1` — elevated `midisrv` restart (the #8 fix).
- `config.py` — all tweakables (the `PLUGINS` registry is the main one).
- `rig.json` — the live setups + preset library (edit via `/config`).
