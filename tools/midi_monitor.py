"""Standalone MIDI monitor for Phase B bring-up (spec §8 Phase B, §10.1-2).

Usage (from the rig/ dir, with the venv active):

  # 1. List all input ports (find the Chocolate Plus name):
  python tools/midi_monitor.py --list

  # 2. Monitor EVERY input at once (best for discovery — just stomp and watch):
  python tools/midi_monitor.py

  # 3. Monitor only ports whose name contains a substring (case-insensitive):
  python tools/midi_monitor.py "chocolate"

Prints every incoming message with type / channel / control / value so you can
confirm what each footswitch actually sends. Ctrl+C to quit.
"""

import sys
import time

import mido


def list_inputs():
    names = mido.get_input_names()
    if not names:
        print("No MIDI input ports found.")
        return names
    print("MIDI input ports:")
    for i, n in enumerate(names):
        print(f"  [{i}] {n}")
    return names


def main():
    args = [a for a in sys.argv[1:]]
    if "--list" in args:
        list_inputs()
        return

    names = list_inputs()
    if not names:
        print("\nNothing to monitor. Pair/connect the foot controller first.")
        return

    substr = next((a for a in args if not a.startswith("--")), None)
    if substr:
        targets = [n for n in names if substr.lower() in n.lower()]
        if not targets:
            print(f"\nNo input matched '{substr}'. Names above.")
            return
    else:
        targets = names

    print(f"\nMonitoring {len(targets)} port(s): {targets}")
    print("Stomp each switch. Ctrl+C to stop.\n")

    ports = []
    for n in targets:
        try:
            ports.append(mido.open_input(n))
        except (IOError, OSError) as e:
            print(f"  WARN could not open '{n}': {e}")

    try:
        while True:
            for p in ports:
                for msg in p.iter_pending():
                    detail = ""
                    if msg.type == "control_change":
                        detail = f"  -> CC {msg.control} = {msg.value} (ch {msg.channel + 1})"
                    elif msg.type == "program_change":
                        detail = f"  -> PC {msg.program} (ch {msg.channel + 1})"
                    print(f"[{p.name}] {msg}{detail}")
            time.sleep(0.005)
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        for p in ports:
            p.close()


if __name__ == "__main__":
    main()
