"""Coplanar coupling capacitors between two CPW lines: the symmetric
"hammer" and the asymmetric "hugger" (F. Swiadek, PhD thesis, sec. 2.1.2;
see doc/purcell_filter_design.md, "Coplanar couplers").

Both are built in a local frame -- reference plane at x = 0, leads along
x, pin P1 at -x facing 180 deg, pin P2 at +x facing 0 deg -- then moved by
`trans`. They return metal and envelope Regions; the caller writes them
with kcq.geometry.cpw.insert_cpw_geometry, after merging them with any
lines they connect to.
"""

import math
from dataclasses import dataclass, field

import pya

from kcq.utils.errors import InvalidGeometryError


@dataclass
class CouplerPin:
    name: str
    position: pya.DPoint
    angle_deg: float


@dataclass
class CouplerGeometry:
    metal: pya.Region
    envelope: pya.Region
    pins: list = field(default_factory=list)
    half_extent: float = 0.0  # distance from the reference plane to each pin
    half_height: float = 0.0  # envelope half-size across the leads' axis


# Sizing rules the thesis uses to keep the pads' aspect ratio reasonable
# while capacitance grows linearly with pad area. They are layout
# heuristics for default values, not fabrication parameters, and only
# apply when the caller leaves the dependent dimension at 0.
def hammer_pad_width(pad_size: float) -> float:
    """Thesis rule w_ha = sqrt(10 * s_ha) [um]: pad width along the line."""
    return math.sqrt(10.0 * pad_size)


def hugger_pad_width(pad_length: float) -> float:
    """Thesis rule s_hu = 3.2 * sqrt(w_hu - 10) [um]: inner pad width along the line."""
    return 3.2 * math.sqrt(max(pad_length - 10.0, 0.0))


def _box(x0, y0, x1, y1, trans, dbu) -> pya.Region:
    box = pya.DPolygon(pya.DBox(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)))
    return pya.Region((trans * box).to_itype(dbu))


def _pins(half_extent, trans):
    return [
        CouplerPin("P1", trans * pya.DPoint(-half_extent, 0.0), (180.0 + trans.angle) % 360.0),
        CouplerPin("P2", trans * pya.DPoint(half_extent, 0.0), trans.angle % 360.0),
    ]


def _require_positive(**values):
    for name, value in values.items():
        if value <= 0:
            raise InvalidGeometryError(f"coupler: {name} must be > 0, got {value}")


def hammer(trace_width: float, gap_width: float, pad_size: float, pad_width: float,
           pad_gap: float, lead_length: float, dbu: float,
           trans: pya.DCplxTrans = None) -> CouplerGeometry:
    """Two identical rectangular pads facing each other across `pad_gap`,
    each fed by a CPW lead of `lead_length`.

    pad_size (s_ha) is the pad's extent across the line, pad_width (w_ha)
    its extent along it. The pads sit `gap_width` (the CPW gap) from the
    ground plane."""
    trans = trans or pya.DCplxTrans()
    _require_positive(trace_width=trace_width, gap_width=gap_width, pad_size=pad_size,
                      pad_width=pad_width, pad_gap=pad_gap)
    if lead_length < 0:
        raise InvalidGeometryError(f"hammer: lead_length must be >= 0, got {lead_length}")
    if pad_size < trace_width:
        raise InvalidGeometryError(
            f"hammer: pad_size ({pad_size}) must be at least the trace width ({trace_width})")

    inner = pad_gap / 2.0
    outer = inner + pad_width
    half_extent = outer + lead_length
    half_pad = pad_size / 2.0
    half_trace = trace_width / 2.0
    half_lead_env = half_trace + gap_width

    metal = (_box(-outer, -half_pad, -inner, half_pad, trans, dbu)
             + _box(inner, -half_pad, outer, half_pad, trans, dbu)
             + _box(-half_extent, -half_trace, -outer, half_trace, trans, dbu)
             + _box(outer, -half_trace, half_extent, half_trace, trans, dbu))
    envelope = (_box(-outer - gap_width, -half_pad - gap_width,
                     outer + gap_width, half_pad + gap_width, trans, dbu)
                + _box(-half_extent, -half_lead_env, half_extent, half_lead_env, trans, dbu))
    return CouplerGeometry(metal.merged(), envelope.merged(), _pins(half_extent, trans),
                           half_extent, half_pad + gap_width)


def hugger(trace_width: float, gap_width: float, pad_length: float, pad_width: float,
           pad_gap: float, wrap_width: float, lead_length: float, dbu: float,
           trans: pya.DCplxTrans = None) -> CouplerGeometry:
    """A rectangular inner pad (fed from P2) wrapped on three sides by a
    C-shaped outer pad (fed from P1), `pad_gap` apart.

    pad_length (w_hu) is the inner pad's extent across the line, pad_width
    (s_hu) its extent along it, wrap_width the C's arm thickness. The C
    opens toward P2 to let the inner pad's lead through. The outer pad
    carries most of the capacitance to ground, so in a Purcell readout it
    goes on the filter side and the inner pad on the feed-line side."""
    trans = trans or pya.DCplxTrans()
    _require_positive(trace_width=trace_width, gap_width=gap_width, pad_length=pad_length,
                      pad_width=pad_width, pad_gap=pad_gap, wrap_width=wrap_width)
    if lead_length < 0:
        raise InvalidGeometryError(f"hugger: lead_length must be >= 0, got {lead_length}")
    if pad_length < trace_width:
        raise InvalidGeometryError(
            f"hugger: pad_length ({pad_length}) must be at least the trace width ({trace_width})")

    half_w = pad_width / 2.0
    half_l = pad_length / 2.0
    hole_x = half_w + pad_gap          # inner edge of the C
    hole_y = half_l + pad_gap
    outer_x = hole_x + wrap_width      # outer edge of the C
    outer_y = hole_y + wrap_width
    half_extent = outer_x + lead_length
    half_trace = trace_width / 2.0
    half_opening = half_trace + pad_gap
    half_lead_env = half_trace + gap_width

    inner_pad = _box(-half_w, -half_l, half_w, half_l, trans, dbu)
    c_shape = (_box(-outer_x, -outer_y, outer_x, outer_y, trans, dbu)
               - _box(-hole_x, -hole_y, hole_x, hole_y, trans, dbu)
               - _box(hole_x, -half_opening, outer_x, half_opening, trans, dbu))
    leads = (_box(-half_extent, -half_trace, -outer_x, half_trace, trans, dbu)
             + _box(half_w, -half_trace, half_extent, half_trace, trans, dbu))
    metal = inner_pad + c_shape + leads
    envelope = (_box(-outer_x - gap_width, -outer_y - gap_width,
                     outer_x + gap_width, outer_y + gap_width, trans, dbu)
                + _box(-half_extent, -half_lead_env, half_extent, half_lead_env, trans, dbu))
    return CouplerGeometry(metal.merged(), envelope.merged(), _pins(half_extent, trans),
                           half_extent, outer_y + gap_width)
