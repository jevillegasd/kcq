"""Exports, for room-temperature (RT) resistance measurement, every Josephson
junction of a fabrication layout (a Build Wafer / Place Junctions result,
or a quantum_processor_gds wafer) with its design values, plus the
alignment-marker positions.

What comes from where:
- junctions: instances of the junction container cells
  `cl<col>_jj_w<width nm>nm_<hash>` (kcq.assembly.junctions), at any
  hierarchy level; position = container origin, in top-cell um;
- junction_width_b: the drawn width -- the PCell parameter when the junction
  is a live kcq PCell, else the width encoded in the container name (nm);
- dies: instances of `single_die*` cells (kcq.assembly.wafer). Rows are
  numbered top to bottom, columns left to right. A layout without dies is
  one die at the top-cell origin (die = None);
- josephson_junction_number / qubit_number / type: the positioning-file entry
  whose position equals the junction's position in its die;
- target_* and nominal_junction_width_b: the parameters file (targets of
  default_parameters < qubit_parameters < junction_overrides). The targets
  are design values for the nominal width, i.e. before the column sweep;
- alignment markers: instances of cells whose name matches a pattern
  (default `alignment_marker*`), outside the dies; position = cell origin.
  The outermost four (corners of the marker field) are the recommended
  wafer-alignment references;
- wafer frame: the `sample` cell (kcq.assembly.wafer) gives the sample
  outline; the die grid (rows, columns, pitch, die size) and each die's
  origin and outline come from the die instances. The layout defines no
  wafer flat or notch: the frame is the layout's, as drawn.

None of the junction metadata is stored in the GDS itself, so the
parameters and positioning files must be the ones the wafer was built with.
"""

import csv
import fnmatch
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import pya

from kcq.assembly import junction_config as jc
from kcq.assembly.junctions import column_indices
from kcq.utils.errors import KcqConfigError

PURPOSE = "Room-temperature (RT) resistance measurement of the Josephson junctions"
MEASURED_KEY = "measured_resistance_ohm"

JUNCTION_CELL_RE = re.compile(r"^cl(\d+)_jj_(?:w(\d+)nm)?")
DIE_CELL_PATTERN = "single_die*"
WAFER_CELL_PATTERN = "multi_die_wafer*"
SAMPLE_CELL_NAME = "sample"
DEFAULT_MARKER_PATTERN = "alignment_marker*"
DEFAULT_MATCH_TOLERANCE_UM = 0.01

JUNCTION_CSV_COLUMNS = (
    "die_row", "die_column", "josephson_junction_number", "qubit_number", "type",
    "x_um", "y_um", "x_in_die_um", "y_in_die_um", "junction_width_b_um",
    "nominal_junction_width_b_um", "target_resistance_ohm", "target_critical_current_nA",
    "target_frequency_ghz", MEASURED_KEY,
)


@dataclass
class RtJunction:
    position: tuple  # (x, y) um, top-cell coordinates
    position_in_die: tuple  # (x, y) um, relative to the die cell origin
    junction_width_b: float  # drawn width, um (None if unknown)
    die: tuple = None  # (row, column), 1-based; None without dies
    josephson_junction_number: int = None
    qubit_number: str = None
    type: str = None
    nominal_junction_width_b: float = None
    targets: dict = field(default_factory=lambda: dict.fromkeys(jc.TARGET_KEYS))

    def to_dict(self) -> dict:
        data = {
            "josephson_junction_number": self.josephson_junction_number,
            "qubit_number": self.qubit_number,
            "type": self.type,
            "die": {"row": self.die[0], "column": self.die[1]} if self.die else None,
            "position": _xy(self.position),
            "position_in_die": _xy(self.position_in_die),
            "junction_width_b": self.junction_width_b,
            "nominal_junction_width_b": self.nominal_junction_width_b,
        }
        data.update(self.targets)
        data[MEASURED_KEY] = None  # to fill in during the RT measurement
        return data


@dataclass
class RtDie:
    row: int  # 1 = top
    column: int  # 1 = left
    cell: str
    origin: tuple  # (x, y) um, die cell origin in top-cell coordinates (position_in_die = 0, 0)
    bbox: tuple  # (left, bottom, right, top) um, top-cell coordinates

    def to_dict(self) -> dict:
        return {"row": self.row, "column": self.column, "cell": self.cell,
                "origin": _xy(self.origin), "bbox": _box(self.bbox)}


@dataclass
class RtMarker:
    position: tuple  # (x, y) um, marker cell origin in top-cell coordinates
    cell: str
    bbox: tuple  # (left, bottom, right, top) um, top-cell coordinates


@dataclass
class RtExport:
    top_cell: str
    junctions: list  # [RtJunction], sorted by die row, die column, junction number
    markers: list  # [(x, y)] um, sorted top to bottom, then left to right
    die_count: int
    marker_cells: list  # names of the cells taken as alignment markers
    unmatched: int = 0  # junctions with no positioning-file entry
    warnings: list = field(default_factory=list)
    dies: list = field(default_factory=list)  # [RtDie], sorted by row, column
    marker_details: list = field(default_factory=list)  # [RtMarker], in the order of `markers`
    sample_bbox: tuple = None  # (left, bottom, right, top) um of the sample cell, None if absent

    def reference_markers(self) -> list:
        """1-based numbers of the outermost markers -- top left, top right,
        bottom left, bottom right -- the best-spread points for wafer
        alignment (fewer if markers coincide)."""
        if not self.markers:
            return []
        indexed = list(enumerate(self.markers, start=1))
        picks = (min(indexed, key=lambda m: m[1][0] - m[1][1]),   # top left
                 max(indexed, key=lambda m: m[1][0] + m[1][1]),   # top right
                 min(indexed, key=lambda m: m[1][0] + m[1][1]),   # bottom left
                 max(indexed, key=lambda m: m[1][0] - m[1][1]))   # bottom right
        return list(dict.fromkeys(number for number, _ in picks))

    def die_grid(self) -> dict:
        """rows, columns, centre-to-centre pitch and die size (None when the
        dies are not on a regular grid / not all the same size)."""
        if not self.dies:
            return None
        sizes = {(_round(d.bbox[2] - d.bbox[0]), _round(d.bbox[3] - d.bbox[1])) for d in self.dies}
        pitch = (_pitch([d.origin[0] for d in self.dies]), _pitch([d.origin[1] for d in self.dies]))
        return {
            "rows": len({d.row for d in self.dies}),
            "columns": len({d.column for d in self.dies}),
            "pitch": _xy(pitch),
            "die_size": _xy(sizes.pop()) if len(sizes) == 1 else None,
        }


def _xy(point) -> dict:
    return {"x": point[0], "y": point[1]}


def _box(box) -> dict:
    return {"left": box[0], "bottom": box[1], "right": box[2], "top": box[3]}


def _dbox(box: pya.DBox) -> tuple:
    return (_round(box.left), _round(box.bottom), _round(box.right), _round(box.top))


def _pitch(values):
    """Constant step between the distinct values (um); None for a single
    value or an irregular spacing."""
    distinct = sorted({_round(v) for v in values})
    steps = {_round(b - a) for a, b in zip(distinct, distinct[1:])}
    return steps.pop() if len(steps) == 1 else None


def _round(value: float) -> float:
    return round(value, 4) + 0.0  # + 0.0 turns -0.0 into 0.0


# --------------------------------------------------------------------------
# Layout scanning
# --------------------------------------------------------------------------

def wafer_top_cell(layout: pya.Layout) -> pya.Cell:
    """The single top cell, else the one named multi_die_wafer*."""
    tops = list(layout.top_cells())
    if len(tops) == 1:
        return tops[0]
    wafers = [c for c in tops if fnmatch.fnmatchcase(c.name, WAFER_CELL_PATTERN)]
    if len(wafers) == 1:
        return wafers[0]
    names = ", ".join(c.name for c in tops) or "none"
    raise KcqConfigError(f"Cannot tell which top cell is the wafer (top cells: {names}).")


def _instances(layout, top_cell, cell_indices, skip_indices=()):
    """[(instance DCplxTrans in top-cell um, cell)] of every instance (array
    members individually) of cell_indices below top_cell, not descending
    into skip_indices."""
    if not cell_indices:
        return []
    it = pya.RecursiveInstanceIterator(layout, top_cell)
    it.targets = list(cell_indices)
    if skip_indices:
        it.unselect_cells(list(skip_indices))
    found = []
    while not it.at_end():
        found.append((it.dtrans() * it.inst_dtrans(), it.inst_cell()))
        it.next()
    return found


def _drawn_width_b(layout, container: pya.Cell):
    """junction_width_b (um) of a junction container: the PCell parameter if
    available, else the width in the container name."""
    for inst in container.each_inst():
        if inst.is_pcell():
            value = inst.pcell_parameter("junction_width_b")
            if isinstance(value, (int, float)) and value > 0:
                return round(float(value), 6)
    match = JUNCTION_CELL_RE.match(container.name)
    return int(match.group(2)) / 1000.0 if match and match.group(2) else None


def _find_entry(entries, rel, tolerance_um):
    for entry in entries:
        x, y = jc.entry_position(entry)
        if abs(x - rel[0]) <= tolerance_um and abs(y - rel[1]) <= tolerance_um:
            return entry
    return None


def extract_rt_parameters(layout: pya.Layout, top_cell: pya.Cell, positions: list, params_cfg: dict,
                          marker_pattern: str = DEFAULT_MARKER_PATTERN,
                          tolerance_um: float = DEFAULT_MATCH_TOLERANCE_UM) -> RtExport:
    """Junctions (with design values) and alignment markers of top_cell.
    `positions` / `params_cfg` are the loaded positioning / parameters files
    the layout was built with (jc.load_qubit_positions / load_junction_config)."""
    cells = [layout.cell(i) for i in range(layout.cells()) if layout.is_valid_cell_index(i)]
    junction_ids = [c.cell_index() for c in cells if JUNCTION_CELL_RE.match(c.name)]
    die_ids = [c.cell_index() for c in cells if fnmatch.fnmatchcase(c.name, DIE_CELL_PATTERN)]
    pattern = (marker_pattern or DEFAULT_MARKER_PATTERN).strip()
    marker_ids = [c.cell_index() for c in cells
                  if fnmatch.fnmatch(c.name.lower(), pattern.lower()) and c.cell_index() not in junction_ids]

    # Dies (row 1 = top, column 1 = left)
    dies = _instances(layout, top_cell, die_ids)
    die_trans = [trans for trans, _ in dies]
    die_boxes = [cell_.dbbox().transformed(trans) for trans, cell_ in dies]
    cols = column_indices([t.disp.x for t in die_trans])
    rows = column_indices([-t.disp.y for t in die_trans])

    # Junctions
    widths = {}
    junctions, unmatched = [], 0
    per_die_found = [0] * len(dies)
    for trans, container in _instances(layout, top_cell, junction_ids):
        point = pya.DPoint(trans.disp.x, trans.disp.y)
        if container.cell_index() not in widths:
            widths[container.cell_index()] = _drawn_width_b(layout, container)

        if dies:
            # dies containing the point first, then the nearest ones
            order = sorted(range(len(dies)), key=lambda i: (not die_boxes[i].contains(point),
                                                            die_boxes[i].center().sq_distance(point)))
            die_idx, entry, rel = order[0], None, None
            for i in order:
                local = die_trans[i].inverted() * point
                candidate = _find_entry(positions, (local.x, local.y), tolerance_um)
                if candidate is not None:
                    die_idx, entry, rel = i, candidate, local
                    break
            if rel is None:
                rel = die_trans[die_idx].inverted() * point
            die = (rows[die_idx], cols[die_idx])
            if entry is not None:
                per_die_found[die_idx] += 1
        else:
            die, rel = None, point
            entry = _find_entry(positions, (point.x, point.y), tolerance_um)

        junction = RtJunction(
            position=(_round(point.x), _round(point.y)),
            position_in_die=(_round(rel.x), _round(rel.y)),
            junction_width_b=widths[container.cell_index()],
            die=die,
        )
        if entry is None:
            unmatched += 1
        else:
            qubit, number = entry.get("qubit_number"), entry.get("josephson_junction_number")
            params_entry = jc.resolve_entry(params_cfg, qubit_number=qubit, junction_number=number)
            nominal = params_entry.get("parameters", {}).get("junction_width_b")
            junction.josephson_junction_number = number
            junction.qubit_number = qubit
            junction.type = entry.get("type")
            junction.nominal_junction_width_b = (
                jc.clean_number(float(nominal))
                if isinstance(nominal, (int, float)) and not isinstance(nominal, bool) else None)
            junction.targets = {k: jc.clean_number(params_entry.get(k)) for k in jc.TARGET_KEYS}
        junctions.append(junction)

    def sort_key(j):
        number = j.josephson_junction_number
        return (j.die or (0, 0), number is None, number if isinstance(number, (int, float)) else 0,
                -j.position[1], j.position[0])

    junctions.sort(key=sort_key)

    # Alignment markers, outside the dies and junction containers
    marker_hits = _instances(layout, top_cell, marker_ids, skip_indices=die_ids + junction_ids)
    by_position = {}
    for t, cell_ in marker_hits:
        position = (_round(t.disp.x), _round(t.disp.y))
        by_position.setdefault(position, RtMarker(position, cell_.name, _dbox(cell_.dbbox().transformed(t))))
    markers = sorted(by_position, key=lambda p: (-p[1], p[0]))
    marker_details = [by_position[p] for p in markers]
    marker_cells = sorted({c.name for _, c in marker_hits})

    die_list = sorted((RtDie(rows[i], cols[i], cell_.name, (_round(t.disp.x), _round(t.disp.y)),
                             _dbox(die_boxes[i]))
                       for i, (t, cell_) in enumerate(dies)), key=lambda d: (d.row, d.column))

    sample = layout.cell(SAMPLE_CELL_NAME)
    sample_hits = _instances(layout, top_cell, [sample.cell_index()]) if sample is not None else []
    sample_bbox = _dbox(sample.dbbox().transformed(sample_hits[0][0])) if sample_hits else None

    warnings = []
    if not junctions:
        warnings.append("No junction cell (cl<n>_jj_...) found.")
    if unmatched:
        warnings.append(f"{unmatched} junction(s) are at no position of the positioning file: "
                        "number, qubit, type and targets are left empty.")
    for i, found in enumerate(per_die_found):
        if found < len(positions):
            warnings.append(f"Die row {rows[i]}, column {cols[i]}: {len(positions) - found} of "
                            f"{len(positions)} positions have no junction.")
    if not dies and junctions and len(junctions) - unmatched < len(positions):
        warnings.append(f"{len(positions) - (len(junctions) - unmatched)} of {len(positions)} "
                        "positions have no junction.")
    if not markers:
        warnings.append(f"No alignment marker found (cells matching '{pattern}', outside the dies).")
    if junctions and all(v is None for j in junctions for v in j.targets.values()):
        warnings.append("The parameters file has no target_* values.")

    return RtExport(top_cell.name, junctions, markers, len(dies), marker_cells, unmatched, warnings,
                    dies=die_list, marker_details=marker_details, sample_bbox=sample_bbox)


# --------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------

def export_dict(export: RtExport, source: str = None, params_json: str = None,
                positions_json: str = None) -> dict:
    return {
        "purpose": PURPOSE,
        "source_layout": source,
        "top_cell": export.top_cell,
        "junction_parameters_file": params_json,
        "junction_positions_file": positions_json,
        "units": {"position": "um", "junction_width_b": "um", "resistance": "ohm",
                  "critical_current": "nA", "frequency": "GHz"},
        "coordinates": ("All coordinates are layout coordinates of the top cell, as drawn (not mirrored): "
                        "+x right, +y up, in um. position: top-cell (wafer) coordinates; position_in_die: "
                        "relative to the die origin (wafer.dies[].origin); die row 1 = top, column 1 = "
                        "left; marker position = marker cell origin; bbox = outline. The layout defines "
                        "no wafer flat or notch: load the sample with the layout's top (+y) edge on the "
                        "side chosen as reference on the probe station. junction_width_b is the drawn "
                        "width, nominal_junction_width_b and the targets are the design values before "
                        "the column sweep. measured_resistance_ohm is null, to fill in with the RT "
                        "measurement."),
        "wafer": {
            "sample": ({"cell": SAMPLE_CELL_NAME, "bbox": _box(export.sample_bbox),
                        "size": _xy((_round(export.sample_bbox[2] - export.sample_bbox[0]),
                                     _round(export.sample_bbox[3] - export.sample_bbox[1])))}
                       if export.sample_bbox else None),
            "die_grid": export.die_grid(),
            "dies": [d.to_dict() for d in export.dies],
        },
        "die_count": export.die_count,
        "junction_count": len(export.junctions),
        "alignment_marker_count": len(export.markers),
        "alignment_marker_cells": export.marker_cells,
        "alignment_reference_markers": export.reference_markers(),
        "alignment_markers": [{"marker_number": i, "position": _xy(m.position), "cell": m.cell,
                               "bbox": _box(m.bbox)}
                              for i, m in enumerate(export.marker_details, start=1)],
        "junctions": [j.to_dict() for j in export.junctions],
    }


def write_rt_json(export: RtExport, json_path, **sources) -> str:
    """Writes the RT measurement JSON; returns its path. `sources`:
    source / params_json / positions_json file names, recorded in the file."""
    path = Path(json_path)
    try:
        path.write_text(json.dumps(export_dict(export, **sources), indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        raise KcqConfigError(f"Cannot write '{path}': {exc}") from exc
    return str(path)


def csv_paths(json_path) -> tuple:
    """(junctions CSV, markers CSV) written next to json_path."""
    path = Path(json_path)
    return (str(path.with_name(path.stem + "_junctions.csv")),
            str(path.with_name(path.stem + "_markers.csv")))


def write_rt_csv(export: RtExport, json_path) -> tuple:
    """Writes the junction table (with an empty measured_resistance_ohm
    column to fill in) and the marker table; returns their paths."""
    junction_csv, marker_csv = csv_paths(json_path)
    try:
        with open(junction_csv, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(JUNCTION_CSV_COLUMNS)
            for j in export.junctions:
                row, col = j.die if j.die else ("", "")
                writer.writerow([row, col, _blank(j.josephson_junction_number), _blank(j.qubit_number),
                                 _blank(j.type), *j.position, *j.position_in_die,
                                 _blank(j.junction_width_b), _blank(j.nominal_junction_width_b),
                                 *(_blank(j.targets[k]) for k in jc.TARGET_KEYS), ""])
        with open(marker_csv, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(("marker_number", "x_um", "y_um", "cell", "alignment_reference"))
            references = set(export.reference_markers())
            for i, m in enumerate(export.marker_details, start=1):
                writer.writerow((i, *m.position, m.cell, 1 if i in references else ""))
    except OSError as exc:
        raise KcqConfigError(f"Cannot write CSV next to '{json_path}': {exc}") from exc
    return junction_csv, marker_csv


def _blank(value):
    return "" if value is None else value
