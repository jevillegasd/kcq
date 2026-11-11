"""Headless half of the Build Wafer / Place Junctions dialogs: turns the
dialogs' text fields into validated settings, and remembers the last used
values between KLayout sessions. The Qt widgets themselves live in
kcq.gui.assembly_dialogs (GUI-only).
"""

import json
import os
from dataclasses import dataclass
from pathlib import Path

from kcq.assembly import junction_config as jc
from kcq.assembly.rt_export import DEFAULT_MARKER_PATTERN
from kcq.assembly.wafer import WaferSettings
from kcq.utils.errors import KcqConfigError
from kcq.utils.log import get_logger

_LOG = get_logger(__name__)

STATE_FILENAME = "kcq_assembly_last.json"

WAFER_DEFAULTS = {
    "frame_gds": "", "params_json": "", "positions_json": "", "inserts_json": "",
    "marker_gds": "", "etch_gds": "", "title": "FAB153", "sample_size": "45x45",
    "matrix": "3x3", "column_variation": "1", "die_gap": "400", "output_gds": "",
}

JUNCTION_DEFAULTS = {
    "params_json": "", "positions_json": "", "column_variation": "1",
    "col_idx": "1", "num_cols": "1",
}


def _existing_file(fields: dict, key: str, label: str, required: bool):
    value = (fields.get(key) or "").strip()
    if not value:
        if required:
            raise KcqConfigError(f"{label} is required.")
        return None
    if not Path(value).is_file():
        raise KcqConfigError(f"{label}: file '{value}' not found.")
    return value


def wafer_settings_from_fields(fields: dict):
    """(WaferSettings, output path or None) from the Build Wafer form."""
    sample = jc.parse_size_str(fields.get("sample_size", ""))
    if sample is None:
        raise KcqConfigError(f"Invalid sample size '{fields.get('sample_size')}' (e.g. '45' or '50x50', in mm).")
    matrix = jc.parse_matrix_str(fields.get("matrix", ""))
    if matrix is None:
        raise KcqConfigError(f"Invalid matrix size '{fields.get('matrix')}' (e.g. '3x3' or '2x4').")
    gap = jc.parse_gap_str(fields.get("die_gap", ""))
    if gap is None:
        raise KcqConfigError(f"Invalid die gap '{fields.get('die_gap')}' (e.g. '400' or '400x300', in um).")
    variation = (fields.get("column_variation") or "1").strip()
    if jc.parse_column_variation(variation, num_cols=matrix[1]) is None:
        raise KcqConfigError(f"Invalid column variation '{variation}'.")

    positions = _existing_file(fields, "positions_json", "Junction positions", required=False)
    params = _existing_file(fields, "params_json", "Junction parameters", required=positions is not None)

    settings = WaferSettings(
        frame_gds=_existing_file(fields, "frame_gds", "Single cell/die GDS", required=True),
        params_json=params,
        positions_json=positions,
        title=(fields.get("title") or "").strip(),
        sample_size_um=(sample[0] * 1000.0, sample[1] * 1000.0),
        rows=matrix[0],
        cols=matrix[1],
        column_variation=variation,
        die_gap_um=gap,
        marker_gds=_existing_file(fields, "marker_gds", "Alignment marker GDS", required=False),
        etch_gds=_existing_file(fields, "etch_gds", "Etch test structure GDS", required=False),
        inserts_json=_existing_file(fields, "inserts_json", "Die inserts", required=False),
    )
    output = (fields.get("output_gds") or "").strip() or None
    return settings, output


@dataclass
class JunctionSettings:
    params_json: str
    positions_json: str
    column_variation: str
    col_idx: int
    num_cols: int


def junction_settings_from_fields(fields: dict) -> JunctionSettings:
    """JunctionSettings from the Place Junctions form."""
    try:
        col_idx = int(fields.get("col_idx", "1"))
        num_cols = int(fields.get("num_cols", "1"))
    except ValueError as exc:
        raise KcqConfigError("Column index and number of columns must be integers.") from exc
    if num_cols < 1 or not 1 <= col_idx <= num_cols:
        raise KcqConfigError("Column index must be between 1 and the number of columns.")
    variation = (fields.get("column_variation") or "1").strip()
    if jc.parse_column_variation(variation, num_cols=num_cols) is None:
        raise KcqConfigError(f"Invalid column variation '{variation}'.")
    return JunctionSettings(
        params_json=_existing_file(fields, "params_json", "Junction parameters", required=True),
        positions_json=_existing_file(fields, "positions_json", "Junction positions", required=True),
        column_variation=variation,
        col_idx=col_idx,
        num_cols=num_cols,
    )


def extract_defaults(cfg) -> dict:
    """Extract Junction Positions form defaults, layers from wafer_assembly.json."""
    da = cfg.layers["extract_design_area"]
    return {
        "gds": "", "placeholder_cell": cfg.extract_placeholder_cell,
        "design_area_layer": f"{da.layer}/{da.datatype}",
        "keep_duplicates": "", "output_json": "",
    }


def parse_layer_str(text: str):
    """'98/0', '98.0', '98' -> (98, 0), else None."""
    parts = [p for p in str(text).replace(".", "/").split("/") if p.strip()]
    if len(parts) == 1:
        parts.append("0")
    if len(parts) != 2:
        return None
    try:
        layer, datatype = int(parts[0]), int(parts[1])
    except ValueError:
        return None
    return (layer, datatype) if layer >= 0 and datatype >= 0 else None


@dataclass
class ExtractSettings:
    gds: str  # None -> analyse the current layout
    placeholder_cell: str  # cell name, wildcards allowed
    design_area_layer: tuple
    keep_duplicates: bool
    output_json: str


def extract_settings_from_fields(fields: dict, layout_filename: str = None) -> ExtractSettings:
    """ExtractSettings from the Extract Junction Positions form. An empty GDS
    field means the current layout (`layout_filename`, may be None if
    unsaved); an empty output defaults to <GDS or layout file>.json."""
    gds = _existing_file(fields, "gds", "GDS file", required=False)
    placeholder = (fields.get("placeholder_cell") or "").strip()
    if not placeholder:
        raise KcqConfigError("Placeholder cell name is required (e.g. 'junction_placeholder').")
    da = parse_layer_str(fields.get("design_area_layer", ""))
    if da is None:
        raise KcqConfigError(f"Invalid design area layer '{fields.get('design_area_layer')}' (e.g. '99/0').")

    output = (fields.get("output_json") or "").strip()
    if not output:
        source = gds or layout_filename
        if not source:
            raise KcqConfigError("The current layout has no file name: choose an output JSON file.")
        output = str(Path(source).with_suffix(".json"))
    return ExtractSettings(gds, placeholder, da, fields.get("keep_duplicates") == "1", output)


SAVE_PARAMS_DEFAULTS = {"params_json": "", "section": jc.QUBIT_SECTION, "key": "q0"}

SAVE_PARAMS_SECTIONS = (
    (jc.QUBIT_SECTION, "qubit_parameters (by qubit_number)"),
    (jc.OVERRIDE_SECTION, "junction_overrides (by josephson_junction_number)"),
    (jc.DEFAULT_SECTION, "default_parameters (junctions without qubit_number)"),
)


@dataclass
class SaveParamsSettings:
    params_json: str
    section: str  # one of SAVE_PARAMS_SECTIONS
    key: str  # qubit number or junction number; None for default_parameters


def save_params_settings_from_fields(fields: dict) -> SaveParamsSettings:
    """SaveParamsSettings from the Save Junction Parameters form."""
    path = (fields.get("params_json") or "").strip()
    if not path:
        raise KcqConfigError("Junction parameters JSON is required.")
    folder = Path(path).parent
    if not folder.is_dir():
        raise KcqConfigError(f"Folder '{folder}' does not exist.")
    section = fields.get("section") or jc.QUBIT_SECTION
    if section not in dict(SAVE_PARAMS_SECTIONS):
        raise KcqConfigError(f"Unknown parameters section '{section}'.")
    key = (fields.get("key") or "").strip()
    if section == jc.DEFAULT_SECTION:
        key = None
    elif not key:
        raise KcqConfigError("Enter the qubit number (e.g. q0) or junction number to save into.")
    elif section == jc.OVERRIDE_SECTION:
        try:
            number = int(key)
        except ValueError:
            number = 0
        if number < 1:
            raise KcqConfigError(f"Invalid junction number '{key}' (integer >= 1).")
        key = str(number)
    return SaveParamsSettings(path, section, key)


def rt_defaults(state_file: str = None) -> dict:
    """RT export form defaults; the JSON files default to the last ones used
    in Build Wafer."""
    wafer_values = load_state("wafer", WAFER_DEFAULTS, state_file)
    return {
        "gds": "", "params_json": wafer_values["params_json"],
        "positions_json": wafer_values["positions_json"],
        "marker_pattern": DEFAULT_MARKER_PATTERN, "write_csv": "1", "output_json": "",
    }


@dataclass
class RtSettings:
    gds: str  # None -> the current layout
    params_json: str
    positions_json: str
    marker_pattern: str
    output_json: str
    write_csv: bool


def rt_settings_from_fields(fields: dict, layout_filename: str = None) -> RtSettings:
    """RtSettings from the RT resistance export form. An empty GDS field means
    the current layout; an empty output defaults to
    <GDS or layout file>_rt_resistance.json."""
    gds = _existing_file(fields, "gds", "Fabrication GDS", required=False)
    params = _existing_file(fields, "params_json", "Junction parameters", required=True)
    positions = _existing_file(fields, "positions_json", "Junction positions", required=True)
    pattern = (fields.get("marker_pattern") or "").strip() or DEFAULT_MARKER_PATTERN
    output = (fields.get("output_json") or "").strip()
    if not output:
        source = gds or layout_filename
        if not source:
            raise KcqConfigError("The current layout has no file name: choose an output JSON file.")
        output = str(Path(source).with_name(Path(source).stem + "_rt_resistance.json"))
    return RtSettings(gds, params, positions, pattern, output, fields.get("write_csv") == "1")


def variation_preview(text: str, num_cols: int) -> str:
    """Multi-line preview of a column-variation entry (or an error line)."""
    parsed = jc.parse_column_variation(text or "1", num_cols=max(1, num_cols))
    if parsed is None:
        return f"Cannot parse '{text}'."
    return "\n".join([parsed["desc"]] + jc.format_column_summary(parsed, num_cols=max(1, num_cols)))


# --------------------------------------------------------------------------
# Last-used values
# --------------------------------------------------------------------------

def state_path(base_dir: str = None) -> str:
    if base_dir is None:
        base_dir = os.path.join(os.path.expanduser("~"), ".klayout")
    return os.path.join(base_dir, STATE_FILENAME)


def load_state(section: str, defaults: dict, path: str = None) -> dict:
    """Last values saved for `section`, on top of `defaults`."""
    values = dict(defaults)
    path = path or state_path()
    try:
        with open(path, "r", encoding="utf-8") as f:
            saved = json.load(f).get(section, {})
        values.update({k: str(v) for k, v in saved.items() if k in defaults})
    except (OSError, ValueError, AttributeError):
        pass
    return values


def save_state(section: str, values: dict, path: str = None) -> None:
    path = path or state_path()
    try:
        data = {}
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        data[section] = values
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except (OSError, ValueError) as exc:
        _LOG.warning("assembly_form: could not save last-used values to %s: %s", path, exc)
