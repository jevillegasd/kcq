"""Waveguide PCell: a placeable CPW segment, built from
kcq.geometry.cpw.CPW. See doc/readme.html, "The component library"
for params and usage.
"""

import math

import pya

from kcq.geometry import cpw, pins
from kcq.utils.errors import KcqConfigError
from kcq.utils.log import get_logger

_LOG = get_logger(__name__)


class Waveguide(pya.PCellDeclarationHelper):

    def __init__(self):
        super().__init__()
        self.param("path", self.TypeShape, "Path",
                   default=pya.DPath([pya.DPoint(0.0, 0.0), pya.DPoint(200.0, 0.0)], 1.0))
        self.param("cpw_name", self.TypeString,
                   "Waveguide flavor (waveguides.xml <cpw name=...>)", default="feedline")
        self.param("tech_name", self.TypeString,
                   "Technology whose waveguides.xml sizes this waveguide", default="kcq")
        self.param("term1", self.TypeDouble,
                   "Open end at path start: gap extension past the trace [um] (0 = shorted)",
                   default=0.0)
        self.param("term2", self.TypeDouble,
                   "Open end at path end: gap extension past the trace [um] (0 = shorted)",
                   default=0.0)

    def display_text_impl(self):
        return f"Waveguide({self.cpw_name})"

    def coerce_parameters_impl(self):
        self.cpw_name = str(self.cpw_name).strip() or "feedline"
        self.tech_name = str(self.tech_name).strip() or "kcq"
        self.term1 = max(0.0, float(self.term1 or 0.0))
        self.term2 = max(0.0, float(self.term2 or 0.0))

    def produce_impl(self):
        waypoints = list(self.path.each_point())
        if len(waypoints) < 2:
            raise KcqConfigError("Waveguide: path needs at least 2 points")

        waveguide = cpw.CPW(self.tech_name, self.cpw_name, waypoints)
        term1 = max(0.0, float(self.term1 or 0.0))
        term2 = max(0.0, float(self.term2 or 0.0))
        if term1 > 0.0 or term2 > 0.0:
            self._build_open_ended(waveguide, term1, term2)
        else:
            waveguide.build(self.cell, self.layout)

        centerline = waveguide.smoothed_centerline()
        core_width = waveguide.params["trace_width"]
        width = core_width + 2.0 * waveguide.params["gap_width"]
        trace_layer, _ = cpw.parse_layer_spec(waveguide.params["layer"])
        self._add_end_pin("P1", centerline[0], centerline[1], width, trace_layer, core_width)
        self._add_end_pin("P2", centerline[-1], centerline[-2], width, trace_layer, core_width)

    def _build_open_ended(self, waveguide, term1, term2):
        """Like CPW.build, but the gap (and clearance) run term1/term2 um
        past the trace at the start/end, so that end is open instead of
        shorted to ground."""
        params = waveguide.params
        dbu = self.layout.dbu
        centerline = waveguide.smoothed_centerline()
        metal, _ = cpw.path_regions(centerline, params, dbu)
        envelope_width = params["trace_width"] + 2.0 * params["gap_width"]
        clearance_width = envelope_width + 2.0 * params["ground_clearance"]
        envelope = pya.Region(
            pya.DPath(centerline, envelope_width, term1, term2).to_itype(dbu)).merged()
        clearance = pya.Region(
            pya.DPath(centerline, clearance_width, term1, term2).to_itype(dbu)).merged()
        cpw.insert_cpw_geometry(self.cell, self.layout, params, metal, envelope, clearance)

    def _add_end_pin(self, name, end_point, next_point, width, layer_num, core_width):
        angle_deg = math.degrees(math.atan2(end_point.y - next_point.y, end_point.x - next_point.x))
        pins.add_pin(self.cell, self.layout, name, end_point, angle_deg, width, layer_num,
                     core_width=core_width)
