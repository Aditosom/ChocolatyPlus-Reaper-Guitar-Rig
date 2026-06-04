"""MIDI I/O (spec §4.3, §4.4).

Input:  listen to the Chocolate Plus footswitch, translate CC -> patch change.
Output: two open ports (one per loopMIDI virtual port) to send Program Change
        into REAPER, where each track routes that port into its plugin's FX.

All ports are opened lazily / best-effort: a missing device logs a warning but
does not crash the service, so the web UI still comes up for development on a
machine without the hardware attached.
"""

import re
import threading

import mido

import config


def _strip_index(name):
    """Strip rtmidi's trailing positional index (' 4') from a port name."""
    return re.sub(r"\s+\d+$", "", name).strip()


def _resolve_port(want, available):
    """Resolve a configured port name against the actually-available ports.

    rtmidi appends a positional index to port names (e.g. 'Petrucci-In 4') that
    shifts as devices come and go, so we match by base name rather than exact
    string. Returns the real available name to pass to mido.open_*, or None.
    Order: exact match -> base-name equality -> case-insensitive substring."""
    if want in available:
        return want
    want_base = _strip_index(want).lower()
    for name in available:
        if _strip_index(name).lower() == want_base:
            return name
    for name in available:
        if want_base in name.lower():
            return name
    return None

_input_port = None
_outputs = {}          # plugin name -> mido output port
_listener_started = False
_footswitch_cb = None
_expression_cb = None


def set_footswitch_callback(cb):
    """cb(control) is called for every footswitch CC (20-27). The handler
    (patch.footswitch) does all the mode-aware dispatch."""
    global _footswitch_cb
    _footswitch_cb = cb


def set_expression_callback(cb):
    """cb(value) is called for every expression-pedal CC (continuous 0-127)."""
    global _expression_cb
    _expression_cb = cb


# --- Output: PC sender -----------------------------------------------------

def _open_outputs():
    """Open one output handle per loopMIDI port. Best-effort per port."""
    targets = {p: cfg["midi_out"] for p, cfg in config.PLUGINS.items()}
    targets["wah"] = config.WAH_MIDI_OUT
    targets["looper"] = config.LOOPER_MIDI_OUT
    available = mido.get_output_names()
    for plugin, port_name in targets.items():
        if plugin in _outputs:
            continue
        resolved = _resolve_port(port_name, available)
        if resolved is None:
            print(f"[midi] WARN no output matching '{port_name}' for {plugin}")
            print(f"[midi]      available outputs: {available}")
            continue
        try:
            _outputs[plugin] = mido.open_output(resolved)
            print(f"[midi] opened output '{resolved}' for {plugin} "
                  f"(wanted '{port_name}')")
        except (IOError, OSError) as e:
            print(f"[midi] WARN could not open output '{resolved}' for "
                  f"{plugin}: {e}")


def send_pc(plugin, pc_number):
    """Send a Program Change to the given plugin's loopMIDI port.

    pc_number is 0-indexed to match the Neural DSP plugin's MIDI Mappings
    "PC #n" labels AND the MIDI wire value directly: PC #0 == wire program 0.
    No offset math — what you set in the plugin is what we store and send."""
    port = _outputs.get(plugin)
    if port is None:
        print(f"[midi] WARN no output open for {plugin}; dropping PC #{pc_number}")
        return
    program = max(0, min(127, int(pc_number)))
    port.send(mido.Message("program_change", program=program, channel=0))
    print(f"[midi] -> {plugin}: PC #{program}")


def send_note(target, note, velocity=127):
    """Send a momentary note (on then off) to a target's loopMIDI port. Used to
    trigger Super8 looper functions (note1/note2/note4) on the looper track."""
    port = _outputs.get(target)
    if port is None:
        print(f"[midi] WARN no output for {target}; dropping note {note}")
        return
    note = max(0, min(127, int(note)))
    port.send(mido.Message("note_on", channel=0, note=note, velocity=velocity))
    port.send(mido.Message("note_off", channel=0, note=note, velocity=0))
    print(f"[midi] -> {target}: note {note}")


def send_cc(plugin, control, value, quiet=False):
    """Send a Control Change to a plugin's loopMIDI port. Stomp block toggles use
    127/0; the expression pedal forwards continuous values (quiet=True so the
    sweep doesn't flood the log)."""
    port = _outputs.get(plugin)
    if port is None:
        if not quiet:
            print(f"[midi] WARN no output for {plugin}; dropping CC {control}={value}")
        return
    port.send(mido.Message("control_change", channel=0, control=control, value=value))
    if not quiet:
        print(f"[midi] -> {plugin}: CC {control}={value}")


# --- Input: footswitch listener --------------------------------------------

def _on_message(msg):
    """mido callback for every incoming MIDI message from the foot controller."""
    if msg.type != "control_change":
        return
    if config.FOOTCTRL_CHANNEL is not None and msg.channel != config.FOOTCTRL_CHANNEL:
        return

    # Expression pedal: continuous sweep (value matters, incl. 0). Forward it and
    # don't log every step (it would flood).
    if msg.control == config.EXPRESSION_CC:
        if _expression_cb is not None:
            try:
                _expression_cb(msg.value)
            except Exception as e:
                print(f"[midi] ERROR in expression: {e}")
        return

    print(f"[midi] <- {msg}")

    # Chocolate Plus single-tap typically sends value 127 each tap, but it
    # could be a 127/0 toggle. Treat any non-zero value as a trigger, ignore 0
    # so a toggle's release doesn't fire a second change (spec §4.3, §10.1).
    if msg.value == 0:
        return

    # Hand every footswitch CC (taps 20-23, holds 24-27) to the mode-aware
    # dispatcher in patch.py.
    if msg.control in config.FOOTCTRL_CCS and _footswitch_cb is not None:
        try:
            _footswitch_cb(msg.control)
        except Exception as e:   # never let a handler error kill the listener
            print(f"[midi] ERROR in footswitch({msg.control}): {e}")


def start_listener():
    """Open the foot controller input and dispatch CCs to the footswitch
    callback. Best-effort: a missing device logs and returns without raising."""
    global _input_port, _listener_started
    if _listener_started:
        return
    available = mido.get_input_names()
    resolved = _resolve_port(config.FOOTCTRL_MIDI_IN, available)
    if resolved is None:
        print(f"[midi] WARN no input matching '{config.FOOTCTRL_MIDI_IN}'")
        print(f"[midi]      available inputs: {available}")
        return
    try:
        # callback= runs _on_message on mido's own background thread.
        _input_port = mido.open_input(resolved, callback=_on_message)
        _listener_started = True
        print(f"[midi] listening on input '{resolved}' "
              f"(wanted '{config.FOOTCTRL_MIDI_IN}')")
    except (IOError, OSError) as e:
        print(f"[midi] WARN could not open input '{resolved}': {e}")


# --- Lifecycle -------------------------------------------------------------

def init():
    """Open output ports. Call once on startup."""
    _open_outputs()


def close():
    """Close all open ports."""
    global _input_port, _listener_started
    if _input_port is not None:
        _input_port.close()
        _input_port = None
    _listener_started = False
    for port in _outputs.values():
        port.close()
    _outputs.clear()
