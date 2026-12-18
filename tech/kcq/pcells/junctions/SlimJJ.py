"""SlimJJ PCell: a slim cross-type Josephson junction with lead openings and
bandage patches.

Replicates the `S*_slimJJ_<W>x<H>` cells of the qf04h007 slimJJ fab layout
(junction finger <W> nm, cross finger drawn <H> + ~50 nm). The junction point is
the cell origin; at `angle` = 0 the cross finger runs along x and the junction
finger along y, with both leads leaving to -x and -y. Per junction:

- `l_layer` (2/0): the two crossing fingers. The junction finger is `width_jj`
  wide for `lead_split` below the crossing and widens to `lead_width_min` below
  that; both fingers overshoot the crossing by `overshoot`.
- `opening_layer` (1/0, base metal negative): a lead opening under each finger,
  rounded at its far end.
- `patch_layer` (3/0): a rounded bandage patch over each lead end, offset to the
  outer side (`patch_style` 0) or centred on the lead (1, the `_straight` cells),
  optionally rotated by `patch_angle` about its centre or the lead (`patch_pivot`);
  `patch_mirror` turns the junction-lead patch the opposite way.

See ManhattanSQUID / Manhattan for the double-angle style; SlimSQUID combines two
of these junctions. Doc: readme.html, section "SlimJJ".
"""

import pya

import _utils


class SlimJJ(pya.PCellDeclarationHelper):

    def __init__(self):
        super(SlimJJ, self).__init__()
        self.param("l_layer", self.TypeLayer, "Junction layer", default=pya.LayerInfo(2, 0))
        self.param("opening_layer", self.TypeLayer, "Lead opening layer (base metal)",
                   default=pya.LayerInfo(1, 0))
        self.param("patch_layer", self.TypeLayer, "Patch layer", default=pya.LayerInfo(3, 0))
        self.param("angle", self.TypeDouble, "Rotation", default=0.0, unit="deg")

        self.param("width_jj", self.TypeDouble, "Junction finger width", default=0.2, unit="μm")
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
        return "SlimJJ %.0fx%.0f nm" % (self.width_jj * 1000.0, self.width_cross * 1000.0)

    def coerce_parameters_impl(self):
        self.width_jj = max(0.01, self.width_jj)
        self.width_cross = max(0.01, self.width_cross)
        self.finger_length = max(self.lead_split + 0.1, self.finger_length)
        self.opening_near_cross = min(self.opening_near_cross, self.opening_far - 0.1)
        self.opening_near_jj = min(self.opening_near_jj, self.opening_far - 0.1)

    def produce_impl(self):
        geo = _utils.draw_slim_junction(
            self.width_jj, self.width_cross, lead_width_min=self.lead_width_min,
            finger_length=self.finger_length, overshoot=self.overshoot, lead_split=self.lead_split,
            opening_width=self.opening_width, opening_far=self.opening_far,
            opening_near_cross=self.opening_near_cross, opening_near_jj=self.opening_near_jj,
            patch_style=self.patch_style, patch_outer=self.patch_outer, patch_along=self.patch_along,
            patch_across=self.patch_across, patch_side_offset=self.patch_side_offset,
            patch_radius=self.patch_radius, patch_angle=self.patch_angle,
            patch_pivot=self.patch_pivot, patch_mirror=self.patch_mirror, dbu=self.layout.dbu)
        t = pya.ICplxTrans(1.0, self.angle, False, 0, 0)
        self.cell.shapes(self.layout.layer(self.l_layer)).insert(geo["jj"].transformed(t))
        if self.draw_opening:
            self.cell.shapes(self.layout.layer(self.opening_layer)).insert(geo["opening"].transformed(t))
        if self.draw_patch:
            self.cell.shapes(self.layout.layer(self.patch_layer)).insert(geo["patch"].transformed(t))
