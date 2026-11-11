"""Josephson junction configuration: JSON files and per-column width sweeps.

Parameters file (dict). Every entry names a PCell of the technology library
and stores that PCell's parameters as a full snapshot -- entries are not
merged with each other::

    {"default_parameters": ENTRY,            # junctions without qubit_number
     "qubit_parameters": {"q0": ENTRY},      # by positioning-entry "qubit_number"
     "junction_overrides": {"1": ENTRY}}     # by "josephson_junction_number"

    ENTRY = {"pcell": "Manhattan",           # PCell name in the kcq library
             "parameters": {...},            # PCell parameters (missing -> PCell default)
             "rotation": 180.0,              # instance rotation, degrees (optional)
             "mirror_y": true,               # instance mirror, before rotation (optional)
             "description": "...",           # informational (optional)
             "target_resistance_ohm": ...}   # see TARGET_KEYS (optional)

A junction uses junction_overrides[number] if present, else
qubit_parameters[qubit_number] (an unknown qubit_number is an error), else
default_parameters. Layer parameters are written "layer/datatype".
Entries are written from a placed PCell by the Save Junction Parameters
macro (kcq.assembly.junctions.instance_entry + save_entry).

Positioning file (list)::

    [{"josephson_junction_number": 1, "qubit_number": "q0",
      "type": "real_qubit", "position": {"x": -4000.0, "y": 1000.0}}, ...]
"""

import json
import re
from pathlib import Path

from kcq.utils.errors import KcqConfigError

DEFAULT_SECTION = "default_parameters"
QUBIT_SECTION = "qubit_parameters"
OVERRIDE_SECTION = "junction_overrides"
TARGET_KEYS = ("target_resistance_ohm", "target_critical_current_nA", "target_frequency_ghz")
_INSTANCE_KEYS = ("pcell", "parameters", "rotation", "mirror_y")  # replaced by save_entry

MIN_JUNCTION_WIDTH_UM = 0.010

_PAIR_SEPARATORS = re.compile(r"[x,\s]+")


# --------------------------------------------------------------------------
# Small string parsers (sample size, matrix, die gap)
# --------------------------------------------------------------------------

def _parse_pair(s: str, cast):
    """Parse 'N', 'AxB', 'A,B' or 'A B' into a (first, second) tuple (N is duplicated)."""
    parts = [p for p in _PAIR_SEPARATORS.split(s.lower().strip()) if p]
    if len(parts) == 1:
        parts *= 2
    if len(parts) != 2:
        return None
    try:
        return cast(parts[0]), cast(parts[1])
    except ValueError:
        return None


def parse_size_str(s: str):
    """'45', '45x45', '45 45', '45mm' -> positive (width_mm, height_mm), else None."""
    parsed = _parse_pair(s.lower().replace("mm", ""), float)
    return parsed if parsed and parsed[0] > 0 and parsed[1] > 0 else None


def parse_matrix_str(s: str):
    """'3', '3x3', '2x4' -> positive (rows, cols), else None."""
    parsed = _parse_pair(s, int)
    return parsed if parsed and parsed[0] > 0 and parsed[1] > 0 else None


def parse_gap_str(s: str):
    """'400', '400um', '400x300' -> non-negative (gap_x_um, gap_y_um), else None."""
    parsed = _parse_pair(s.lower().replace("um", ""), float)
    return parsed if parsed and parsed[0] >= 0 and parsed[1] >= 0 else None


# --------------------------------------------------------------------------
# JSON files
# --------------------------------------------------------------------------

def _read_json(path, what: str):
    target = Path(path)
    if not target.is_file():
        raise KcqConfigError(f"{what} file '{target}' not found.")
    try:
        return json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise KcqConfigError(f"{what} file '{target}' is not valid JSON: {exc}") from exc


def _check_entry(entry, where: str, path) -> None:
    if not isinstance(entry, dict):
        raise KcqConfigError(f"Junction parameters file '{path}': {where} must be a JSON object.")
    if not isinstance(entry.get("pcell"), str) or not entry["pcell"].strip():
        raise KcqConfigError(
            f"Junction parameters file '{path}': {where} has no 'pcell' (the name of a PCell of the "
            "technology library). The former format (junction_type, width_t as an extra width) is "
            "no longer read: save each entry from a placed PCell with Save Junction Parameters, "
            "or see doc/examples/junction_parameters_example.json.")
    if not isinstance(entry.get("parameters", {}), dict):
        raise KcqConfigError(f"Junction parameters file '{path}': {where}: 'parameters' must be an object.")
    try:
        float(entry.get("rotation", 0.0))
    except (TypeError, ValueError) as exc:
        raise KcqConfigError(f"Junction parameters file '{path}': {where}: invalid rotation.") from exc


def validate_junction_config(data, path="<parameters>") -> dict:
    """Checks the structure of a parameters dict (see module docstring)."""
    if not isinstance(data, dict):
        raise KcqConfigError(f"Junction parameters file '{path}' must contain a JSON object.")
    if data.get(DEFAULT_SECTION) is not None:
        _check_entry(data[DEFAULT_SECTION], DEFAULT_SECTION, path)
    for section in (QUBIT_SECTION, OVERRIDE_SECTION):
        entries = data.get(section, {})
        if not isinstance(entries, dict):
            raise KcqConfigError(f"Junction parameters file '{path}': {section} must be an object.")
        for key, entry in entries.items():
            _check_entry(entry, f"{section}['{key}']", path)
    return data


def load_junction_config(path) -> dict:
    """Loads and checks a junction parameters JSON file (see module docstring)."""
    return validate_junction_config(_read_json(path, "Junction parameters"), path)


def load_qubit_positions(path) -> list:
    """Loads a junction positioning JSON file (see module docstring)."""
    data = _read_json(path, "Junction positioning")
    if not isinstance(data, list):
        raise KcqConfigError(f"Positioning file '{path}' must contain a JSON list of junction entries.")
    for i, entry in enumerate(data):
        if not isinstance(entry, dict) or not isinstance(entry.get("position", {}), dict):
            raise KcqConfigError(f"Positioning file '{path}': entry {i} is malformed.")
    return data


def entry_position(entry: dict):
    """(x, y) in um of a positioning-file entry (missing coordinates are 0)."""
    pos = entry.get("position", {})
    return float(pos.get("x", 0.0)), float(pos.get("y", 0.0))


def resolve_entry(config: dict, qubit_number=None, junction_number=None) -> dict:
    """The parameters entry of one junction: junction_overrides[number], else
    qubit_parameters[qubit_number], else default_parameters."""
    if junction_number is not None:
        override = config.get(OVERRIDE_SECTION, {}).get(str(junction_number))
        if override is not None:
            return override
    if qubit_number not in (None, ""):
        entry = config.get(QUBIT_SECTION, {}).get(str(qubit_number))
        if entry is None:
            raise KcqConfigError(f"Junction {junction_number}: qubit_number '{qubit_number}' is not in "
                                 f"the parameters file's {QUBIT_SECTION}.")
        return entry
    entry = config.get(DEFAULT_SECTION)
    if entry is None:
        raise KcqConfigError(f"Junction {junction_number} has no qubit_number and the parameters file "
                             f"has no {DEFAULT_SECTION}.")
    return entry


def junction_targets(config: dict, qubit_number=None, junction_number=None) -> dict:
    """Design targets of one junction ({key: value or None} for TARGET_KEYS),
    from its resolved entry."""
    entry = resolve_entry(config, qubit_number, junction_number)
    return {k: entry.get(k) for k in TARGET_KEYS}


def new_junction_config() -> dict:
    """An empty parameters file."""
    return {
        "metadata": {
            "description": "Junction parameters: one kcq PCell and its parameters per entry "
                           "(see kcq.assembly.junction_config).",
            "units": {"dimensions": "um", "angles": "degrees", "resistance": "ohm",
                      "critical_current": "nA", "frequency": "GHz"},
        },
        DEFAULT_SECTION: None,
        QUBIT_SECTION: {},
        OVERRIDE_SECTION: {},
    }


def find_entry(config: dict, section: str, key=None):
    """The entry stored at default_parameters or section[key], else None."""
    if section == DEFAULT_SECTION:
        return config.get(DEFAULT_SECTION)
    if section in (QUBIT_SECTION, OVERRIDE_SECTION):
        return config.get(section, {}).get(str(key))
    raise KcqConfigError(f"Unknown parameters section '{section}'.")


def clean_number(value):
    """`value` without binary float noise (0.17500000000000002 -> 0.175):
    floats are rounded to 12 significant digits, dicts and lists are cleaned
    recursively, anything else is returned unchanged."""
    if isinstance(value, float):
        return float(f"{value:.12g}")
    if isinstance(value, dict):
        return {k: clean_number(v) for k, v in value.items()}
    if isinstance(value, list):
        return [clean_number(v) for v in value]
    return value


def save_entry(path, section: str, key, entry: dict) -> bool:
    """Writes `entry` (pcell, parameters, rotation, mirror_y) into the
    parameters file at `path` (created if missing), as default_parameters or
    as section[key]. The description and target_* values of an entry already
    there are kept; float noise is removed (clean_number). Returns True if
    an entry was replaced."""
    target = Path(path)
    data = load_junction_config(target) if target.is_file() else new_junction_config()
    old = find_entry(data, section, key)

    kept = {k: v for k, v in (old or {}).items() if k not in _INSTANCE_KEYS}
    new = {k: kept.pop(k) for k in ("description",) if k in kept}
    new.update({k: clean_number(entry[k]) for k in _INSTANCE_KEYS if k in entry})
    new.update(kept)

    if section == DEFAULT_SECTION:
        data[DEFAULT_SECTION] = new
    else:
        data.setdefault(section, {})[str(key)] = new
    try:
        target.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        raise KcqConfigError(f"Cannot write '{target}': {exc}") from exc
    return old is not None


# --------------------------------------------------------------------------
# Column variation
# --------------------------------------------------------------------------

def _parse_length_um(token: str) -> float:
    if token.endswith("nm"):
        return float(token[:-2]) / 1000.0
    if token.endswith("um"):
        return float(token[:-2])
    return float(token)


def parse_column_variation(val: str, num_cols: int = 3):
    """Parses a column-variation choice into a dict, or None if unparsable.

    Presets: '1'/'' (+25nm step), '2' (centered +/-25nm), '3' (+10nm step),
    '4' (+10% step), '5'/'none' (uniform). Free forms: '20nm', '0.025' (um),
    '10%', or a comma/space separated list of per-column deltas
    ('0, 25nm, 50nm')."""
    s = str(val).strip().lower()
    if s in ("", "1", "default"):
        return {"type": "step", "delta_um": 0.025, "nominal": 1,
                "desc": "+25nm (+0.025um) step per column"}
    if s == "2":
        return {"type": "centered_step", "delta_um": 0.025,
                "desc": f"Centered +/-25nm step per column (across {num_cols} cols)"}
    if s == "3":
        return {"type": "step", "delta_um": 0.010, "nominal": 1,
                "desc": "+10nm (+0.010um) step per column"}
    if s == "4":
        return {"type": "percent_step", "percent": 10.0,
                "desc": "+10% scaling step per column"}
    if s in ("5", "none", "0", "0nm", "0um", "uniform"):
        return {"type": "none", "desc": "No variation (uniform size across all columns)"}

    parts = [p for p in s.replace(",", " ").split() if p]
    if len(parts) > 1:
        try:
            deltas = [_parse_length_um(p) for p in parts]
        except ValueError:
            return None
        return {"type": "explicit", "deltas": deltas,
                "desc": "Explicit per-column deltas: " + ", ".join(f"{d * 1000:+.0f}nm" for d in deltas)}

    if s.endswith("%"):
        try:
            pct = float(s[:-1])
        except ValueError:
            return None
        return {"type": "percent_step", "percent": pct, "desc": f"{pct:+g}% scaling step per column"}

    try:
        d = _parse_length_um(s)
    except ValueError:
        return None
    return {"type": "step", "delta_um": d, "nominal": 1,
            "desc": f"{d * 1000:+.0f}nm ({d:+.4f}um) step per column"}


def column_delta(col_idx: int, num_cols: int, variation):
    """('um', delta) or ('percent', delta) applied to 1-based column col_idx."""
    var_type = (variation or {}).get("type", "none")
    if var_type == "step":
        return "um", (col_idx - variation.get("nominal", 1)) * variation.get("delta_um", 0.0)
    if var_type == "centered_step":
        return "um", (col_idx - (num_cols + 1) / 2.0) * variation.get("delta_um", 0.0)
    if var_type == "percent_step":
        return "percent", (col_idx - 1) * variation.get("percent", 0.0)
    if var_type == "explicit":
        deltas = variation.get("deltas") or [0.0]
        return "um", deltas[(col_idx - 1) % len(deltas)]
    return "um", 0.0


def compute_column_width(base_width_b: float, col_idx: int, num_cols: int, variation) -> float:
    """junction_width_b for 1-based column col_idx (never below 10nm)."""
    if not variation or variation.get("type", "none") == "none":
        return base_width_b
    kind, delta = column_delta(col_idx, num_cols, variation)
    width = base_width_b * (1.0 + delta / 100.0) if kind == "percent" else base_width_b + delta
    return max(MIN_JUNCTION_WIDTH_UM, round(width, 4))


def format_column_summary(variation, num_cols: int = 3) -> list:
    """One human-readable line per column describing its offset."""
    lines = []
    for c in range(1, num_cols + 1):
        if not variation or variation.get("type") == "none":
            lines.append(f"Col {c}: 0nm (uniform)")
            continue
        kind, delta = column_delta(c, num_cols, variation)
        if kind == "percent":
            lines.append(f"Col {c}: {100 + delta:g}% ({delta:+g}%)")
        else:
            lines.append(f"Col {c}: {delta * 1000:+.0f}nm ({delta:+.4f}um)")
    return lines
