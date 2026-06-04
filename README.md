# Chocolate Plus × REAPER Guitar Rig

A modular **Neural DSP guitar pedalboard appliance**. Play through four Neural DSP amps
hosted in REAPER and switch patches from an **M-Vave Chocolate Plus** footswitch (BLE) and/or
a **tablet** touchscreen — in lockstep. Built from a small Python service (FastAPI + mido +
python-osc) that owns the rig state and talks to REAPER over MIDI (loopMIDI) and OSC.

Amps: **Petrucci · John Mayer · Plini · Fortin NTS** · universal **Wah** · a tempo **Click**
track · and a **Super8 looper**.

> **Just want to operate it day to day?** See **[USAGE.md](USAGE.md)**.
> **Want the full build history + every gotcha we hit?** See **[PROGRESS.md](PROGRESS.md)**.

---

## Contents

- [Features](#features)
- [How it works](#how-it-works)
- [What you need](#what-you-need-hardware)
- [Software to install](#software-to-install)
- [Install the service](#install-the-service)
- [REAPER project setup](#reaper-project-setup)
- [Configure `config.py`](#configure-configpy)
- [Run it](#run-it)
- [Using it (foot + tablet)](#using-it)
- [Troubleshooting](#troubleshooting)
- [Project layout](#project-layout)

---

## Features

- **Patch switching** — foot or tablet selects a patch (plugin + preset); a MIDI Program
  Change loads the preset inside the plugin.
- **Cross-plugin crossfade** — switching amps ramps REAPER track volumes over OSC (no clicks);
  the active amp comes up, all others go silent.
- **Per-bank FX bypass** — amps a bank doesn't use are FX-bypassed for CPU (muting alone
  doesn't stop a plugin from processing).
- **Config builder** (`/config`) — scan each plugin's presets from disk, build setups (banks)
  of 4 patches, reorder, set a per-patch "wah on load" flag — all in the browser.
- **Tuner** — long-press S1: mutes everything, shows a tuner on the tablet (browser pitch
  detection on the PC).
- **Stomp Mode** — long-press S2: S1 = tap-tempo, S2/S3/S4 toggle the active amp's three
  blocks (DRIVE/DELAY/REVERB on the amps; ZUUL/HEXDRIVE/GRIND on Fortin), showing real
  per-patch pedal states read from the preset files.
- **Universal Wah** — an expression pedal sweeps a wah VST after the amps; long-press S4
  toggles it; a per-patch flag can auto-engage it.
- **Click / metronome** — a header button + modal: enable/disable a click track, set BPM
  (tap, type, or ±1) → drives the project tempo.
- **Looper** — long-press S3: Super8 looper with REC▸DUB▸PLAY / STOP / REVERSE / CLEAR and a
  colour-coded status ring (red/amber/green). The loop bakes the wet tone and keeps playing
  while you switch patches/banks.

## How it works

```
 M-Vave Chocolate Plus ──BLE──► MIDIberry ──► LoopBe Internal MIDI ─┐  (foot CCs)
   (4 switches + exp pedal)                                          ▼
                                          Python service (FastAPI + mido + python-osc)
                                            • owns rig.json + all patch logic
                        ┌──── MIDI (loopMIDI) ─────────────────────┤
                        ▼  Petrucci/Mayer/Plini/Fortin-In, Wah-In, Looper-In
                     REAPER  ◄──── OSC: volume / FX bypass / tempo / mute ──┤
                (amps + Wah + Click + Super8 looper)                         │
                                                                            └─ HTTP + WebSocket
                                                                               ▼
                                                       Tablet board · Config · Tuner agent (PC)
```

One Python process owns everything; the browser is a thin render-from-server client (taps
POST, the server mutates state and pushes it back over WebSocket so foot and tablet stay in
sync). A **patch** = `plugin + preset_pc`; a **setup** (bank) = 4 patches.

---

## What you need (hardware)

| Item | Role |
|------|------|
| **Windows 11 PC** | Runs REAPER + the Python service |
| **M-Vave Chocolate Plus** | 4-switch BLE footswitch (+ TRS expression input). Configured in the **CubeSuite** app |
| **Expression pedal** (TRS) | Wah / continuous control (sends CC 11) |
| **Audio interface** | Guitar I/O (this rig used a Behringer UMC1820 on ASIO) |
| **Tablet** | The performance board UI (any modern browser, same Wi-Fi) |

## Software to install

| Software | Why |
|----------|-----|
| **[REAPER](https://www.reaper.fm/)** | DAW host. Plugins must be loaded as **VST2** (see gotchas) |
| **Neural DSP** plugins | Archetype **Petrucci X**, **John Mayer X**, **Archetype Plini**, **Fortin NTS Suite** — plus a **wah** VST |
| **[loopMIDI](https://www.tobias-erichsen.de/software/loopmidi.html)** | Virtual MIDI ports (PC/CC/notes from the service → REAPER) |
| **[MIDIberry](https://apps.microsoft.com/detail/9n39720h2m05)** | Bridges the BLE footswitch into Windows MIDI, routed to LoopBe |
| **LoopBe Internal MIDI** | The virtual port the footswitch lands on (read by the service) |
| **[Perfect Bluetooth MIDI for Windows](https://mayerwin.github.io/Perfect-Bluetooth-MIDI-For-Windows/)** | BLE-MIDI bridge for the Chocolate Plus |
| **[Python 3.12+](https://www.python.org/)** | Runs the service |

**Create these loopMIDI ports** (exact names): `Petrucci-In`, `Mayer-In`, `Plini-In`,
`Fortin-In`, `Wah-In`, `Looper-In`. ⚠️ A port created *after* the Windows MIDI service started
won't pass data — see [Troubleshooting](#troubleshooting).

## Install the service

```powershell
cd rig
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

---

## REAPER project setup

### Tracks (order matters — OSC addresses by absolute track number)

The current project layout (yours can differ — just keep `config.py` in sync):

| # | Track | Notes |
|---|-------|-------|
| 1 | **Click** | An audio click track. Enable/disable = mute via OSC (`CLICK_TRACK`) |
| 2 | **Looper** | Hosts the **Super8** JSFX looper (`LOOPER_TRACK`) |
| 3 | **Guitar rig** | Folder parent (sums the amps + wah) |
| 4–7 | **Petrucci / Mayer / Plini / Fortin** | Amp tracks (`PLUGINS[...]["track"]`) |
| 8 | **Wah** | The wah VST bus |
| 9 | **Guitar** | Dry guitar input |

### Each amp track

1. Load the Neural plugin as **VST2** (not VST3 — REAPER won't pass Program Change to VST3).
2. Set the track's **MIDI input** to its loopMIDI port (e.g. `MIDI: Petrucci-In → All Channels`),
   **record-arm** it, and turn **Monitor Input** on — this is what lets incoming MIDI reach the
   plugin.
3. Inside the plugin, open **MIDI Mappings → PC Preset**, pick a preset, assign a **`PC #n`**
   (0-based). Mirror those preset→PC numbers into the config builder's library. The mapping is
   stored **in the plugin instance / REAPER project**.
4. **Fortin** stomp toggles: add three **CC Toggle** rows — **CC 40 → Zuul**, **CC 41 → Hexdrive**,
   **CC 42 → Grind**. (Same CC numbers carry DRIVE/DELAY/REVERB on the other amps; they're routed
   to each plugin's own port.)

### Wah track

Map **CC 11** (expression) to the wah's sweep and **CC 43** to its on/off, both arriving on `Wah-In`.

### OSC control surface

REAPER → **Preferences → Control/OSC/web → add OSC**:
- Mode: *Configure device IP + local port*
- **Local listen port `8000`**, **Local IP =** your PC's LAN IP (the dropdown only offers
  detected interfaces — match it in `config.py`'s `REAPER_OSC_HOST`)
- Pattern config: **Default**
- ☑ **Allow binding messages to REAPER actions and FX learn** — required for FX bypass.

### Click track

Put a click/metronome source on track 1 (e.g. a looped click item or a click generator synced
to project tempo). The service enables/disables it by **muting** that track — it does **not**
touch the REAPER metronome.

### Looper (Super8)

1. Add the JSFX **`loopsamplers/super8`** to the **Looper** track (track 2).
2. Set the Looper track's **MIDI input → `Looper-In`**, **record-arm + Monitor Input** (same as
   the amps) so the trigger notes reach Super8.
3. **Route audio in:** on the **Guitar rig** folder, add a **send → Looper track**, so Super8
   records your processed (wet) tone. Looper output → master.
4. **Notes** (cell 1): Super8's defaults already match — **rec = note 36, play = note 37**. To
   enable REVERSE (S3) and CLEAR (S4), assign two more on the Super8 GUI (ctrl+right-click the
   box, then tap the function on the tablet so Super8 grabs it): **reverse → 60**, **kill → 61**.

---

## Configure `config.py`

Everything tweakable lives at the top of [`config.py`](config.py):

- **`FOOTCTRL_MIDI_IN`** — the footswitch input (default `LoopBe Internal MIDI`).
- **`PLUGINS`** — the registry: per amp its `label`, `midi_out` (loopMIDI port), `track`
  (REAPER track #), `preset_dir`, and stomp `blocks`. Add an amp = add a row (+ its loopMIDI
  port + REAPER track).
- **`CLICK_TRACK` / `LOOPER_TRACK`** — those track numbers.
- **`REAPER_OSC_HOST` / `REAPER_OSC_PORT`** — match REAPER's OSC surface.
- CC map (`CC_PATCH`, `CC_TUNER/STOMP/LOOP/WAH`, `STOMP_SLOT_CC`, `WAH_TOGGLE_CC`,
  `EXPRESSION_CC`), crossfade (`UNITY_VOL`), and looper notes (`LOOPER_NOTES`).

Confirm device names with:

```powershell
python -c "import mido; print('IN ', mido.get_input_names()); print('OUT', mido.get_output_names())"
```

> ⚠️ **Track numbers** are the one thing that breaks when you add/reorder REAPER tracks or wrap
> them in a folder — they shift, and OSC addresses by absolute number. Update `PLUGINS[...]['track']`,
> `CLICK_TRACK`, `LOOPER_TRACK` to match, then restart the service.

---

## Run it

Double-click **`start-rig.bat`** (or run `start-rig.ps1`). It starts the backend, opens the
**tuner agent** on the PC, opens the board, and prints the URLs:

- **Board (tablet):** `http://<pc-lan-ip>:8765/`
- **Config (PC):** `http://<pc-lan-ip>:8765/config`
- **Tuner agent (PC only):** `http://localhost:8765/tuner-agent` — leave the tab open, allow mic

Then boot REAPER (load the rig project) and connect the Chocolate Plus (BLE → MIDIberry →
LoopBe). Allow inbound on port **8765** when Windows Firewall prompts.

> **Do not run uvicorn with `--reload`** — it stalls on this app's MIDI threads. After any code
> edit, hard-restart (close the backend window, re-run `start-rig.bat`).

---

## Using it

| Switch | Tap | Long-press (hold) |
|--------|-----|-------------------|
| **S1** | Patch 1 | **Tuner** |
| **S2** | Patch 2 | **Stomp Mode** |
| **S3** | Patch 3 | **Loop Mode** |
| **S4** | Patch 4 | **Wah** on/off |

- **Expression pedal** sweeps the wah.
- **Stomp Mode:** S1 = tap tempo, S2/S3/S4 = the amp's three blocks.
- **Loop Mode:** S1 = REC▸DUB▸PLAY, S2 = PLAY/STOP, S3 = REVERSE, S4 = CLEAR.
- **Tablet** mirrors all of it: setup blocks, 4 patch tiles (press-and-hold to drag-reorder),
  header buttons (metronome, LOOP, WAH, STOMP, TUNER), and overlays for each mode.

Full operating manual: **[USAGE.md](USAGE.md)**.

---

## Troubleshooting

| Symptom | Fix |
|---------|-----|
| **Plugin won't switch presets** | Use **VST2**, not VST3 (REAPER drops PC to VST3). Confirm the in-plugin **PC Preset** mappings (0-based) and that the track has MIDI input = its loopMIDI port, **armed + Monitor Input**. |
| **A loopMIDI port shows 0 data** | Windows MIDI service went stale (common after creating a port). Run **`reset-midi.bat`** (admin, USB unplugged), then restart the backend. |
| **MIDI reaches loopMIDI but not the plugin/Super8** | The track must be **record-armed with Monitor Input on**, input set to the loopMIDI port. OSC reaches FX directly; MIDI needs this path. |
| **Wrong amp drops / wrong track bypassed** | Track numbers shifted (folder/reorder). Update `config.py` track numbers and restart. |
| **FX bypass / sync does nothing over OSC** | Enable **"Allow binding messages to REAPER actions and FX learn"** on the OSC device. |
| **Volume too hot / clipping** | OSC volume is a normalized fader position, not gain. `UNITY_VOL = 0.716` ≈ 0 dB here. |
| **Code edits don't take effect** | The backend doesn't auto-reload (no `--reload`). Hard-restart it. |
| **Tuner shows nothing** | The tuner-agent tab must be open on the PC with mic permission. |
| **Tablet UI looks stale** | Hard-refresh (assets are cache-busted with `?v=`). |
| **midisrv restart broke all MIDI** | A connected Chocolate Plus **USB** hijacks the stack — unplug it and stay on the BLE/MIDIberry path. |

More detail and the full backstory: **[PROGRESS.md](PROGRESS.md)**.

---

## Project layout

```
rig/
  main.py        FastAPI app, startup, routes
  state.py       in-memory state + rig.json read/write/validate
  patch.py       patch/setup change, crossfade, tuner/stomp/wah/click/loop orchestration
  midi_io.py     foot CC listener + PC/CC/note senders (loopMIDI)
  osc_out.py     OSC: track volume/mute, FX bypass, FX param, tempo, actions
  presets.py     scan Neural preset folders + multi-format block-state reader
  ws.py          WebSocket manager (thread-safe broadcast)
  config.py      all hardcoded constants (the PLUGINS registry, ports, CCs, tracks)
  rig.json       on-disk data (setups + preset library) — edit via /config
  static/        index.html (board), config.html, tuner-agent.html, css/, js/
  start-rig.*    start the service
  reset-midi.*   restart the Windows MIDI service (the loopMIDI 0-data fix)
  USAGE.md       day-to-day operating manual
  PROGRESS.md    full build log + findings
```

🤖 Built collaboratively with [Claude Code](https://claude.com/claude-code).
