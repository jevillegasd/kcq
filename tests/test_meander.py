"""Tests for kcq.geometry.meander: serpentine waypoints whose rounded
centerline has an exact length."""

import pya
import pytest

from kcq.geometry import curves, meander
from kcq.utils.errors import InvalidGeometryError


def _rounded_length(waypoints, radius, style):
    return curves.polyline_length(curves.round_polyline(waypoints, radius, style=style))


@pytest.mark.parametrize("radius,style,pitch", [(80.0, "euler", 310.0), (50.0, "euler", 200.0),
                                                (25.0, "arc", 60.0)])
@pytest.mark.parametrize("sideways", [False, True])
@pytest.mark.parametrize("total", [40.0, 1000.0, 1449.6, 2345.678, 5000.0])
def test_rounded_length_is_exact(radius, style, pitch, sideways, total):
    waypoints = meander.meander_waypoints(pya.DPoint(10.0, -5.0), 270.0, total, 400.0, pitch,
                                          radius, style, side=-1, sideways=sideways)
    assert _rounded_length(waypoints, radius, style) == pytest.approx(total, abs=1e-6)


def test_short_total_is_a_straight_lead():
    waypoints = meander.meander_waypoints(pya.DPoint(0.0, 0.0), 0.0, 120.0, 400.0, 310.0, 80.0,
                                          lead_length=200.0)
    assert len(waypoints) == 2
    assert waypoints[1].x == pytest.approx(120.0)


def test_default_mode_spans_run_length_to_the_requested_side():
    waypoints = meander.meander_waypoints(pya.DPoint(0.0, 0.0), 90.0, 4000.0, 400.0, 310.0, 80.0,
                                          side=1)
    xs = [p.x for p in waypoints]
    tangent, _ = meander.corner_metrics(80.0)
    assert min(xs) >= -400.0 - tangent  # side=+1 of a +y heading is -x
    assert max(xs) <= 1e-9
    assert all(b.y >= a.y - 1e-9 for a, b in zip(waypoints, waypoints[1:]))  # never goes back


def test_sideways_mode_stays_within_one_run_along_the_heading():
    waypoints = meander.meander_waypoints(pya.DPoint(0.0, 0.0), 90.0, 4000.0, 400.0, 310.0, 80.0,
                                          side=1, sideways=True)
    tangent, _ = meander.corner_metrics(80.0)
    ys = [p.y for p in waypoints]
    assert min(ys) >= -1e-9
    assert max(ys) <= 400.0 + tangent
    assert waypoints[-1].x < -310.0  # advanced to the left


def test_pitch_below_two_bends_raises():
    with pytest.raises(InvalidGeometryError, match="pitch"):
        meander.meander_waypoints(pya.DPoint(0.0, 0.0), 0.0, 2000.0, 400.0, 100.0, 80.0)


def test_min_segment_matches_two_tangents():
    tangent, shortening = meander.corner_metrics(50.0, "euler")
    assert meander.min_segment_between_corners(50.0, "euler") == pytest.approx(2.0 * tangent)
    assert 0.0 < shortening < 2.0 * tangent
