"""Builds a multi-die wafer layout: sample boundary, a rows x cols matrix of
a die-frame GDS (+ optional inserts), Josephson junctions with a per-column
width sweep, alignment markers in the die gaps, and header/footer test
structures with a title.

KLayout-native port of quantum_processor_gds (src/wafer_grid.py,
src/single_die.py, src/imported_cells.py). Differences:
- generated shapes use the kcq layer map (tech/<tech>/wafer_assembly.json);
- the hard-coded bridges/crossover of single_die are replaced by an optional
  die-inserts JSON: [{"gds": "bridge.gds", "x": 0, "y": 1000,
  "rotation": 0, "mirror": false}, ...] (relative paths are resolved
  against the JSON file's folder);
- without a positioning file no junctions are placed.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path

import pya

from kcq.assembly import junction_config as jc
from kcq.assembly.junctions import JunctionCache, declared_parameters, ensure_library, place_junctions
from kcq.assembly.tech_config import AssemblyConfig, load_assembly_config
from kcq.utils.errors import KcqConfigError
from kcq.utils.log import get_logger

_LOG = get_logger(__name__)

WAFER_CELL_NAME = "multi_die_wafer"


@dataclass
class WaferSettings:
    frame_gds: str
    params_json: str = None
    positions_json: str = None
    title: str = "FAB153"
    sample_size_um: tuple = None  # (w, h); None -> wafer_assembly.json default
    rows: int = 3
    cols: int = 3
    column_variation: str = "1"
    die_gap_um: tuple = None  # (x, y); None -> wafer_assembly.json default
    marker_gds: str = None
    etch_gds: str = None
    inserts_json: str = None
    tech_name: str = "kcq"


@dataclass
class WaferResult:
    wafer_cell: pya.Cell
    die_size_um: tuple
    pitch_um: tuple
    junction_count: int
    warnings: list = field(default_factory=list)


# --------------------------------------------------------------------------
# Geometry helpers (pure)
# --------------------------------------------------------------------------

def die_pitch(die_size, die_gap) -> tuple:
    """Centre-to-centre (x, y) pitch: die size plus edge-to-edge gap."""
    return die_size[0] + die_gap[0], die_size[1] + die_gap[1]


def die_origins(rows: int, cols: int, pitch) -> tuple:
    """(x coords left->right, y coords bottom->top) of die origins, centred on 0."""
    xs = [(c - (cols - 1) / 2.0) * pitch[0] for c in range(cols)]
    ys = [(r - (rows - 1) / 2.0) * pitch[1] for r in range(rows)]
    return xs, ys


def marker_positions(rows: int, cols: int, pitch) -> list:
    """Alignment-marker positions: centres of the die gaps and the outer corners."""
    xs = [(-cols + 2 * i) * pitch[0] / 2.0 for i in range(cols + 1)]
    ys = [(-rows + 2 * j) * pitch[1] / 2.0 for j in range(rows + 1)]
    return [(x, y) for x in xs for y in ys]


# --------------------------------------------------------------------------
# Cell construction
# --------------------------------------------------------------------------

def import_gds_cell(layout: pya.Layout, path, name: str = None) -> pya.Cell:
    """Copies the top cell of a GDS/OAS file (the single top cell, else the
    one named TOP) into `layout` as a new cell (default name: file stem)."""
    path = Path(path)
    if not path.is_file():
        raise KcqConfigError(f"GDS file '{path}' not found.")
    source = pya.Layout()
    try:
        source.read(str(path))
    except RuntimeError as exc:
        raise KcqConfigError(f"Cannot read '{path}': {exc}") from exc

    tops = list(source.top_cells())
    if len(tops) == 1:
        source_top = tops[0]
    else:
        source_top = source.cell("TOP")
        if source_top is None:
            names = ", ".join(c.name for c in tops)
            raise KcqConfigError(f"'{path.name}' has several top cells ({names}) and none is named TOP.")

    imported = layout.create_cell(name or path.stem)
    imported.copy_tree(source_top)
    return imported


def _fallback_marker(layout: pya.Layout, cfg: AssemblyConfig) -> pya.Cell:
    marker = layout.create_cell("alignment_marker")
    shapes = marker.shapes(layout.layer(cfg.layers["fallback_marker"]))
    a, w = cfg.marker_arm_length_um / 2.0, cfg.marker_arm_width_um / 2.0
    shapes.insert((pya.Region(pya.DBox(-a, -w, a, w).to_itype(layout.dbu))
                   + pya.Region(pya.DBox(-w, -a, w, a).to_itype(layout.dbu))).merged())
    return marker


def _fallback_etch(layout: pya.Layout, cfg: AssemblyConfig) -> pya.Cell:
    etch = layout.create_cell("etching_resolution")
    shapes = etch.shapes(layout.layer(cfg.layers["fallback_etch"]))
    x = 0.0
    for width in cfg.etch_line_widths_um:
        shapes.insert(pya.DBox(x, 0.0, x + width, cfg.etch_line_height_um))
        x += width + cfg.etch_spacing_um
    return etch


def _title_cell(layout: pya.Layout, text: str, cfg: AssemblyConfig) -> pya.Cell:
    """Basic.TEXT PCell scaled so its bounding box is title_height_um tall."""
    params = {"text": text, "layer": cfg.layers["title"], "mag": 1.0}
    probe = layout.create_cell("TEXT", "Basic", params)
    if probe is None:
        raise KcqConfigError("KLayout's 'Basic' library (TEXT PCell) is not available.")
    height = probe.dbbox().height()
    if height <= 0:
        return probe
    params["mag"] = cfg.title_height_um / height
    title = layout.create_cell("TEXT", "Basic", params)
    if probe.cell_index() != title.cell_index():
        layout.delete_cell(probe.cell_index())
    return title


def _place(parent_cell: pya.Cell, child: pya.Cell, x: float, y: float,
           rotation: float = 0.0, mirror: bool = False) -> None:
    parent_cell.insert(pya.DCellInstArray(child.cell_index(),
                                          pya.DCplxTrans(1.0, rotation, mirror, x, y)))


def load_die_inserts(path) -> list:
    """Reads a die-inserts JSON list; returns dicts with absolute 'gds' paths."""
    path = Path(path)
    if not path.is_file():
        raise KcqConfigError(f"Die inserts file '{path}' not found.")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise KcqConfigError(f"Die inserts file '{path}' is not valid JSON: {exc}") from exc
    if not isinstance(data, list):
        raise KcqConfigError(f"Die inserts file '{path}' must contain a JSON list.")
    inserts = []
    for i, entry in enumerate(data):
        if not isinstance(entry, dict) or "gds" not in entry:
            raise KcqConfigError(f"Die inserts file '{path}': entry {i} needs a 'gds' key.")
        gds = Path(entry["gds"])
        if not gds.is_absolute():
            gds = path.parent / gds
        inserts.append({
            "gds": str(gds),
            "x": float(entry.get("x", 0.0)),
            "y": float(entry.get("y", 0.0)),
            "rotation": float(entry.get("rotation", 0.0)),
            "mirror": bool(entry.get("mirror", False)),
        })
    return inserts


def build_die_cell(layout: pya.Layout, frame_cell: pya.Cell, insert_cells: list, name: str) -> pya.Cell:
    """A die: the frame plus each (cell, insert dict) of insert_cells."""
    die = layout.create_cell(name)
    _place(die, frame_cell, 0.0, 0.0)
    for cell_, insert in insert_cells:
        _place(die, cell_, insert["x"], insert["y"], insert["rotation"], insert["mirror"])
    return die


# --------------------------------------------------------------------------
# Wafer
# --------------------------------------------------------------------------

def build_wafer(layout: pya.Layout, settings: WaferSettings, cfg: AssemblyConfig = None) -> WaferResult:
    """Builds the wafer into `layout` and returns its top cell plus stats."""
    if settings.rows < 1 or settings.cols < 1:
        raise KcqConfigError("Matrix size must be at least 1x1.")
    if cfg is None:
        cfg = load_assembly_config(settings.tech_name)
    sample_size = tuple(settings.sample_size_um or cfg.default_sample_size_um)
    die_gap = tuple(settings.die_gap_um or (cfg.default_die_gap_um, cfg.default_die_gap_um))
    rows, cols = settings.rows, settings.cols
    warnings = []

    # Load and validate every input before touching the layout.
    variation = jc.parse_column_variation(settings.column_variation or "1", num_cols=cols)
    if variation is None:
        raise KcqConfigError(f"Invalid column variation '{settings.column_variation}'.")
    positions = jc.load_qubit_positions(settings.positions_json) if settings.positions_json else []
    params_cfg = jc.load_junction_config(settings.params_json) if settings.params_json else {}
    inserts = load_die_inserts(settings.inserts_json) if settings.inserts_json else []
    if positions:
        ensure_library(cfg.tech_name)
        declared = declared_parameters(cfg.tech_name)

    wafer_cell = layout.create_cell(WAFER_CELL_NAME)

    # 1. Sample boundary
    sample = layout.create_cell("sample")
    sw, sh = sample_size
    sample.shapes(layout.layer(cfg.layers["sample"])).insert(pya.DBox(-sw / 2, -sh / 2, sw / 2, sh / 2))
    _place(wafer_cell, sample, 0.0, 0.0)

    # 2. Die cells: frame + inserts (one cell per column, as in the original)
    frame_cell = import_gds_cell(layout, settings.frame_gds)
    insert_cells = [(import_gds_cell(layout, ins["gds"]), ins) for ins in inserts]
    die_cells = [build_die_cell(layout, frame_cell, insert_cells, f"single_die_col{c}")
                 for c in range(1, cols + 1)]

    bbox = die_cells[0].dbbox()
    die_size = (round(bbox.width(), 3), round(bbox.height(), 3))
    if die_size[0] <= 0 or die_size[1] <= 0:
        raise KcqConfigError(f"Die frame '{settings.frame_gds}' is empty.")
    pitch = die_pitch(die_size, die_gap)

    grid_w, grid_h = cols * pitch[0], rows * pitch[1]
    if grid_w > sw or grid_h > sh:
        msg = (f"Die matrix ({grid_w / 1000:g}mm x {grid_h / 1000:g}mm) exceeds the sample size "
               f"({sw / 1000:g}mm x {sh / 1000:g}mm).")
        warnings.append(msg)
        _LOG.warning("build_wafer: %s", msg)

    xs, ys = die_origins(rows, cols, pitch)
    for y in ys:
        for col_idx, x in enumerate(xs, start=1):
            _place(wafer_cell, die_cells[col_idx - 1], x, y)

    # 3. Junctions, placed directly in the wafer cell (per-column sizes)
    junction_count = 0
    if positions:
        cache = JunctionCache(layout)
        for y in ys:
            for col_idx, x in enumerate(xs, start=1):
                junction_count += place_junctions(
                    layout, wafer_cell, positions, params_cfg, origin=(x, y),
                    col_idx=col_idx, num_cols=cols, variation=variation,
                    cfg=cfg, cache=cache, declared=declared)

    # 4. Alignment markers
    marker = (import_gds_cell(layout, settings.marker_gds) if settings.marker_gds
              else _fallback_marker(layout, cfg))
    for mx, my in marker_positions(rows, cols, pitch):
        _place(wafer_cell, marker, mx, my)

    # 5. Header (etch structure + title) and footer (etch structure)
    etch = import_gds_cell(layout, settings.etch_gds) if settings.etch_gds else _fallback_etch(layout, cfg)
    header = layout.create_cell("header")
    _place(header, etch, 0.0, 0.0)
    if settings.title:
        title = _title_cell(layout, settings.title, cfg)
        _place(header, title, -title.dbbox().center().x, cfg.title_offset_y_um)
    footer = layout.create_cell("footer")
    _place(footer, etch, 0.0, 0.0)

    y_offset = max(abs(y) for y in ys) + pitch[1] / 2.0 + cfg.test_structure_margin_um
    _place(wafer_cell, header, 0.0, y_offset)
    _place(wafer_cell, footer, 0.0, -y_offset)

    _LOG.info("build_wafer: %dx%d dies of %gx%g um, pitch %gx%g um, %d junction(s)",
              rows, cols, die_size[0], die_size[1], pitch[0], pitch[1], junction_count)
    return WaferResult(wafer_cell, die_size, pitch, junction_count, warnings)
