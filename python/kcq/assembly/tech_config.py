"""Loads a technology's wafer_assembly.json -- the layers, sizes and margins
used by kcq.assembly, kept out of Python per kcq's "layout-driven, not
hardcoded" standard.
"""

import json
import os
from dataclasses import dataclass

import pya

from kcq.utils import xml_parser
from kcq.utils.errors import KcqConfigError

ASSEMBLY_FILENAME = "wafer_assembly.json"

_LAYER_KEYS = (
    "writefield", "patch_pad",
    "sample", "title", "fallback_marker", "fallback_etch",
    "extract_design_area",
)


@dataclass(frozen=True)
class AssemblyConfig:
    tech_name: str
    layers: dict  # key -> pya.LayerInfo
    writefield_size_um: float
    patch_pads_um: tuple  # ((x1, y1, x2, y2), ...)
    default_sample_size_um: tuple
    default_die_gap_um: float
    test_structure_margin_um: float
    title_height_um: float
    title_offset_y_um: float
    marker_arm_length_um: float
    marker_arm_width_um: float
    etch_line_widths_um: tuple
    etch_line_height_um: float
    etch_spacing_um: float
    extract_placeholder_cell: str


def _layer_info(value, key: str, path: str) -> pya.LayerInfo:
    if not (isinstance(value, (list, tuple)) and len(value) == 2):
        raise KcqConfigError(f"{path}: layers.{key} must be [layer, datatype], got {value!r}")
    return pya.LayerInfo(int(value[0]), int(value[1]))


def parse_assembly_config(data: dict, tech_name: str = "kcq", path: str = ASSEMBLY_FILENAME) -> AssemblyConfig:
    """Builds an AssemblyConfig from an already-loaded wafer_assembly.json dict."""
    try:
        raw_layers = data["layers"]
        layers = {key: _layer_info(raw_layers[key], key, path) for key in _LAYER_KEYS}
        marker = data["fallback_marker"]
        etch = data["fallback_etch"]
        return AssemblyConfig(
            tech_name=tech_name,
            layers=layers,
            writefield_size_um=float(data["writefield_size_um"]),
            patch_pads_um=tuple(tuple(float(v) for v in box) for box in data["patch_pads_um"]),
            default_sample_size_um=tuple(float(v) for v in data["default_sample_size_um"]),
            default_die_gap_um=float(data["default_die_gap_um"]),
            test_structure_margin_um=float(data["test_structure_margin_um"]),
            title_height_um=float(data["title_height_um"]),
            title_offset_y_um=float(data["title_offset_y_um"]),
            marker_arm_length_um=float(marker["arm_length_um"]),
            marker_arm_width_um=float(marker["arm_width_um"]),
            etch_line_widths_um=tuple(float(v) for v in etch["line_widths_um"]),
            etch_line_height_um=float(etch["line_height_um"]),
            etch_spacing_um=float(etch["spacing_um"]),
            extract_placeholder_cell=str(data["extract_placeholder_cell"]),
        )
    except KeyError as exc:
        raise KcqConfigError(f"{path}: missing key {exc}") from exc
    except (TypeError, ValueError) as exc:
        raise KcqConfigError(f"{path}: invalid value: {exc}") from exc


def load_assembly_config(tech_name: str = "kcq") -> AssemblyConfig:
    """Reads tech/<tech_name>/wafer_assembly.json."""
    path = os.path.join(xml_parser.find_technology_base_path(tech_name), ASSEMBLY_FILENAME)
    if not os.path.isfile(path):
        raise KcqConfigError(f"Technology '{tech_name}' has no {ASSEMBLY_FILENAME} (expected {path})")
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError as exc:
        raise KcqConfigError(f"{path}: invalid JSON: {exc}") from exc
    return parse_assembly_config(data, tech_name, path)
