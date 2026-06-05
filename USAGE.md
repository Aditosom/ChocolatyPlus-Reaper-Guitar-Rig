# Neural Rig — How to use it

A guitar pedalboard appliance: play through 4 Neural DSP amps in REAPER and switch
patches from the **M-Vave Chocolate Plus** footswitch and/or the **tablet** UI.
Amps: **Petrucci · Mayer · Plini · Fortin NTS**.

For first-time install / wiring details see [README.md](README.md). This doc is the
day-to-day operating manual.

---

## Daily startup (in order)

1. **Start the rig** — double-click **`start-rig.bat`** (or run `start-rig.ps1`).
   It launches the backend in its own window, opens the **tuner agent** on the PC,
   opens the board, and prints the tablet/config URLs.
   - **Leave the tuner-agent browser tab open** and click **Allow** when it asks for
     the microphone. That tab is what feeds the on-screen tuner (it listens to the
     guitar on the PC). Closing it = no tuner.
2. **Boot REAPER** and load the rig project (the one with the 4 amp tracks + Wah +
   Guitar, OSC surface on port 8000).
3. **Connect the Chocolate Plus** — pair over BLE, route it through **MIDIberry**
   into **LoopBe Internal MIDI** (your usual step).
4. **Tablet** — on the same Wi-Fi, open the **Board URL** printed by the script
   (`http://<pc-ip>:8765/`).

You're live.

---

## The footswitch

| Switch | Tap | Long-press (hold) |
|--------|-----|-------------------|
| **S1** | Patch 1 | **Tuner** (mutes all, shows tuner) |
| **S2** | Patch 2 | **Stomp Mode** |
| **S3** | Patch 3 | **Loop Mode** |
| **S4** | Patch 4 | **Expression** on/off |

- **Expression pedal** drives the active effect — either the **wah** or the **Whacky** whammy.
- **Which effect (wah ↔ whacky):** chosen per patch. Defaults: Petrucci/Plini/Fortin →
  **whacky**, Mayer → **wah**. Switch it live with the header **EXPR** button, or set the
  default per patch on the **/config** page (the per-patch EXPR button; `•` = plugin default).
- **On/off:** each patch loads with the effect **off** unless its **ON** flag is set on
  **/config**. **Long-press S4** (or tap the EXPR hold-cell) toggles it live — but switching
  patches resets it to that patch's flag. (Independent of which effect is selected.)
- **Tuner:** hold S1 (or tap the board's TUNER button). Short-tap **any** switch to exit.
- **Stomp Mode:** hold S2. Then **S1 = tap tempo**, and **S2/S3/S4 toggle the amp's
  three blocks**. Labels are per amp:
  - Petrucci / Mayer / Plini → **DRIVE · DELAY · REVERB**
  - Fortin → **ZUUL (gate) · HEXDRIVE (drive) · GRIND (boost)**
  - Hold S2 again (or tap the overlay) to exit. The block LEDs reflect each patch's
    real saved pedal states.
- **Loop Mode (Super8):** hold S3. Then **S1 = REC ▸ DUB ▸ PLAY**, **S2 = PLAY/STOP**,
  **S3 = REVERSE**, **S4 = CLEAR**. The status ring is red (recording) / amber (overdub) /
  green (playing). Toggle **FREE ⟷ SYNC** in the overlay.
  - **SYNC mode** locks loops to the project tempo and adds a **3-beat count-in** (with the
    click) before a record/overdub — a 3‑2‑1 shows on the ring, then it records. Playback never
    counts in. (FREE mode records immediately, first loop sets the length.) Hold S3 again to
    exit — the loop keeps playing while you switch patches/banks.

---

## The tablet (board)

- **Setup blocks** across the top = your song banks. Tap to switch bank.
- **4 patch tiles** = the patches in the current bank. Tap to select.
  **Press-and-hold a tile and drag** to reorder patches (saved live).
- **Hold-row** under the tiles shows what a long-press of each switch does
  (S1 Tuner / S2 Stomp / S4 Wah + state).
- Header buttons **TUNER / STOMP / WAH** mirror the foot holds.
- **Click bar** (under the hold-row): **CLICK** toggles the click track on/off (mutes/unmutes
  the click *track* — not the REAPER metronome). The **BPM** readout is the project tempo;
  **TAP** sets it by tapping in time, **– / +** nudge it by 1. Tablet-only; starts **off**.
- Connection dot: green = connected, red = backend unreachable.

## Config page (`/config`, on the PC)

Build everything without touching files:
- Author presets inside each Neural plugin, then in **/config** pick them by name to
  fill your **library** (preset → PC#), and build **setups** (4 patches each).
- Each patch has a **WAH** toggle — turn it ON to auto-engage the wah when that patch
  loads. (Wah otherwise resets **off** on every patch change.)
- Reorder patches/setups; rename; Save.

---

## CPU: per-bank amp bypass

Only the amps a bank actually uses are processed — the rest are **FX-bypassed** in
REAPER on each bank change (a muted track still burns CPU; bypass doesn't). So a
2-amp bank runs ~2 amps instead of 4. Nothing to do; it's automatic. Toggle off in
`config.py` with `BYPASS_UNUSED_AMPS = False` if ever needed.

---

## When something's wrong

**A loopMIDI port shows 0 data / a plugin won't switch presets**
→ Windows MIDI service went stale (common after adding a loopMIDI port). Run
**`reset-midi.bat`** (prompts for admin). Unplug the Chocolate Plus USB first.
Then **restart the rig** (`start-rig.bat`) so it reopens the MIDI ports.

**Code changes don't seem to take effect**
→ The backend does **not** auto-reload (reload stalls on the MIDI threads). After any
edit, close the backend window and run **`start-rig.bat`** again.

**Restart just the backend**
→ Close its console window, then `start-rig.bat`. (If the port seems stuck, kill the
`python.exe` running `uvicorn main:app`.)

**Tuner shows nothing**
→ The tuner-agent tab on the PC must be open and have mic permission. Re-open
`http://localhost:8765/tuner-agent` and click Allow. ASIO can block capture if REAPER
holds the interface exclusively — the agent uses the PC's default mic input.

**Tablet UI looks stale after an update**
→ Hard-refresh the browser (the page assets are cache-busted with `?v=`).

**Foot stomps not seen**
→ Confirm MIDIberry is forwarding (BLE in → LoopBe out, both selected). The backend
window prints every incoming MIDI message (`[midi] <- ...`).

---

## URLs

| Page | URL |
|------|-----|
| Board (tablet/perf) | `http://<pc-ip>:8765/` |
| Config (PC) | `http://<pc-ip>:8765/config` |
| Tuner agent (PC only) | `http://localhost:8765/tuner-agent` |

`<pc-ip>` is printed by `start-rig.bat`.
