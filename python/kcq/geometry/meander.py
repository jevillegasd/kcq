"""Serpentine (meander) centerlines with an exact length, for folding a
long CPW resonator into a compact area.

The waypoints returned here have sharp corners. Rounding them with
kcq.geometry.curves.round_polyline (same radius and style) gives a
centerline whose length is the requested one: each rounded 90 deg corner
shortens the path by a fixed amount (2 * tangent - bend length), taken
from the same bend generator round_polyline uses, so the length is solved
for directly rather than searched.
"""

import math

import pya

from kcq.geometry import curves
from kcq.utils.errors import InvalidGeometryError

_EPS = 1e-6
_NUM_PTS_PER_BEND = 100


def corner_metrics(bend_radius: float, style: str = "euler",
                   num_pts: int = _NUM_PTS_PER_BEND):
    """(tangent, shortening) of one rounded 90 deg corner: the bend starts
    `tangent` before the sharp corner and ends `tangent` after it, and the
    rounded path is `shortening` shorter than the sharp one."""
    tangent = curves.bend_tangent_length(bend_radius, 90.0, style, num_pts)
    # Measured on a reference corner rounded by round_polyline itself: the
    # discretized bend does not end exactly `tangent` past the corner, and
    # that offset changes the next straight's length, so an analytic
    # 2 * tangent - bend_length would drift by ~0.02 um per corner.
    arm = 2.0 * tangent + 1.0
    sharp = [pya.DPoint(-arm, 0.0), pya.DPoint(0.0, 0.0), pya.DPoint(0.0, arm)]
    rounded = curves.round_polyline(sharp, bend_radius, style=style, num_pts_per_bend=num_pts)
    return tangent, 2.0 * arm - curves.polyline_length(rounded)


def min_segment_between_corners(bend_radius: float, style: str = "euler") -> float:
    """The shortest straight segment that fits a rounded corner at each end
    -- the floor for a meander's run length and pitch."""
    tangent, _ = corner_metrics(bend_radius, style)
    return 2.0 * tangent


def _unit(heading_deg: float):
    rad = math.radians(heading_deg)
    return math.cos(rad), math.sin(rad)


def meander_waypoints(start: pya.DPoint, heading_deg: float, total_length: float,
                      run_length: float, pitch: float, bend_radius: float,
                      style: str = "euler", side: int = 1, lead_length: float = None,
                      sideways: bool = False):
    """Sharp-cornered waypoints of a serpentine starting at `start`,
    heading `heading_deg`, whose rounded centerline is `total_length` long.

    Default shape: a straight lead of `lead_length` (default: the minimum
    that fits one bend), then runs of `run_length` perpendicular to the
    heading -- the first toward `side` (+1 = left of the heading, -1 =
    right) -- joined by steps of `pitch` along the heading. It advances
    along the heading and spans `run_length` to one side of the lead.

    sideways=True: the runs are parallel to the heading instead -- out
    along it, back against it, ... -- and the meander advances by `pitch`
    toward `side`. The first run is the lead (`lead_length`, default
    `run_length`), so the meander never extends more than that along the
    heading.

    The last segment is cut to length. When what is left is too short to
    turn once more, the previous segment is lengthened instead, by less
    than one bend tangent length -- so the last run can stick out past
    `run_length` by that much.
    """
    if total_length <= 0:
        raise InvalidGeometryError(f"meander: total_length must be > 0, got {total_length}")
    if side not in (1, -1):
        raise InvalidGeometryError(f"meander: side must be +1 or -1, got {side}")

    tangent, shortening = corner_metrics(bend_radius, style)
    floor = 2.0 * tangent + _EPS
    if run_length < floor or pitch < floor:
        raise InvalidGeometryError(
            f"meander: run_length ({run_length:.4g}) and pitch ({pitch:.4g}) must be at least "
            f"{floor:.4g} um to fit two {style} bends of radius {bend_radius:.4g} um"
        )
    if lead_length is not None:
        lead = float(lead_length)
    else:
        lead = run_length if sideways else tangent + _EPS
    if lead < tangent + _EPS and total_length > lead:
        raise InvalidGeometryError(
            f"meander: lead_length ({lead:.4g}) must be at least {tangent:.4g} um to fit a bend"
        )

    def segment(k):
        """(heading, nominal length) of segment k; segment 0 is the lead."""
        if k == 0:
            return heading_deg, lead
        if sideways:
            # lead (out), pitch, run back, pitch, run out, ...
            if k % 2 == 1:
                return heading_deg + 90.0 * side, pitch
            return (heading_deg + 180.0 if (k // 2) % 2 == 1 else heading_deg), run_length
        # lead, run, pitch, run, pitch, ... with runs alternating sides
        if k % 2 == 0:
            return heading_deg, pitch
        return heading_deg + (90.0 if (k // 2) % 2 == 0 else -90.0) * side, run_length

    # Ending on segment k with length x (no corner after it) gives a
    # rounded length of  sum(nominal[0..k-1]) + x - k * shortening.
    lengths = []
    done_before = 0.0
    k = 0
    while True:
        _, nominal = segment(k)
        x = total_length - done_before + k * shortening
        if x <= nominal + _EPS:
            if k == 0 or x >= tangent + _EPS:
                lengths.append(x)
            else:
                # Too short to turn into segment k: drop that corner and
                # lengthen segment k - 1 instead.
                lengths[-1] = total_length - (done_before - lengths[-1]) + (k - 1) * shortening
            break
        lengths.append(nominal)
        done_before += nominal
        k += 1

    points = [pya.DPoint(start.x, start.y)]
    for index, length in enumerate(lengths):
        ux, uy = _unit(segment(index)[0])
        last = points[-1]
        points.append(pya.DPoint(last.x + length * ux, last.y + length * uy))
    return points
