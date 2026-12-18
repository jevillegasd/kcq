"""HammerCoupler PCell: two identical rectangular pads facing each other
across a narrow gap, each fed by a short CPW lead -- the symmetric
coupling capacitor between a readout resonator and its Purcell filter.
Geometry in kcq.geometry.couplers.hammer; see doc/readme.html, "The
component library", and doc/purcell_filter_design.md.
"""

import pya

from kcq.geometry import couplers, cpw, pins
from kcq.utils import xml_parser


class HammerCoupler(pya.PCellDeclarationHelper):

    def __init__(self):
        super().__init__()
        self.param("cpw_name", self.TypeString,
                   "Waveguide flavor of the leads (waveguides.xml <cpw name=...>)",
                   default="resonator")
        self.param("tech_name", self.TypeString,
                   "Technology whose waveguides.xml sizes the leads", default="kcq")
        self.param("pad_size", self.TypeDouble,
                   "Pad size s_ha, across the line [um]", default=30.0)
        self.param("pad_width", self.TypeDouble,
                   "Pad width w_ha, along the line [um]; 0 = sqrt(10 * pad_size)", default=0.0)
        self.param("pad_gap", self.TypeDouble,
                   "Pad-to-pad gap [um]; 0 = the CPW gap width", default=0.0)
        self.param("lead_length", self.TypeDouble,
                   "CPW lead length from each pad to its pin [um]", default=20.0)

    def display_text_impl(self):
        return f"HammerCoupler(s_ha={self.pad_size:.1f}um)"

    def coerce_parameters_impl(self):
        self.cpw_name = str(self.cpw_name).strip() or "resonator"
        self.tech_name = str(self.tech_name).strip() or "kcq"
        self.pad_size = max(0.1, float(self.pad_size))
        self.pad_width = max(0.0, float(self.pad_width))
        self.pad_gap = max(0.0, float(self.pad_gap))
        self.lead_length = max(0.0, float(self.lead_length))

    def produce_impl(self):
        params = xml_parser.get_cpw_params(self.tech_name, self.cpw_name)
        geometry = couplers.hammer(
            params["trace_width"], params["gap_width"], self.pad_size,
            self.pad_width or couplers.hammer_pad_width(self.pad_size),
            self.pad_gap or params["gap_width"], self.lead_length, self.layout.dbu)
        cpw.insert_cpw_geometry(self.cell, self.layout, params, geometry.metal, geometry.envelope)
        trace_layer, _ = cpw.parse_layer_spec(params["layer"])
        width = params["trace_width"] + 2.0 * params["gap_width"]
        for pin in geometry.pins:
            pins.add_pin(self.cell, self.layout, pin.name, pin.position, pin.angle_deg, width,
                         trace_layer, core_width=params["trace_width"])
