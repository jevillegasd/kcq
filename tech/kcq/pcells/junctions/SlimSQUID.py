"""SlimSQUID PCell: a SQUID built from two SlimJJ junction PCell instances.

Replicates the `squid*_slimJJ` cells of the qf04h007 slimJJ fab layout: two slim
junctions `squid_spacing` apart along x, both rotated by `junction_angle`
(-45 deg there), junction 1 at +x and junction 2 at -x. The cell origin is the
midpoint between the two junction points. The SQUID loop itself is closed by the
qubit's base metal, as in the reference layout; this cell only draws the
junctions, their lead openings and patches.

Built like ManhattanSQUID: every SlimJJ parameter is forwarded, except the
junction finger width, which is set per junction (`width_jj_1`, `width_jj_2`)
for an asymmetric SQUID. Doc: readme.html, section "SlimSQUID".
"""

import pya

# Library of this PCell and its SlimJJ sub-instances (see ManhattanSQUID.py).
_LIBRARY_NAME = "kcq"

_SLIMJJ_PARAM_NAMES = [
    "l_layer", "opening_layer", "patch_layer", "width_cross", "lead_width_min", "lead_split",
    "finger_length", "overshoot", "draw_opening", "opening_width", "opening_far",
    "opening_near_cross", "opening_near_jj", "draw_patch", "patch_style", "patch_outer",
    "patch_along", "patch_across", "patch_side_offset", "patch_radius",
    "patch_angle", "patch_pivot", "patch_mirror",
]


class SlimSQUID(pya.PCellDeclarationHelper):

    def __init__(self):
        super(SlimSQUID, self).__init__()
        self.param("l_layer", self.TypeLayer, "Junction layer", default=pya.LayerInfo(2, 0))
        self.param("opening_layer", self.TypeLayer, "Lead opening layer (base metal)",
                   default=pya.LayerInfo(1, 0))
        self.param("patch_layer", self.TypeLayer, "Patch layer", default=pya.LayerInfo(3, 0))

        self.param("width_jj_1", self.TypeDouble, "Junction 1 (+x) finger width", default=0.2, unit="μm")
        self.param("width_jj_2", self.TypeDouble, "Junction 2 (-x) finger width", default=0.175, unit="μm")
        self.param("squid_spacing", self.TypeDouble, "Junction spacing", default=50.0, unit="μm")
        self.param("junction_angle", self.TypeDouble, "Junction rotation", default=-45.0, unit="deg")

        self.param("width_cross", self.TypeDouble, "Cross finger width (drawn)", default=0.274, unit="μm")
        self.param("lead_width_min", self.TypeDouble, "Junction finger min. width below the split",
                   default=0.253, unit="μm")
        self.param("lead_split", self.TypeDouble, "Junction finger narrow length (below crossing)",
                   default=2.0, unit="μm")
        self.param("finger_length", self.TypeDouble, "Finger length (crossing to lead end)",
                   default=10.324, unit="μm")
        self.param("overshoot", self.TypeDouble, "Finger overshoot past the crossing", default=3.0, unit="μm")

        self.param("draw_opening", self.TypeBoolean, "Draw lead openings", default=True)
        self.param("opening_width", self.TypeDouble, "Lead opening width", default=1.5, unit="μm")
        self.param("opening_far", self.TypeDouble, "Lead opening far end (from crossing)",
                   default=10.0, unit="μm")
        self.param("opening_near_cross", self.TypeDouble, "Cross lead opening near end",
                   default=3.55, unit="μm")
        self.param("opening_near_jj", self.TypeDouble, "Junction lead opening near end",
                   default=3.385, unit="μm")

        self.param("draw_patch", self.TypeBoolean, "Draw patches", default=True)
        self.param("patch_style", self.TypeList, "Patch placement",
                   choices=[("Offset to the outer side", 0), ("Centred on the lead (straight)", 1)],
                   default=0)
        self.param("patch_outer", self.TypeDouble, "Patch outer edge (from crossing)",
                   default=12.45, unit="μm")
        self.param("patch_along", self.TypeDouble, "Patch size along the lead", default=6.034, unit="μm")
        self.param("patch_across", self.TypeDouble, "Patch size across the lead", default=10.0, unit="μm")
        self.param("patch_side_offset", self.TypeDouble, "Patch offset to the outer side",
                   default=2.5, unit="μm")
        self.param("patch_radius", self.TypeDouble, "Patch corner radius", default=2.0, unit="μm")
        self.param("patch_angle", self.TypeDouble, "Patch rotation", default=0.0, unit="deg")
        self.param("patch_pivot", self.TypeList, "Patch rotation pivot",
                   choices=[("Patch centre", 0), ("Lead axis under the patch", 1)], default=0)
        self.param("patch_mirror", self.TypeBoolean,
                   "Rotate the junction-lead patch the opposite way (mirror)", default=True)

    def display_text_impl(self):
        return "SlimSQUID %.0f/%.0f nm, %.0f um" % (self.width_jj_1 * 1000.0, self.width_jj_2 * 1000.0,
                                                   self.squid_spacing)

    def coerce_parameters_impl(self):
        self.width_jj_1 = max(0.01, self.width_jj_1)
        self.width_jj_2 = max(0.01, self.width_jj_2)
        # keep the two junctions' patches apart
        self.squid_spacing = max(self.squid_spacing, 2.0 * self.patch_outer)

    def produce_impl(self):
        common = {name: getattr(self, name) for name in _SLIMJJ_PARAM_NAMES}
        common["angle"] = self.junction_angle
        half = self.squid_spacing / 2.0
        for width, x in ((self.width_jj_1, half), (self.width_jj_2, -half)):
            params = dict(common, width_jj=width)
            jj = self.layout.create_cell("SlimJJ", _LIBRARY_NAME, params)
            if jj is None:
                raise RuntimeError("SlimJJ PCell not found - cannot build SlimSQUID")
            self.cell.insert(pya.DCellInstArray(jj.cell_index(), pya.DTrans(pya.DVector(x, 0.0))))
