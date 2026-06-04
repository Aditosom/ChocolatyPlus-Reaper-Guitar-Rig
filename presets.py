"""Scan Neural DSP plugin preset folders for the config builder.

Neural DSP stores each preset as an .xml file under
    C:\\ProgramData\\Neural DSP\\Archetype <X>\\{User,Factory,Artists,...}\\*.xml
with the filename being the preset name. We return the names (with their
top-level category) so the builder UI can offer them in a dropdown.

The PC# binding is NOT in these files (it's set in the plugin's MIDI Mappings),
so the user mirrors preset->PC# into our library; this module only supplies names.
"""

import glob
import os
import re
import struct

import config


def scan_presets(plugin):
    """Return a list of {name, category} for a plugin, de-duped by name and
    sorted User-first then alphabetical. Empty list if the folder is missing."""
    base = config.NEURAL_PRESET_DIRS.get(plugin)
    if not base or not os.path.isdir(base):
        return []

    found = []
    for path in glob.glob(os.path.join(base, "**", "*.xml"), recursive=True):
        name = os.path.splitext(os.path.basename(path))[0]
        if name.lower() == "default":
            continue
        rel = os.path.relpath(path, base)
        parts = rel.split(os.sep)
        category = parts[0] if len(parts) > 1 else "Root"
        found.append({"name": name, "category": category})

    # De-dupe by name, preferring a User-folder entry; User first then A-Z.
    found.sort(key=lambda d: (d["category"].lower() != "user", d["name"].lower()))
    seen = set()
    uniq = []
    for p in found:
        if p["name"] in seen:
            continue
        seen.add(p["name"])
        uniq.append(p)
    return uniq


def _find_preset_file(plugin, name):
    base = config.NEURAL_PRESET_DIRS.get(plugin)
    if not base or not os.path.isdir(base):
        return None
    matches = glob.glob(os.path.join(base, "**", name + ".xml"), recursive=True)
    if not matches:
        return None
    # A name can exist in several folders (User / Artists / Factory). Prefer the
    # User copy — that's what the mapping references.
    user = [m for m in matches if (os.sep + "User" + os.sep) in m]
    return user[0] if user else matches[0]


# A preset param stored as an 8-byte little-endian double, e.g. Fortin's
# "<id ..>\x05<name>\x00value\x00\x01\x09\x04<8 bytes>". Captured per field below.
_DOUBLE_TAIL = rb"\x00value\x00\x01\x09\x04(.{8})"


def _field_on(data, field):
    """Read one block field from raw preset bytes and return True/False.

    Neural presets use several encodings, so we try each in turn:
      1. Text XML attribute: 'field="0.000..."' or 'field="true"' (Fortin
         factory/Artists presets — a quoted float where ~1.0 = engaged).
      2. Binary boolean: 'field<ctrl bytes>true|false' (X-series amps).
      3. Binary double param: 'field\\x00value\\x00\\x01\\x09\\x04<8 bytes>'
         (Fortin User-saved presets — engaged reads ~1.0 despite '_bypass').
    Missing field -> False.
    """
    fb = field.encode("latin-1")
    # 1) text XML attribute, value in quotes (float or true/false).
    m = re.search(re.escape(fb) + rb'\s*=\s*"([^"]*)"', data)
    if m:
        v = m.group(1).strip().lower()
        if v in (b"true", b"false"):
            return v == b"true"
        try:
            return float(v) >= 0.5
        except ValueError:
            return False
    # 2) binary boolean form.
    m = re.search(re.escape(fb) + rb"[\x00-\x20]+(true|false)", data)
    if m:
        return m.group(1) == b"true"
    # 3) binary double param form. Anchor on the field name to avoid matching a
    #    same-named knob elsewhere.
    m = re.search(re.escape(fb) + _DOUBLE_TAIL, data, re.S)
    if m:
        try:
            return struct.unpack("<d", m.group(1))[0] >= 0.5
        except struct.error:
            return False
    return False


def read_block_states(plugin, preset_name):
    """Parse a preset .xml and return {field_name: on/off bool} for every block
    field defined for this plugin. Reads bytes (the files are binary-ish with NUL
    separators). Missing file/fields -> all False."""
    blocks = config.PLUGIN_BLOCKS.get(plugin, [])
    out = {b["field"]: False for b in blocks}
    path = _find_preset_file(plugin, preset_name)
    if not path or not blocks:
        return out
    try:
        data = open(path, "rb").read()
    except OSError:
        return out
    for b in blocks:
        out[b["field"]] = _field_on(data, b["field"])
    return out
