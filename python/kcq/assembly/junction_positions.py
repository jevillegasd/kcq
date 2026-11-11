"""Extracts Josephson-junction positions from a layout's junction placeholder
cells and builds the positioning JSON used by kcq.assembly.junctions.

1. find every instance of the placeholder cell (default
   "junction_placeholder"), at any hierarchy level; its position is the
   placeholder's origin in the analysed top cell;
2. type it "real_qubit" if that position is inside a design-area polygon,
   else "test_structure";
3. count placeholders stacked at the same position once (unless keep_duplicates);
4. sort by type (real_qubit first), then top to bottom, then left to right;
5. number josephson_junction_number 1..N.

Positions are in um, in the coordinates of the analysed top cell.
"""

import fnmatch
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import pya

from kcq.utils.errors import KcqConfigError

REAL_QUBIT = "real_qubit"
TEST_STRUCTURE = "test_structure"
_TYPE_PRIORITY = {REAL_QUBIT: 0, TEST_STRUCTURE: 1}
_COPY_SUFFIX = re.compile(r"\$\d+$")  # KLayout renames copied/merged cells "name$1"


@dataclass
class ExtractionResult:
    items: list  # [(x_um, y_um, type)], sorted
    stacked_duplicates: int = 0  # placeholders sharing a position with another one
    top_cells: list = field(default_factory=list)  # top cells that contributed placeholders
    cell_names: list = field(default_factory=list)  # placeholder cell names matched
    design_area_found: bool = True  # False: no design-area shape, so no junction can be a real qubit

    @property
    def real_count(self) -> int:
        return sum(1 for _, _, t in self.items if t == REAL_QUBIT)

    @property
    def test_count(self) -> int:
        return sum(1 for _, _, t in self.items if t == TEST_STRUCTURE)


def _sort_key(item):
    x, y, item_type = item
    return (_TYPE_PRIORITY.get(item_type, 99), -y, x)


def matches_cell_name(name: str, pattern: str) -> bool:
    """Case-insensitive match of a cell name against `pattern` (wildcards *
    and ? allowed), also accepting KLayout's "$<n>" copy suffix."""
    pattern = pattern.strip().lower()
    name = name.lower()
    return fnmatch.fnmatchcase(name, pattern) or fnmatch.fnmatchcase(_COPY_SUFFIX.sub("", name), pattern)


def find_junction_placeholders(layout: pya.Layout, cell_name: str, design_area_layer,
                               top_cells=None, keep_duplicates: bool = False) -> ExtractionResult:
    """Placeholder instances below `top_cells` (default: every top cell of
    the layout). `design_area_layer` is a pya.LayerInfo or (layer, datatype)."""
    da_info = design_area_layer if isinstance(design_area_layer, pya.LayerInfo) else pya.LayerInfo(*design_area_layer)
    placeholders = [c for c in layout.each_cell() if matches_cell_name(c.name, cell_name)]
    if not placeholders:
        return ExtractionResult([])
    placeholder_ids = [c.cell_index() for c in placeholders]
    da_index = layout.find_layer(da_info)
    dbu = layout.dbu

    items, contributing, design_area_found = [], [], False
    for root in (top_cells if top_cells is not None else layout.top_cells()):
        design_area = pya.Region(root.begin_shapes_rec(da_index)) if da_index is not None else pya.Region()
        design_polygons = list(design_area.each())

        # Delivers every instance (array members individually) with its
        # accumulated transformation (rotation, mirror, hierarchy).
        it = pya.RecursiveInstanceIterator(layout, root)
        it.targets = placeholder_ids
        found = 0
        while not it.at_end():
            origin = (it.trans() * it.inst_trans()).disp
            inside = any(poly.inside(pya.Point(origin.x, origin.y)) for poly in design_polygons)
            items.append((round(origin.x * dbu, 3) + 0.0, round(origin.y * dbu, 3) + 0.0,
                          REAL_QUBIT if inside else TEST_STRUCTURE))
            found += 1
            it.next()
        if found:
            contributing.append(root.name)
            design_area_found = design_area_found or bool(design_polygons)

    unique = {}
    for x, y, item_type in items:
        if (x, y) not in unique or item_type == REAL_QUBIT:
            unique[(x, y)] = item_type
    duplicates = len(items) - len(unique)
    if not keep_duplicates:
        items = [(x, y, t) for (x, y), t in unique.items()]

    return ExtractionResult(sorted(items, key=_sort_key), duplicates, contributing,
                            sorted(c.name for c in placeholders), design_area_found)


def build_entries(items) -> list:
    """Positioning-file entries, sorted and numbered 1..N."""
    return [
        {
            "josephson_junction_number": number,
            "qubit_number": None,
            "type": item_type,
            "position": {"x": x, "y": y},
        }
        for number, (x, y, item_type) in enumerate(sorted(items, key=_sort_key), start=1)
    ]


def write_positions(items, json_path) -> str:
    """Writes the positioning JSON; returns its path."""
    path = Path(json_path)
    try:
        path.write_text(json.dumps(build_entries(items), indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        raise KcqConfigError(f"Cannot write '{path}': {exc}") from exc
    return str(path)


def read_layout(gds_path) -> pya.Layout:
    """Reads a GDS/OAS file into a new pya.Layout."""
    path = Path(gds_path)
    if not path.is_file():
        raise KcqConfigError(f"GDS file '{path}' not found.")
    layout = pya.Layout()
    try:
        layout.read(str(path))
    except RuntimeError as exc:
        raise KcqConfigError(f"Cannot read '{path}': {exc}") from exc
    return layout
