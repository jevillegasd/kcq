"""Geometry of a readout resonator coupled to a dedicated Purcell filter
(F. Swiadek, PhD thesis, Fig. 2.29; doc/purcell_filter_design.md).

Local frame, origin at the feed-line T-junction, feed line along x:

    F1 ===============+=============== F2      feed line (optional)
                      |                        feed stub
                  [hugger]                     outer pad below, inner pad above
                      |  Lpf
    Q ...  T_r -[hammer]- T_f                  both taps at the same height
           |   Lrrg up,     |  Lpfg down,
           |   meander to   |  meander to the right
           |   the left     |
           | Lrr
           Q                                   open end toward the qubit

- Purcell filter: hugger reference plane -> T_f is Lpf; T_f -> shorted end
  is Lpfg.
- Readout resonator: T_r -> pin Q is Lrr (any routing from Q to the qubit
  adds to it); T_r -> shorted end is Lrrg.
- Lengths run along the trace centerline. A shorted end is drawn flush
  (trace meets ground); the end-correction length the thesis adds there,
  (w + 2s)/8, is electrical and is not drawn.
- The part from each tap to its shorted end follows either the automatic
  meander (meander_run / meander_pitch) or a path given as sharp-cornered
  waypoints (readout_path / filter_path, see fit_path). Either way its
  length is exactly Lrrg / Lpfg.
"""

import math
from dataclasses import dataclass, field

import pya

from kcq.geometry import couplers, cpw, curves, meander
from kcq.utils.errors import InvalidGeometryError, KcqConfigError


@dataclass
class PurcellReadoutSpec:
    resonator: dict                 # waveguides.xml params of the resonator/filter CPW
    feedline: dict                  # waveguides.xml params of the feed-line CPW
    l_pf: float = 1200.0
    l_pfg: float = 2200.0
    l_rr: float = 1300.0
    l_rrg: float = 2600.0
    bend_radius: float = 0.0        # 0 -> resonator's bend_radius_default
    meander_run: float = 400.0
    meander_pitch: float = 0.0      # 0 -> the smallest pitch that fits
    hammer_pad_size: float = 30.0
    hammer_pad_width: float = 0.0   # 0 -> couplers.hammer_pad_width rule
    hammer_pad_gap: float = 0.0     # 0 -> resonator gap_width
    hugger_pad_length: float = 200.0
    hugger_pad_width: float = 0.0   # 0 -> couplers.hugger_pad_width rule
    hugger_pad_gap: float = 0.0     # 0 -> resonator gap_width
    hugger_wrap_width: float = 0.0  # 0 -> resonator trace_width
    coupler_lead_length: float = 20.0
    tap_length: float = 30.0
    feed_stub_length: float = 50.0
    feedline_length: float = 800.0  # 0 -> no feed-line section, pin F instead
    # Sharp-cornered waypoints (local frame) from each tap to its shorted
    # end; None or empty -> the automatic meander. See fit_path.
    readout_path: list = None
    filter_path: list = None


@dataclass
class ReadoutPin:
    name: str
    position: pya.DPoint
    angle_deg: float
    width: float
    core_width: float


@dataclass
class PurcellReadoutGeometry:
    metal: pya.Region
    envelope: pya.Region
    pins: list = field(default_factory=list)
    centerlines: dict = field(default_factory=dict)  # name -> rounded point list
    resolved: dict = field(default_factory=dict)     # defaults that were filled in
    paths: dict = field(default_factory=dict)        # name -> sharp tap-to-short waypoints


def _straight(p0, p1, params, dbu):
    return cpw.path_regions([p0, p1], params, dbu)


def fit_path(points, start: pya.DPoint, heading_deg: float, length: float, radius: float,
             style: str, name: str = "path"):
    """Turns user waypoints into the sharp-cornered path of one resonator
    tail, from its tap (`start`) to its shorted end:

    - the first point is moved onto the tap, and the second onto the line
      leaving the tap along `heading_deg` (the tail must continue the line
      that reaches the tap, so no bend sits on the T-junction);
    - the last segment is lengthened or shortened, keeping its direction,
      so the rounded centerline is exactly `length` long; when shortening
      would leave less room than the bend before it needs, that corner is
      dropped and the previous segment is cut instead.

    Raises KcqConfigError if the path leaves the tap the wrong way, has a
    hairpin turn, or a bend that doesn't fit between its corners."""
    pts = []
    for p in points:
        q = pya.DPoint(p.x, p.y)
        if not pts or q.distance(pts[-1]) > 1e-6:
            pts.append(q)
    if len(pts) < 2:
        raise KcqConfigError(f"PurcellReadout: the {name} path needs at least 2 points")
    ux, uy = math.cos(math.radians(heading_deg)), math.sin(math.radians(heading_deg))
    lead = (pts[1].x - start.x) * ux + (pts[1].y - start.y) * uy
    if lead <= 1e-6:
        raise KcqConfigError(
            f"PurcellReadout: the {name} path must leave its tap at {heading_deg:.0f} deg "
            f"(its second point is behind the tap)")
    pts[0] = pya.DPoint(start.x, start.y)
    pts[1] = pya.DPoint(start.x + lead * ux, start.y + lead * uy)

    for _ in range(2 * len(pts) + 8):
        try:
            rounded = curves.round_polyline(pts, radius, style=style)
        except InvalidGeometryError as exc:
            raise KcqConfigError(f"PurcellReadout: the {name} path: {exc}") from exc
        delta = length - curves.polyline_length(rounded)
        if abs(delta) < 1e-7:
            return pts
        a, b = pts[-2], pts[-1]
        seg = a.distance(b)
        need = 0.0
        if len(pts) > 2:
            h_in = math.atan2(a.y - pts[-3].y, a.x - pts[-3].x)
            h_out = math.atan2(b.y - a.y, b.x - a.x)
            turn = math.degrees((h_out - h_in + math.pi) % (2.0 * math.pi) - math.pi)
            if abs(turn) > 1e-6:
                need = curves.bend_tangent_length(radius, turn, style)
        new = seg + delta
        if new > need + 1e-6:
            pts[-1] = pya.DPoint(a.x + (b.x - a.x) * new / seg, a.y + (b.y - a.y) * new / seg)
        else:
            pts.pop()  # too short to keep the last corner: cut the previous segment
    raise KcqConfigError(f"PurcellReadout: could not fit the {name} path to {length} um")


def _segment_distance(a, b, c, d):
    """Smallest distance between segments ab and cd."""
    if pya.DEdge(a, b).intersects(pya.DEdge(c, d)):
        return 0.0

    def point_to_segment(p, s0, s1):
        vx, vy = s1.x - s0.x, s1.y - s0.y
        ll = vx * vx + vy * vy
        t = 0.0 if ll == 0 else max(0.0, min(1.0, ((p.x - s0.x) * vx + (p.y - s0.y) * vy) / ll))
        return p.distance(pya.DPoint(s0.x + vx * t, s0.y + vy * t))

    return min(point_to_segment(a, c, d), point_to_segment(b, c, d),
               point_to_segment(c, a, b), point_to_segment(d, a, b))


def _check_path_clearance(name, sharp, min_sep):
    """Non-neighboring segments of one line must keep min_sep apart, so the
    line never runs into itself."""
    for i in range(len(sharp) - 1):
        for j in range(i + 2, len(sharp) - 1):
            d = _segment_distance(sharp[i], sharp[i + 1], sharp[j], sharp[j + 1])
            if d < min_sep - 1e-6:
                raise KcqConfigError(
                    f"PurcellReadout: the {name} passes within {d:.2f} um of itself; keep its "
                    f"parallel runs at least {min_sep:.2f} um apart (center to center)")


def _check_layers(resonator, feedline):
    for key in ("layer", "gap_layer", "clearance_layer"):
        if resonator[key] != feedline[key]:
            raise KcqConfigError(
                f"PurcellReadout: the feed-line and resonator CPW types must share layers to form "
                f"a T-junction, but their '{key}' differ ({feedline[key]} vs {resonator[key]})")


def build(spec: PurcellReadoutSpec, dbu: float) -> PurcellReadoutGeometry:
    """Lays out the full readout chain; raises KcqConfigError if the
    lengths, meander settings or coupler sizes don't fit together."""
    res, feed = spec.resonator, spec.feedline
    _check_layers(res, feed)
    tw, gap = res["trace_width"], res["gap_width"]
    env_half = tw / 2.0 + gap
    min_ground = gap  # narrowest ground strip left between two separate lines

    radius = spec.bend_radius or res["bend_radius_default"]
    if radius < res["bend_radius_min"]:
        raise KcqConfigError(f"PurcellReadout: bend_radius {radius} um is below the CPW's "
                             f"minimum {res['bend_radius_min']} um")
    style = res["bend_style"]
    pitch_floor = max(meander.min_segment_between_corners(radius, style) + 1e-3,
                      2.0 * env_half + min_ground)
    pitch = spec.meander_pitch or float(int(pitch_floor) + 1)
    if pitch < pitch_floor:
        raise KcqConfigError(f"PurcellReadout: meander_pitch {pitch} um is below the minimum "
                             f"{pitch_floor:.2f} um for bend radius {radius} um ({style})")

    ham_width = spec.hammer_pad_width or couplers.hammer_pad_width(spec.hammer_pad_size)
    ham_gap = spec.hammer_pad_gap or gap
    hug_width = spec.hugger_pad_width or couplers.hugger_pad_width(spec.hugger_pad_length)
    hug_gap = spec.hugger_pad_gap or gap
    hug_wrap = spec.hugger_wrap_width or tw
    lead = spec.coupler_lead_length

    # Hammer pads must leave ground between them and the lines they tap.
    pad_clear = spec.tap_length + lead - env_half - gap
    if pad_clear < min_ground:
        raise KcqConfigError(
            f"PurcellReadout: tap_length + coupler_lead_length must be at least "
            f"{env_half + gap + min_ground:.2f} um so the hammer pads clear both resonators")

    # -- feed line, stub, hugger ------------------------------------------
    metal, envelope = pya.Region(), pya.Region()
    groups = {}
    pins = []

    def add(group, regions):
        m, e = regions
        metal.insert(m)
        envelope.insert(e)
        groups[group] = groups.get(group, pya.Region()) + e

    origin = pya.DPoint(0.0, 0.0)
    stub_end = pya.DPoint(0.0, -spec.feed_stub_length)
    if spec.feedline_length > 0:
        half = spec.feedline_length / 2.0
        add("feed", _straight(pya.DPoint(-half, 0.0), pya.DPoint(half, 0.0), feed, dbu))
        feed_env = feed["trace_width"] + 2.0 * feed["gap_width"]
        pins.append(ReadoutPin("F1", pya.DPoint(-half, 0.0), 180.0, feed_env, feed["trace_width"]))
        pins.append(ReadoutPin("F2", pya.DPoint(half, 0.0), 0.0, feed_env, feed["trace_width"]))
        feed_reach = feed["trace_width"] / 2.0 + feed["gap_width"]
    else:
        pins.append(ReadoutPin("F", origin, 90.0, 2.0 * env_half, tw))
        feed_reach = 0.0
    if spec.feed_stub_length > 0:
        add("feed", _straight(origin, stub_end, res, dbu))

    # The hugger is rotated so P2 (inner pad) faces the feed line and P1
    # (outer pad) faces the filter; its local x axis becomes the y axis.
    hug_body_half = hug_width / 2.0 + hug_gap + hug_wrap
    hug_center_y = stub_end.y - (hug_body_half + lead)
    hug = couplers.hugger(tw, gap, spec.hugger_pad_length, hug_width, hug_gap, hug_wrap, lead, dbu,
                          pya.DCplxTrans(1.0, 90.0, False, 0.0, hug_center_y))
    body_top = hug_center_y + hug_body_half + gap
    if spec.feedline_length > 0 and -feed_reach - body_top < min_ground:
        raise KcqConfigError(
            f"PurcellReadout: the hugger is too close to the feed line; increase "
            f"feed_stub_length or coupler_lead_length by "
            f"{min_ground - (-feed_reach - body_top):.2f} um")
    add("hugger", (hug.metal, hug.envelope))
    hug_filter_pin = hug.pins[0].position  # P1, outer pad, facing down

    # -- Purcell filter ---------------------------------------------------
    straight_pf = spec.l_pf - hug.half_extent
    if straight_pf <= 0:
        raise KcqConfigError(
            f"PurcellReadout: l_pf ({spec.l_pf} um) must exceed the hugger's half length "
            f"({hug.half_extent:.2f} um, reference plane to lead end)")
    tap_y = hug_center_y - spec.l_pf
    t_f = pya.DPoint(0.0, tap_y)
    if spec.filter_path:
        filter_tail = fit_path(spec.filter_path, t_f, 270.0, spec.l_pfg, radius, style, "filter")
    else:
        # Down from T_f, then a serpentine of vertical runs stepping right.
        filter_tail = meander.meander_waypoints(t_f, 270.0, spec.l_pfg, spec.meander_run, pitch,
                                                radius, style, side=1, sideways=True)
    filter_line = curves.round_polyline([hug_filter_pin] + filter_tail, radius, style=style)
    add("filter", cpw.path_regions(filter_line, res, dbu))

    # -- hammer and its two taps -------------------------------------------
    ham_x = -spec.tap_length - (ham_gap / 2.0 + ham_width + lead)
    ham = couplers.hammer(tw, gap, spec.hammer_pad_size, ham_width, ham_gap, lead, dbu,
                          pya.DCplxTrans(1.0, 0.0, False, ham_x, tap_y))
    t_r = pya.DPoint(ham_x - ham.half_extent - spec.tap_length, tap_y)
    add("hammer", (ham.metal, ham.envelope))
    add("hammer", _straight(t_f, ham.pins[1].position, res, dbu))
    add("hammer", _straight(ham.pins[0].position, t_r, res, dbu))

    # -- readout resonator -------------------------------------------------
    q_point = pya.DPoint(t_r.x, tap_y - spec.l_rr)
    if spec.readout_path:
        readout_tail = fit_path(spec.readout_path, t_r, 90.0, spec.l_rrg, radius, style,
                                "readout resonator")
    else:
        # Up from T_r, then a serpentine of vertical runs stepping left.
        readout_tail = meander.meander_waypoints(t_r, 90.0, spec.l_rrg, spec.meander_run, pitch,
                                                 radius, style, side=1, sideways=True)
    readout_line = curves.round_polyline([q_point] + readout_tail, radius, style=style)
    add("readout", cpw.path_regions(readout_line, res, dbu))
    pins.append(ReadoutPin("Q", q_point, 270.0, 2.0 * env_half, tw))

    # -- separate parts must not touch -------------------------------------
    min_sep = 2.0 * env_half + min_ground
    _check_path_clearance("filter", [hug_filter_pin, t_f] + filter_tail[1:], min_sep)
    _check_path_clearance("readout resonator", [q_point, t_r] + readout_tail[1:], min_sep)
    # Past its first corner a tail must stay clear of the couplers it starts at.
    for group, tail in (("filter_far", filter_tail), ("readout_far", readout_tail)):
        if len(tail) > 2:
            far = curves.round_polyline(tail[1:], radius, style=style)
            groups[group] = cpw.path_regions(far, res, dbu)[1]
    labels = {"filter_far": "filter", "readout_far": "readout"}
    grow = int(round(min_ground / dbu))
    for a, b in (("feed", "filter"), ("feed", "hammer"), ("feed", "readout"),
                 ("hugger", "hammer"), ("hugger", "readout"), ("filter", "readout"),
                 ("hammer", "filter_far"), ("hammer", "readout_far"), ("hugger", "filter_far")):
        if a in groups and b in groups and not (groups[a].sized(grow) & groups[b]).is_empty():
            raise KcqConfigError(
                f"PurcellReadout: the {labels.get(a, a)} and the {labels.get(b, b)} overlap or "
                f"leave less than {min_ground} um of ground between them; adjust the lengths, "
                f"meander_run or meander_pitch, or the edited paths")

    return PurcellReadoutGeometry(
        metal.merged(), envelope.merged(), pins,
        paths={"filter": filter_tail, "readout": readout_tail},
        centerlines={"filter": filter_line, "readout": readout_line},
        resolved={"bend_radius": radius, "meander_pitch": pitch,
                  "hammer_pad_width": ham_width, "hammer_pad_gap": ham_gap,
                  "hugger_pad_width": hug_width, "hugger_pad_gap": hug_gap,
                  "hugger_wrap_width": hug_wrap, "tap_y": tap_y,
                  "hugger_center_y": hug_center_y, "hugger_half_extent": hug.half_extent},
    )
