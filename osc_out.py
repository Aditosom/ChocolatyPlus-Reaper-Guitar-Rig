"""OSC out to REAPER for track volume crossfades (spec §4.5).

REAPER's built-in OSC accepts track volume on the address pattern:
    /track/N/volume   <float 0.0-1.0>     (linear: 0.0 = silence, 1.0 = unity)

If your REAPER OSC pattern file differs, change ADDR_TEMPLATE below or the
pattern config (spec §10.6).
"""

import threading
import time

from pythonosc import udp_client

import config

ADDR_TEMPLATE = "/track/{n}/volume"

_client = None


def init():
    global _client
    _client = udp_client.SimpleUDPClient(config.REAPER_OSC_HOST, config.REAPER_OSC_PORT)
    print(f"[osc] sending to {config.REAPER_OSC_HOST}:{config.REAPER_OSC_PORT}")


def set_track_volume(track_n, value):
    """Send a single linear track volume (0.0-1.0) to REAPER."""
    if _client is None:
        return
    value = max(0.0, min(1.0, float(value)))
    _client.send_message(ADDR_TEMPLATE.format(n=track_n), value)


def set_track_mute(track_n, muted):
    """Mute/unmute a track (REAPER default OSC: /track/N/mute, 1.0 = muted,
    0.0 = unmuted). Used to enable/disable the click track."""
    if _client is None:
        return
    _client.send_message(f"/track/{track_n}/mute", 1.0 if muted else 0.0)


def set_fx_active(track_n, active, fx=1):
    """Enable or bypass one FX on a track (REAPER default OSC pattern:
    /track/N/fx/M/bypass, FX numbers 1-based). The value is the *enabled* state:
    1.0 = FX active/processing, 0.0 = bypassed. Used to stop DSP on amp tracks a
    bank doesn't use — muting a track does NOT stop its FX from processing."""
    if _client is None:
        return
    _client.send_message(f"/track/{track_n}/fx/{fx}/bypass", 1.0 if active else 0.0)


def set_fx_param(track_n, fx, param, value):
    """Set a normalized (0..1) FX parameter (REAPER OSC fxparam). Used to flip the
    Super8 looper's sync slider."""
    if _client is None:
        return
    value = max(0.0, min(1.0, float(value)))
    _client.send_message(f"/track/{track_n}/fx/{fx}/fxparam/{param}/value", value)


def select_track_exclusive(track_n):
    """Select only this track (deselect others) so a subsequent action targets it."""
    if _client is None:
        return
    _client.send_message("/action", 40297.0)            # Unselect all tracks
    _client.send_message(f"/track/{track_n}/select", 1.0)


def fire_action(command_id):
    """Trigger a REAPER action by numeric command id over OSC."""
    if _client is None or not command_id:
        return
    _client.send_message("/action", float(command_id))


def set_tempo(bpm):
    """Set REAPER's host tempo (BPM) over OSC — used by Stomp Mode tap-tempo.
    REAPER's default OSC pattern accepts /tempo/raw as a float BPM."""
    if _client is None:
        return
    _client.send_message("/tempo/raw", float(bpm))
    print(f"[osc] tempo -> {bpm:.1f} BPM")


def set_initial_volumes(active_track, other_tracks):
    """Hard-set the active plugin's track to unity and every other plugin track
    to silence (no ramp). Used on startup (spec §4.7). other_tracks is an
    iterable so this scales to any number of plugins."""
    set_track_volume(active_track, config.UNITY_VOL)
    for t in other_tracks:
        set_track_volume(t, 0.0)


def _crossfade_worker(track_up, tracks_down):
    steps = max(1, config.CROSSFADE_STEPS)
    dt = (config.CROSSFADE_MS / 1000.0) / steps
    unity = config.UNITY_VOL
    for i in range(1, steps + 1):
        frac = i / steps
        set_track_volume(track_up, frac * unity)
        for t in tracks_down:
            set_track_volume(t, (1.0 - frac) * unity)
        if i < steps:
            time.sleep(dt)
    # Land on exact endpoints: active = unity (0 dB), all others = silence.
    set_track_volume(track_up, unity)
    for t in tracks_down:
        set_track_volume(t, 0.0)


def crossfade(track_up, tracks_down):
    """Linear-ramp track_up to unity and every track in tracks_down to silence
    over CROSSFADE_MS. Runs on a background thread so the patch-change call
    doesn't block (spec §4.5). tracks_down is a list so a crossfade can pull
    several inactive plugin tracks down at once."""
    t = threading.Thread(
        target=_crossfade_worker, args=(track_up, tracks_down), daemon=True
    )
    t.start()
    return t
