"""HuggerCoupler PCell: a rectangular inner pad wrapped on three sides by
a C-shaped outer pad -- the asymmetric coupling capacitor between a
Purcell filter (outer pad, pin P1) and the feed line (inner pad, pin P2).
Geometry in kcq.geometry.couplers.hugger; see doc/readme.html, "The
component library", and doc/purcell_filter_design.md.
"""

import pya

from kcq.geometry import couplers, cpw, pins
from kcq.utils import xml_parser


class HuggerCoupler(pya.PCellDeclarationHelper):

    def __init__(self):
        super().__init__()
        self.param("cpw_name", self.TypeString,
                   "Waveguide flavor of the leads (waveguides.xml <cpw name=...>)",
                   default="resonator")
        self.param("tech_name", self.TypeString,
                   "Technology whose waveguides.xml sizes the leads", default="kcq")
        self.param("pad_length", self.TypeDouble,
                   "Inner pad length w_hu, across the line [um]", default=200.0)
        self.param("pad_width", self.TypeDouble,
                   "Inner pad width s_hu, along the line [um]; 0 = 3.2 * sqrt(pad_length - 10)",
                   default=0.0)
        self.param("pad_gap", self.TypeDouble,
                   "Gap between the inner pad and the C [um]; 0 = the CPW gap width", default=0.0)
        self.param("wrap_width", self.TypeDouble,
                   "Arm width of the C-shaped outer pad [um]; 0 = the CPW trace width",
                   default=0.0)
        self.param("lead_length", self.TypeDouble,
                   "CPW lead length from each pad to its pin [um]", default=20.0)

    def display_text_impl(self):
        return f"HuggerCoupler(w_hu={self.pad_length:.1f}um)"

    def coerce_parameters_impl(self):
        self.cpw_name = str(self.cpw_name).strip() or "resonator"
        self.tech_name = str(self.tech_name).strip() or "kcq"
        self.pad_length = max(0.1, float(self.pad_length))
        self.pad_width = max(0.0, float(self.pad_width))
        self.pad_gap = max(0.0, float(self.pad_gap))
        self.wrap_width = max(0.0, float(self.wrap_width))
        self.lead_length = max(0.0, float(self.lead_length))

    def produce_impl(self):
        params = xml_parser.get_cpw_params(self.tech_name, self.cpw_name)
        geometry = couplers.hugger(
            params["trace_width"], params["gap_width"], self.pad_length,
            self.pad_width or couplers.hugger_pad_width(self.pad_length),
            self.pad_gap or params["gap_width"], self.wrap_width or params["trace_width"],
            self.lead_length, self.layout.dbu)
        cpw.insert_cpw_geometry(self.cell, self.layout, params, geometry.metal, geometry.envelope)
        trace_layer, _ = cpw.parse_layer_spec(params["layer"])
        width = params["trace_width"] + 2.0 * params["gap_width"]
        for pin in geometry.pins:
            pins.add_pin(self.cell, self.layout, pin.name, pin.position, pin.angle_deg, width,
                         trace_layer, core_width=params["trace_width"])
