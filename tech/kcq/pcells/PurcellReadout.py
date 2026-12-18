"""PurcellReadout PCell: a quarter-wave readout resonator coupled through
a hammer coupler to a dedicated quarter-wave Purcell filter, which a
hugger coupler ties to a feed-line section (F. Swiadek, PhD thesis,
Fig. 2.29). Lengths follow the thesis's names: Lpf, Lpfg (filter), Lrr,
Lrrg (readout resonator). Layout and length conventions:
kcq.geometry.purcell_readout; usage: doc/readme.html, "The component
library"; theory: doc/purcell_filter_design.md.

Pins: F1/F2 at the feed-line section's ends (or F at the feed stub's end
when feedline_length is 0), and Q at the readout resonator's open end,
to be routed to a qubit coupler.

Editable paths: readout_path and filter_path are guiding shapes, edited
in KLayout like a Waveguide's path. They run from each tap to its shorted
end. While custom_paths is off they show the automatic meander, and
editing either one turns custom_paths on. With custom_paths on, both
tails follow the paths. The first point stays on its tap and the last
segment is trimmed or extended so each length stays Lrrg / Lpfg
(kcq.geometry.purcell_readout.fit_path). Turning custom_paths off
returns to the meander.
"""

import pya

from kcq.geometry import cpw, pins
from kcq.geometry import purcell_readout as layout_builder
from kcq.utils import metadata, xml_parser
from kcq.utils.log import get_logger

_LOG = get_logger(__name__)

_LENGTH_PARAMS = ("l_pf", "l_pfg", "l_rr", "l_rrg")
_NON_NEGATIVE_PARAMS = (
    "bend_radius", "meander_run", "meander_pitch", "hammer_pad_size", "hammer_pad_width",
    "hammer_pad_gap", "hugger_pad_length", "hugger_pad_width", "hugger_pad_gap",
    "hugger_wrap_width", "coupler_lead_length", "tap_length", "feed_stub_length",
    "feedline_length",
)
_PATH_WIDTH = 1.0  # display width of the guiding paths (UX only, not geometry)


def _points(shape):
    """Waypoints of a TypeShape parameter value (a DPath), or []."""
    if shape is None or not hasattr(shape, "each_point"):
        return []
    return [pya.DPoint(p.x, p.y) for p in shape.each_point()]


def _signature(points):
    return ";".join(f"{p.x:.4f},{p.y:.4f}" for p in points)


class PurcellReadout(pya.PCellDeclarationHelper):

    def __init__(self):
        super().__init__()
        defaults = layout_builder.PurcellReadoutSpec(resonator={}, feedline={})

        self.param("tech_name", self.TypeString, "Technology", default="kcq")
        self.param("cpw_name", self.TypeString,
                   "CPW flavor of the resonator and filter", default="resonator")
        self.param("feed_cpw_name", self.TypeString,
                   "CPW flavor of the feed-line section", default="feedline")

        self.param("l_pf", self.TypeDouble,
                   "Lpf: hugger reference plane to filter tap [um]", default=defaults.l_pf)
        self.param("l_pfg", self.TypeDouble,
                   "Lpfg: filter tap to shorted end [um]", default=defaults.l_pfg)
        self.param("l_rr", self.TypeDouble,
                   "Lrr: readout tap to pin Q, toward the qubit [um]", default=defaults.l_rr)
        self.param("l_rrg", self.TypeDouble,
                   "Lrrg: readout tap to shorted end [um]", default=defaults.l_rrg)

        self.param("bend_radius", self.TypeDouble,
                   "Meander bend radius [um]; 0 = the CPW's default", default=0.0)
        self.param("meander_run", self.TypeDouble,
                   "Meander run length [um]", default=defaults.meander_run)
        self.param("meander_pitch", self.TypeDouble,
                   "Meander pitch [um]; 0 = the smallest that fits", default=0.0)

        self.param("hammer_pad_size", self.TypeDouble,
                   "Hammer pad size s_ha [um] (sets J)", default=defaults.hammer_pad_size)
        self.param("hammer_pad_width", self.TypeDouble,
                   "Hammer pad width w_ha [um]; 0 = sqrt(10 * s_ha)", default=0.0)
        self.param("hammer_pad_gap", self.TypeDouble,
                   "Hammer pad-to-pad gap [um]; 0 = the CPW gap", default=0.0)
        self.param("hugger_pad_length", self.TypeDouble,
                   "Hugger inner pad length w_hu [um] (sets kappa_p)",
                   default=defaults.hugger_pad_length)
        self.param("hugger_pad_width", self.TypeDouble,
                   "Hugger inner pad width s_hu [um]; 0 = 3.2 * sqrt(w_hu - 10)", default=0.0)
        self.param("hugger_pad_gap", self.TypeDouble,
                   "Hugger pad gap [um]; 0 = the CPW gap", default=0.0)
        self.param("hugger_wrap_width", self.TypeDouble,
                   "Hugger C arm width [um]; 0 = the CPW trace width", default=0.0)

        self.param("coupler_lead_length", self.TypeDouble,
                   "Lead length inside each coupler [um]", default=defaults.coupler_lead_length)
        self.param("tap_length", self.TypeDouble,
                   "T-junction stub from each resonator to the hammer [um]",
                   default=defaults.tap_length)
        self.param("feed_stub_length", self.TypeDouble,
                   "Stub from the feed line to the hugger [um]", default=defaults.feed_stub_length)
        self.param("feedline_length", self.TypeDouble,
                   "Feed-line section length [um]; 0 = none, pin F at the stub instead",
                   default=defaults.feedline_length)

        self.param("custom_paths", self.TypeBoolean,
                   "Route along the edited paths (set when you edit a path; off = meander)",
                   default=False)
        self.param("readout_path", self.TypeShape,
                   "Readout resonator path, tap to shorted end (length kept at Lrrg)",
                   default=pya.DPath([], _PATH_WIDTH))
        self.param("filter_path", self.TypeShape,
                   "Purcell filter path, tap to shorted end (length kept at Lpfg)",
                   default=pya.DPath([], _PATH_WIDTH))
        # Last paths written by coerce_parameters_impl: a path that differs
        # from them was edited by the user.
        self.param("readout_path_written", self.TypeString, "", default="", hidden=True)
        self.param("filter_path_written", self.TypeString, "", default="", hidden=True)

    def display_text_impl(self):
        return (f"PurcellReadout(Lpf={self.l_pf:.0f}, Lpfg={self.l_pfg:.0f}, "
                f"Lrr={self.l_rr:.0f}, Lrrg={self.l_rrg:.0f}um)")

    def coerce_parameters_impl(self):
        self.tech_name = str(self.tech_name).strip() or "kcq"
        self.cpw_name = str(self.cpw_name).strip() or "resonator"
        self.feed_cpw_name = str(self.feed_cpw_name).strip() or "feedline"
        for name in _LENGTH_PARAMS:
            setattr(self, name, max(1.0, float(getattr(self, name))))
        for name in _NON_NEGATIVE_PARAMS:
            setattr(self, name, max(0.0, float(getattr(self, name))))
        self._sync_paths()

    def _sync_paths(self):
        """Keeps the guiding paths showing the route actually drawn: the
        meander while custom_paths is off, the length-fitted edited paths
        while it is on. A path that differs from what was last written
        here was edited by the user, which turns custom_paths on."""
        readout, filtr = _points(self.readout_path), _points(self.filter_path)
        if not self.custom_paths and (
                (self.readout_path_written and readout
                 and _signature(readout) != self.readout_path_written)
                or (self.filter_path_written and filtr
                    and _signature(filtr) != self.filter_path_written)):
            self.custom_paths = True
        try:
            geometry = layout_builder.build(self._spec(), self.layout.dbu)
        except Exception as exc:  # shown again by produce_impl; keep the user's edit meanwhile
            _LOG.warning("PurcellReadout: %s", exc)
            return
        for name in ("readout", "filter"):
            points = geometry.paths[name]
            setattr(self, f"{name}_path", pya.DPath(points, _PATH_WIDTH))
            setattr(self, f"{name}_path_written", _signature(points))

    def _spec(self):
        resonator = xml_parser.get_cpw_params(self.tech_name, self.cpw_name)
        feedline = xml_parser.get_cpw_params(self.tech_name, self.feed_cpw_name)
        values = {name: getattr(self, name) for name in _LENGTH_PARAMS + _NON_NEGATIVE_PARAMS}
        if self.custom_paths:
            values["readout_path"] = _points(self.readout_path) or None
            values["filter_path"] = _points(self.filter_path) or None
        return layout_builder.PurcellReadoutSpec(resonator=resonator, feedline=feedline, **values)

    def produce_impl(self):
        resonator = xml_parser.get_cpw_params(self.tech_name, self.cpw_name)
        values = {name: getattr(self, name) for name in _LENGTH_PARAMS + _NON_NEGATIVE_PARAMS}
        geometry = layout_builder.build(self._spec(), self.layout.dbu)

        cpw.insert_cpw_geometry(self.cell, self.layout, resonator, geometry.metal,
                                geometry.envelope)
        trace_layer, _ = cpw.parse_layer_spec(resonator["layer"])
        for pin in geometry.pins:
            pins.add_pin(self.cell, self.layout, pin.name, pin.position, pin.angle_deg,
                         pin.width, trace_layer, core_width=pin.core_width)

        record = dict(values, cpw_name=self.cpw_name, feed_cpw_name=self.feed_cpw_name)
        if self.custom_paths:  # meander-only cells keep their earlier metadata id
            record.update({f"{name}_path": [[round(p.x, 4), round(p.y, 4)] for p in points]
                           for name, points in geometry.paths.items()}, custom_paths=True)
        metadata.attach_pointer(self.cell, self.layout, "purcell_readout", record)
