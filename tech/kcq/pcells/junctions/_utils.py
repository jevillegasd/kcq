"""Shared geometry helpers for the junctions/ PCells.

Ported from PDK_Qfoundry (qfoundry/tech/pymacros/qfoundry/junctions/utils.py
+ qfoundry/tech/pymacros/qfoundry/utils.py). Two changes from the source:
- `polygon_with_vsym` (there: kqcircuits.util.symmetric_polygons) is
  reimplemented locally below -- it only ever mirrored a point list
  across the y-axis and closed the polygon.
- numpy (cos/sin/radians/linspace/sign) is replaced with stdlib math,
  matching the rest of kcq's geometry code, since numpy isn't otherwise
  a dependency here.
"""

import math

import pya


def polygon_with_vsym(points):
    """Polygon with vertical symmetry: mirrors `points` across the y-axis
    (x -> -x) and appends them in reverse to close the polygon."""
    mirrored = [pya.DPoint(-p.x, p.y) for p in reversed(points)]
    return pya.DPolygon([*points, *mirrored])


def _linspace(start, stop, n):
    if n <= 1:
        return [start]
    step = (stop - start) / (n - 1)
    return [start + step * i for i in range(n)]


def arc(r, start=0, stop=math.pi / 2, n=64):
    """
        r: radius
        start/stop: angle in radians
        n: number of corners in full circle
    """
    n_steps = max(round(abs(stop - start) * n / (2 * math.pi)), 1)
    step = (stop - start) / n_steps
    r_corner = r / math.cos(step / 2)
    angles = _linspace(start, stop, n_steps + 2)
    points = []
    for alpha in angles:
        points.append(pya.DPoint(r_corner * math.cos(alpha), r_corner * math.sin(alpha)))
    return points


def draw_junction(angle, inner_angle, junction_width_b, junction_width_t, finger_size, mirror_offset, offset_compensation, finger_overshoot, finger_overlap,
  bottom_lead_comp=0, center=pya.DPoint(0, 0), dbu=0.001) -> pya.DPolygon:
    _angle = math.radians(angle)
    _inner_angle = math.radians(inner_angle)

    ddb = junction_width_b
    ddt = junction_width_t
    size = finger_size

    if mirror_offset:
        ddt += offset_compensation * math.cos(_angle)
    else:
        ddb += offset_compensation * math.cos(_angle)

    def finger_points(size, width, angle, lead_comp=0):
        fo_x = (finger_overshoot) * math.cos(angle)
        fo_y = finger_overshoot * math.sin(angle)
        pl_x = (finger_overlap + lead_comp) * math.cos(angle)
        pl_y = (finger_overlap + lead_comp) * math.sin(angle)

        dx = width / 2 * math.sin(angle)
        dy = width / 2 * math.cos(angle)

        end_x = size * math.cos(angle)
        end_y = size * math.sin(angle)

        return [
            pya.DPoint(-dx - fo_x, +dy - fo_y),
            pya.DPoint(dx - fo_x, -dy - fo_y),
            pya.DPoint(end_x + dx + pl_x, end_y - dy + pl_y),
            pya.DPoint(end_x - dx + pl_x, end_y + dy + pl_y),
        ]

    finger_bottom = pya.DTrans(0, 0) * pya.DPolygon(finger_points(size, ddb, _angle - (_inner_angle), lead_comp=bottom_lead_comp))
    finger_top = pya.DTrans(0, 0) * pya.DPolygon(finger_points(size, ddt, _angle))

    junction_shapes = [(pya.DTrans(0, False, center.x, center.y) * finger_top).to_itype(dbu),
                        (pya.DTrans(0, False, center.x, center.y) * finger_bottom).to_itype(dbu)]

    return junction_shapes


def draw_pad(cap_w, cap_h, cap_gap, dbu):
    cap_shape = []
    rounding_params = {
        "rinner": 5,  # inner corner rounding radius
        "router": 10,  # outer corner rounding radius
        "n": 64,  # number of point per rounded corner
    }

    metal_cap_pts_left = [
        pya.DPoint(-cap_w / 2, cap_gap / 2.0),
        pya.DPoint(-cap_w / 2, cap_gap / 2.0 + cap_h)
    ]

    metal_cap_shape = polygon_with_vsym(metal_cap_pts_left)
    _round_corners_and_append(metal_cap_shape, cap_shape, rounding_params, dbu=dbu)
    _round_corners_and_append(metal_cap_shape * pya.DTrans(2, False, 0, 0), cap_shape, rounding_params, dbu=dbu)
    return cap_shape


def _patch_scratches(gap, patch_width, conn_height, patch_clearance, size, angle, rot=0, round=False):
    scratch_w = 0.5
    end_x = size * math.cos(angle)
    end_y = size * math.sin(angle)

    span_y = conn_height + patch_clearance + abs(end_y)

    scratch_ang = abs(math.pi / 4 - abs(angle))
    scratch_y1 = patch_width / 2 * math.sin(scratch_ang)
    scratch_x1 = patch_width / 2
    y0 = gap / 2 + scratch_y1

    dy = scratch_w * math.cos(scratch_ang)
    dx = -scratch_w * math.sin(scratch_ang)

    polygon = pya.DTrans(0, False, end_x, 0) * pya.DTrans(rot, False, 0, 0) * pya.DPolygon([
        pya.DPoint(-scratch_x1 + dx / 2, y0 - scratch_y1 + dy / 2),
        pya.DPoint(scratch_x1 + dx / 2, y0 + scratch_y1 + dy / 2),
        pya.DPoint(scratch_x1 - dx / 2, y0 + scratch_y1 - dy / 2),
        pya.DPoint(-scratch_x1 - dx / 2, y0 - scratch_y1 - dy / 2),
    ])
    return polygon


def draw_patch(finger_size, cap_gap, conn_width, conn_height, angle, inner_angle, patch_scratch, patch_clearance=10.0, finger_overlap=1.0,
  center=pya.DPoint(0, 0), dbu=0.001) -> pya.DPolygon:
    size = finger_size
    gap = cap_gap

    patch_width = patch_clearance * 2 + conn_width
    _angle = math.radians(angle)
    _inner_angle = math.radians(inner_angle)

    def patch_points(heigth, size, angle, direction=1, finger_overlap=1):
        end_x = size * math.cos(angle)
        # Anchored at the capacitor gap edge (not the connector tip), since that
        # edge - not the finger tip - is the fixed reference the lead crosses.
        gap_edge_y = gap / 2 if direction > 0 else -gap / 2
        y_size = heigth + patch_clearance if direction > 0 else -(heigth + patch_clearance)
        # Matches the +1/-1 nudge that draw_connectors applies to the top/bottom
        # connector lead respectively, so the patch stays aligned to the lead.
        fudge = -finger_overlap if direction > 0 else finger_overlap

        polygon = pya.DTrans(0, False, end_x, gap_edge_y + fudge) * pya.DPolygon([
            pya.DPoint(-patch_width / 2, 0),
            pya.DPoint(patch_width / 2, 0),
            pya.DPoint(patch_width / 2, y_size),
            pya.DPoint(-patch_width / 2, y_size),
        ])
        return polygon

    patches = []
    if patch_scratch:
        dy_arr = _linspace(0.0, 10.0, 5)
        for dy in dy_arr:
            patches.append((pya.DTrans(0, False, center.x, dy) * (_patch_scratches(gap, patch_width, conn_height, patch_clearance, size=size, angle=_angle))).to_itype(dbu))
        for dy in dy_arr:
            patches.append((pya.DTrans(0, False, center.x, -dy) * (_patch_scratches(gap, patch_width, conn_height, patch_clearance, size=size, angle=_angle - (_inner_angle), rot=2))).to_itype(dbu))
    else:
        bottom_angle = _angle - _inner_angle
        # Both anchor at the gap edge now, so the span is simply conn_height -
        # no more sin/cos cancellation needed to offset the connector tip's angle.
        top_height = conn_height
        bot_height = conn_height
        patches = [pya.DTrans(0, False, center.x, center.y) * (
                    patch_points(heigth=top_height, size=size, angle=_angle, direction=1, finger_overlap=finger_overlap)
                    ).to_itype(dbu),
                    pya.DTrans(0, False, center.x, center.y) * (
                    patch_points(heigth=bot_height, size=size, angle=bottom_angle, direction=-1, finger_overlap=finger_overlap)
                    ).to_itype(dbu)]

    return patches


def draw_patch_openning(finger_size, conn_width, heigth, angle, inner_angle, gap=2, direction=+1, finger_overlap=1, round_radius=0) -> pya.DPolygon:
    size = finger_size
    _angle = math.radians(angle)

    def patch_points(heigth, size, angle, rot=0, round=True):
        end_x = size * math.cos(angle)
        end_y = size * math.sin(angle)
        y_size = heigth + gap if direction > 0 else -(heigth + gap)
        polygon = pya.DTrans(0, False, end_x, end_y) * pya.DPolygon([
            pya.DPoint(-conn_width / 2 - gap, 0),
            pya.DPoint(-conn_width / 2 - gap, y_size),
            pya.DPoint(conn_width / 2 + gap, y_size),
            pya.DPoint(conn_width / 2 + gap, 0),
        ])
        if True:
            polygon = polygon.round_corners(round_radius, round_radius, 32)
        return polygon

    # Fix the patch position to account for the finger overlap, so that the patch is aligned with the lead.
    fudge = -finger_overlap if direction > 0 else finger_overlap
    patch = pya.DTrans(0, False, 0, fudge) * (patch_points(heigth=heigth, size=size, angle=_angle))

    return patch


def _round_corners_and_append(polygon, polygon_list=None, rounding_params=None, dbu=0.001):
    """Rounds `polygon`'s corners, converts it to integer coordinates, and
    appends it to polygon_list (creating one if not given). No-op (returns
    polygon_list unchanged) if polygon is empty."""
    if polygon.is_empty():
        return polygon_list

    if polygon_list is None:
        polygon_list = []

    if rounding_params is None:
        rounding_params = {"rinner": 5, "router": 10, "n": 64}

    polygon = polygon.round_corners(rounding_params["rinner"], rounding_params["router"], rounding_params["n"])
    polygon_list.append(polygon.to_itype(dbu))
    return polygon_list


def add_shapes(cell, shapes, layer) -> pya.Region:
    """Merges `shapes` (a single shape or a list of them) into a Region
    and inserts it on `layer` via cell.shapes(...)."""
    if isinstance(shapes, list):
        region = pya.Region(array=shapes).merged()
    else:
        region = pya.Region(shapes).merged()
    cell.shapes(layer).insert(region)
    return region


# ---------------------------------------------------------------------------
# Slim (cross-type) junction, used by SlimJJ / SlimSQUID
# ---------------------------------------------------------------------------

def _rounded_box(x0, y0, x1, y1, radius, n=32):
    """Box with all four corners rounded (KLayout round_corners, n points per circle)."""
    box = pya.DPolygon(pya.DBox(x0, y0, x1, y1))
    if radius <= 0:
        return box
    return box.round_corners(radius, radius, n)


def _lead_opening(length_far, length_near, width, n=32):
    """Lead opening along -x, from x = -length_far (rounded end) to x = -length_near
    (square end), centred on y = 0. Returned as a Region in dbu-free DPolygon form."""
    r = width / 2.0
    # round a longer box, then cut its near end square
    rounded = _rounded_box(-length_far, -r, -length_near + 2 * width, r, r, n)
    keep = pya.DPolygon(pya.DBox(-length_far - 1.0, -r - 1.0, -length_near, r + 1.0))
    return rounded, keep


def _rotated_about(poly, angle, x, y):
    """`poly` rotated by `angle` degrees (counter-clockwise) about (x, y)."""
    to_origin = pya.DCplxTrans(1.0, 0.0, False, -x, -y)
    back = pya.DCplxTrans(1.0, angle, False, x, y)
    return (back * to_origin) * poly


def draw_slim_junction(width_jj, width_cross, lead_width_min=0.253, finger_length=10.324,
                       overshoot=3.0, lead_split=2.0, opening_width=1.5, opening_far=10.0,
                       opening_near_cross=3.55, opening_near_jj=3.385, patch_style=0,
                       patch_outer=12.45, patch_along=6.034, patch_across=10.0,
                       patch_side_offset=2.5, patch_radius=2.0, patch_angle=0.0, patch_pivot=0,
                       patch_mirror=True, dbu=0.001):
    """Geometry of one slim cross-type junction, junction point at (0, 0).

    The cross finger runs along x (from -finger_length to +overshoot), the junction
    finger along y (from -finger_length to +overshoot): the two leads leave to -x
    and -y. Widths are the drawn widths in um. The junction finger is `width_jj`
    wide from y = -lead_split up, and max(width_jj, lead_width_min) below.

    Returns {"jj": Region, "opening": Region, "patch": Region} in dbu.
    `patch_style` 0 = patches offset to the outer side (default slimJJ cells),
    1 = patches centred on the lead axis (the `_straight` cells).
    `patch_angle` (deg, counter-clockwise) rotates the cross-lead patch about
    `patch_pivot`: 0 = the patch's own centre, 1 = the point on the lead axis under
    the patch centre (the patch keeps covering the same stretch of lead). With
    `patch_mirror` the junction-lead patch turns by -patch_angle, so the junction
    stays symmetric about its y = x diagonal; without it both patches turn the
    same way (e.g. +45 to square them up in a SQUID whose junctions sit at -45).
    """
    def reg(polys):
        r = pya.Region()
        for p in polys:
            r.insert(p.to_itype(dbu))
        return r.merged()

    # --- junction fingers (2/0)
    hw = width_cross / 2.0
    jw = width_jj / 2.0
    lw = max(width_jj, lead_width_min) / 2.0
    jj = reg([
        pya.DPolygon(pya.DBox(-finger_length, -hw, overshoot, hw)),
        pya.DPolygon(pya.DBox(-jw, -lead_split, jw, overshoot)),
        pya.DPolygon(pya.DBox(-lw, -finger_length, lw, -lead_split)),
    ])

    # --- lead openings in the base metal (1/0), rounded at the far end
    rounded, keep = _lead_opening(opening_far, opening_near_cross, opening_width)
    op_cross = reg([rounded]) & reg([keep])
    rounded, keep = _lead_opening(opening_far, opening_near_jj, opening_width)
    rot = pya.DCplxTrans(1.0, 90.0, False, 0.0, 0.0)  # -x lead -> -y lead
    op_jj = reg([rot * rounded]) & reg([rot * keep])
    opening = (op_cross + op_jj).merged()

    # --- bandage patches (3/0)
    x0, x1 = -patch_outer, -patch_outer + patch_along
    if patch_style == 1:
        y0, y1 = -patch_across / 2.0, patch_across / 2.0
    else:
        y0, y1 = patch_side_offset - patch_across / 2.0, patch_side_offset + patch_across / 2.0
    p_cross = _rounded_box(x0, y0, x1, y1, patch_radius)
    # the junction-lead patch mirrors the cross-lead one across y = x
    # (lead along -y, offset to +x)
    p_jj = _rounded_box(y0, x0, y1, x1, patch_radius)
    if patch_angle:
        cx = (x0 + x1) / 2.0
        cy = 0.0 if patch_pivot == 1 else (y0 + y1) / 2.0
        jj_angle = -patch_angle if patch_mirror else patch_angle
        p_cross = _rotated_about(p_cross, patch_angle, cx, cy)
        p_jj = _rotated_about(p_jj, jj_angle, cy, cx)
    patch = reg([p_cross, p_jj])

    return {"jj": jj, "opening": opening, "patch": patch}
