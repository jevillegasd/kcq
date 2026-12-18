"""Coplanar waveguide (CPW) synthesis.

Turns a waypoint list into trace metal, gap-keepout, and ground-clearance
Region geometry, sized entirely from the named cpw type's parameters in
the active technology's waveguides.xml (kcq.utils.xml_parser) -- no
trace width, gap width, clearance, or bend radius is ever a Python
literal here.
"""

import pya

from kcq.geometry import curves
from kcq.utils import xml_parser
from kcq.utils.errors import KcqConfigError
from kcq.utils.log import get_logger

_LOG = get_logger(__name__)


def parse_layer_spec(spec: str):
    """Parses a 'layer/datatype' string (e.g. "1/0", from waveguides.xml)
    into a (layer, datatype) int pair."""
    try:
        layer_str, datatype_str = spec.split("/")
        return int(layer_str), int(datatype_str)
    except (ValueError, AttributeError) as exc:
        raise KcqConfigError(
            f"invalid layer spec '{spec}', expected 'layer/datatype' (e.g. '1/0')"
        ) from exc


def path_regions(centerline, params: dict, dbu: float):
    """(metal, envelope) Regions of a CPW along a dense centerline: the
    trace core, and the trace + both gaps. Both ends are flush, which in
    kcq's negative convention is a short to ground."""
    trace_width = params["trace_width"]
    metal = _path_region(centerline, trace_width, dbu)
    envelope = _path_region(centerline, trace_width + 2.0 * params["gap_width"], dbu)
    return metal, envelope


def insert_cpw_geometry(cell: pya.Cell, layout: pya.Layout, params: dict,
                         metal: pya.Region, envelope: pya.Region,
                         clearance: pya.Region = None) -> None:
    """Writes CPW-style geometry to params' layers: metal on `layer`,
    (envelope - metal) on `gap_layer`, and `clearance` on
    `clearance_layer` -- by default the envelope grown by ground_clearance
    on every side.

    Composite components (T-junctions, coupler pads) must union all their
    metal and all their envelopes *before* calling this, so that one part's
    gap never etches into another part's metal."""
    metal = metal.merged()
    envelope = envelope.merged()
    if clearance is None:
        clearance = envelope.sized(int(round(params["ground_clearance"] / layout.dbu)))

    regions_by_layer = {}
    for spec, region in ((params["layer"], metal), (params["gap_layer"], envelope - metal),
                          (params["clearance_layer"], clearance)):
        li = layout.layer(*parse_layer_spec(spec))
        regions_by_layer[li] = regions_by_layer[li] + region if li in regions_by_layer else region
    for li, region in regions_by_layer.items():
        region.merge()
        cell.shapes(li).insert(region)


def _path_region(centerline, width: float, dbu: float) -> pya.Region:
    region = pya.Region(pya.DPath(centerline, width).to_itype(dbu))
    region.merge()
    return region


class CPW:
    """A coplanar waveguide routed along `waypoints`, synthesized entirely
    from cpw_name's parameters in tech_name's waveguides.xml.
    """

    def __init__(self, tech_name: str, cpw_name: str, waypoints):
        if len(waypoints) < 2:
            raise KcqConfigError("CPW requires at least 2 waypoints")
        self.tech_name = tech_name
        self.cpw_name = cpw_name
        self.waypoints = list(waypoints)
        self.params = xml_parser.get_cpw_params(tech_name, cpw_name)

    def smoothed_centerline(self):
        """The trace centerline as a dense point list, with bends applied
        per the technology's bend_radius_default/bend_style."""
        return curves.round_polyline(
            self.waypoints,
            self.params["bend_radius_default"],
            style=self.params["bend_style"],
        )

    def build(self, cell: pya.Cell, layout: pya.Layout) -> None:
        """Builds and inserts the trace, gap, and clearance Regions (see
        doc/readme.html, "Layers and the default technology" for the
        gap-minus-core convention). Regions sharing a layer index (e.g.
        clearance_layer == gap_layer) are merged first so area isn't
        double-counted."""
        centerline = self.smoothed_centerline()
        metal, envelope = path_regions(centerline, self.params, layout.dbu)
        # Flush-ended clearance: a routed segment's clearance stops at its
        # pins, like its metal, so chained segments don't overlap.
        clearance = _path_region(centerline, self.params["trace_width"] + 2.0 * (
            self.params["gap_width"] + self.params["ground_clearance"]), layout.dbu)
        insert_cpw_geometry(cell, layout, self.params, metal, envelope, clearance)

        _LOG.info(
            "CPW '%s' (tech='%s'): %d waypoints, trace_width=%.3f, gap_width=%.3f, "
            "ground_clearance=%.3f",
            self.cpw_name, self.tech_name, len(self.waypoints), self.params["trace_width"],
            self.params["gap_width"], self.params["ground_clearance"],
        )
