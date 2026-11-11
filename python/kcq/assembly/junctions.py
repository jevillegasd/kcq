"""Places Josephson junctions -- any PCell of the technology library, as
named by each parameters-file entry -- from a positioning file + parameters
file, with an optional per-column width sweep; and turns a placed PCell
back into a parameters-file entry (instance_entry).

Each junction is wrapped in a container cell named
`cl<col>_jj_w<width nm>nm_<hash>` (`cl<col>_jj_<pcell>_<hash>` for a PCell
without junction_width_b) holding:
- the PCell instance (mirror_y, then rotation, as in quantum_processor_gds),
- the EBL writefield box (wafer_assembly.json "writefield"),
- the patch pads (wafer_assembly.json "patch_pads_um" on "patch_pad").
Identical junctions share one container cell (see JunctionCache).
"""

import json
import zlib
from dataclasses import dataclass

import pya

from kcq.assembly import junction_config as jc
from kcq.assembly.tech_config import AssemblyConfig, load_assembly_config
from kcq.utils.errors import KcqConfigError

WIDTH_B = "junction_width_b"
WIDTH_T = "junction_width_t"
_TYPE_LAYER = pya.PCellParameterDeclaration.TypeLayer
_SHAPE_CLASSES = frozenset({"DBox", "DPath", "DPolygon", "DSimplePolygon", "DPoint", "DVector",
                            "DEdge", "DText"})


def ensure_library(tech_name: str = "kcq") -> None:
    """Registers tech_name's PCell/fixed-cell libraries unless already
    registered -- re-registering would replace a library that open layouts
    may be using."""
    if pya.Library.library_by_name(tech_name, tech_name) is None:
        from kcq.utils import pcell_loader
        pcell_loader.register_library(tech_name)


def declared_parameters(lib_name: str = "kcq") -> dict:
    """{pcell_name: {parameter name: (type, default)}} for every PCell of
    lib_name. The library must already be registered (kcq.utils.pcell_loader)."""
    lib = pya.Library.library_by_name(lib_name, lib_name)
    if lib is None:
        raise KcqConfigError(f"Library '{lib_name}' is not registered (see kcq.utils.pcell_loader).")
    result = {}
    for name in lib.layout().pcell_names():
        decl = lib.layout().pcell_declaration(name)
        if decl is not None:
            result[name] = {p.name: (p.type, p.default) for p in decl.get_parameters()}
    return result


# --------------------------------------------------------------------------
# Parameter values <-> JSON
# --------------------------------------------------------------------------

def encode_value(value):
    """JSON form of a PCell parameter value: layers as "layer/datatype",
    shapes as {"shape": class name, "value": string}."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, pya.LayerInfo):
        return value.to_s()
    if isinstance(value, (list, tuple)):
        return [encode_value(v) for v in value]
    cls = type(value).__name__
    if cls in _SHAPE_CLASSES:
        return {"shape": cls, "value": value.to_s()}
    raise KcqConfigError(f"Cannot save a PCell parameter value of type {cls}.")


def decode_value(value, ptype, where: str = "parameter"):
    """PCell parameter value from its JSON form (see encode_value)."""
    if ptype == _TYPE_LAYER:
        if isinstance(value, pya.LayerInfo):
            return value
        if isinstance(value, str) and value.strip():
            return pya.LayerInfo.from_string(value)
        if isinstance(value, (list, tuple)) and len(value) == 2:
            return pya.LayerInfo(int(value[0]), int(value[1]))
        raise KcqConfigError(f"{where}: invalid layer {value!r} (expected \"layer/datatype\").")
    if isinstance(value, dict) and set(value) == {"shape", "value"}:
        if value["shape"] not in _SHAPE_CLASSES:
            raise KcqConfigError(f"{where}: unknown shape type '{value['shape']}'.")
        return getattr(pya, value["shape"]).from_s(str(value["value"]))
    return value


# --------------------------------------------------------------------------
# Parameters-file entry -> PCell
# --------------------------------------------------------------------------

@dataclass
class KcqJunction:
    pcell_name: str
    params: dict  # PCell parameters (pya values)
    rotation: float = 0.0
    mirror_y: bool = False
    width_b: float = None  # um; None if the PCell has no junction_width_b


def _number(value, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise KcqConfigError(f"{where} must be a number, got {value!r}.")
    return float(value)


def to_kcq_junction(entry: dict, declared: dict, col_idx: int = 1, num_cols: int = 1,
                    variation=None) -> KcqJunction:
    """PCell + parameters of a parameters-file entry, for die column col_idx
    (1-based) of num_cols under `variation` (from parse_column_variation).

    The sweep sets junction_width_b and shifts junction_width_t by the same
    amount (the top finger keeps its extra width). `declared` is
    declared_parameters()."""
    name = entry["pcell"]
    spec = declared.get(name)
    if spec is None:
        raise KcqConfigError(f"PCell '{name}' is not in the technology library (available: "
                             f"{', '.join(sorted(declared)) or 'none'}).")
    raw = entry.get("parameters", {})
    unknown = sorted(set(raw) - set(spec))
    if unknown:
        raise KcqConfigError(f"PCell '{name}' has no parameter(s): {', '.join(unknown)}.")
    params = {k: decode_value(v, spec[k][0], f"PCell '{name}' parameter '{k}'") for k, v in raw.items()}

    width_b = None
    if WIDTH_B in spec:
        base_b = _number(params.get(WIDTH_B, spec[WIDTH_B][1]), f"PCell '{name}' {WIDTH_B}")
        width_b = jc.compute_column_width(base_b, col_idx, num_cols, variation)
        if width_b != base_b:
            params[WIDTH_B] = width_b
            if WIDTH_T in spec:
                base_t = _number(params.get(WIDTH_T, spec[WIDTH_T][1]), f"PCell '{name}' {WIDTH_T}")
                params[WIDTH_T] = round(base_t + width_b - base_b, 4)

    return KcqJunction(name, params, float(entry.get("rotation", 0.0)),
                       bool(entry.get("mirror_y", False)), width_b)


# --------------------------------------------------------------------------
# Placed PCell -> parameters-file entry
# --------------------------------------------------------------------------

def instance_entry(inst: pya.Instance, lib_name: str = "kcq") -> dict:
    """Parameters-file entry (pcell, parameters, rotation, mirror_y) of a
    placed PCell instance of lib_name -- or of the single PCell instance
    inside a selected cell instance, such as a junction container placed by
    Place Junctions. Rotation and mirror are those of the instance in its
    parent cell."""
    layout = inst.layout()
    target, trans = inst, inst.dcplx_trans
    if not inst.is_pcell():
        children = [c for c in layout.cell(inst.cell_index).each_inst() if c.is_pcell()]
        if len(children) != 1:
            raise KcqConfigError("Select a PCell instance, or a cell instance holding exactly one "
                                 "PCell instance (such as a junction placed by Place Junctions).")
        target = children[0]
        trans = trans * target.dcplx_trans

    cell = layout.cell(target.cell_index)
    found_lib = cell.library().name() if cell.is_library_cell() and cell.library() else None
    decl = target.pcell_declaration()
    if found_lib != lib_name:
        where = f"library '{found_lib}'" if found_lib else "this layout, not a library"
        raise KcqConfigError(f"PCell '{decl.name()}' comes from {where}; only PCells of the "
                             f"'{lib_name}' library can be saved.")
    if abs(trans.mag - 1.0) > 1e-9:
        raise KcqConfigError(f"The instance is magnified (x{trans.mag:g}); only rotation and "
                             "mirror can be saved.")

    params = {k: encode_value(v) for k, v in target.pcell_parameters_by_name().items()}
    return {
        "pcell": decl.name(),
        "parameters": params,
        "rotation": round(trans.angle % 360.0, 6) + 0.0,
        "mirror_y": bool(trans.is_mirror()),
    }


# --------------------------------------------------------------------------
# Placement
# --------------------------------------------------------------------------

def _cache_key(junction: KcqJunction, col_idx: int) -> tuple:
    """Hashable, process-independent identity of a junction container."""
    params = json.dumps({k: encode_value(v) for k, v in junction.params.items()}, sort_keys=True)
    return (col_idx, junction.pcell_name, params, junction.rotation, junction.mirror_y)


class JunctionCache:
    """Per-layout cache of junction container cells, shared across dies so
    identical junctions (same column + parameters) reuse one cell."""

    def __init__(self, layout: pya.Layout):
        self.layout = layout
        self._cells = {}

    def key(self, junction: KcqJunction, col_idx: int) -> tuple:
        return _cache_key(junction, col_idx)

    def get(self, key):
        return self._cells.get(key)

    def put(self, key, cell: pya.Cell):
        self._cells[key] = cell


def junction_cell(layout: pya.Layout, junction: KcqJunction, col_idx: int,
                  cfg: AssemblyConfig, cache: JunctionCache = None) -> pya.Cell:
    """Container cell for one junction (created once per distinct junction)."""
    key = None
    if cache is not None:
        key = cache.key(junction, col_idx)
        cached = cache.get(key)
        if cached is not None:
            return cached

    pcell = layout.create_cell(junction.pcell_name, cfg.tech_name, junction.params)
    if pcell is None:
        raise KcqConfigError(
            f"Could not create PCell '{junction.pcell_name}' from library '{cfg.tech_name}'. "
            f"The library is only visible to layouts whose technology is '{cfg.tech_name}' "
            f"(this layout's technology: '{layout.technology_name}').")

    digest = zlib.crc32(repr(key or _cache_key(junction, col_idx)).encode()) & 0xFFFF
    if junction.width_b is not None:
        label = f"w{int(round(junction.width_b * 1000))}nm"
    else:
        label = junction.pcell_name
    container = layout.create_cell(f"cl{col_idx}_jj_{label}_{digest:04x}")

    trans = pya.DCplxTrans(1.0, junction.rotation, junction.mirror_y, 0.0, 0.0)
    container.insert(pya.DCellInstArray(pcell.cell_index(), trans))

    half = cfg.writefield_size_um / 2.0
    container.shapes(layout.layer(cfg.layers["writefield"])).insert(pya.DBox(-half, -half, half, half))
    pad_shapes = container.shapes(layout.layer(cfg.layers["patch_pad"]))
    for x1, y1, x2, y2 in cfg.patch_pads_um:
        pad_shapes.insert(pya.DBox(x1, y1, x2, y2))

    if cache is not None:
        cache.put(key, container)
    return container


def place_junctions(layout: pya.Layout, parent_cell: pya.Cell, positions: list, params_cfg: dict,
                    origin=(0.0, 0.0), col_idx: int = 1, num_cols: int = 1, variation=None,
                    cfg: AssemblyConfig = None, cache: JunctionCache = None,
                    declared: dict = None) -> int:
    """Places one junction per positioning entry into parent_cell at
    origin + entry position, sized for die column col_idx (1-based) of
    num_cols under `variation` (from parse_column_variation). Returns the
    number of junctions placed."""
    if cfg is None:
        cfg = load_assembly_config(layout.technology_name or "kcq")
    if declared is None:
        declared = declared_parameters(cfg.tech_name)
    if cache is None:
        cache = JunctionCache(layout)

    ox, oy = origin
    for entry in positions:
        number = entry.get("josephson_junction_number")
        params_entry = jc.resolve_entry(params_cfg, entry.get("qubit_number"), number)
        try:
            junction = to_kcq_junction(params_entry, declared, col_idx, num_cols, variation)
        except KcqConfigError as exc:
            raise KcqConfigError(f"Junction {number}: {exc}") from exc
        container = junction_cell(layout, junction, col_idx, cfg, cache)

        x, y = jc.entry_position(entry)
        parent_cell.insert(pya.DCellInstArray(container.cell_index(), pya.DTrans(ox + x, oy + y)))
    return len(positions)


def column_indices(x_positions, tolerance_um: float = 1.0) -> list:
    """1-based column index for each x position: unique x values (within
    tolerance) sorted left to right. Used by the Place Junctions macro to
    derive the column of each selected die instance."""
    unique = []
    for x in sorted(x_positions):
        if not unique or x - unique[-1] > tolerance_um:
            unique.append(x)
    result = []
    for x in x_positions:
        result.append(1 + min(range(len(unique)), key=lambda i: abs(unique[i] - x)))
    return result
