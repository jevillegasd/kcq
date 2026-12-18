"""Tests for the readout-resonator + Purcell-filter chain: the layout
builder in kcq.geometry.purcell_readout and the PurcellReadout PCell."""

import dataclasses

import pya
import pytest

from kcq.geometry import curves, pins
from kcq.geometry import purcell_readout as pr
from kcq.utils import metadata, pcell_loader, xml_parser
from kcq.utils.errors import KcqConfigError

DBU = 0.001


@pytest.fixture(scope="module", autouse=True)
def _register_kcq_library():
    pcell_loader.register_library("kcq")


@pytest.fixture(scope="module")
def spec():
    return pr.PurcellReadoutSpec(resonator=xml_parser.get_cpw_params("kcq", "resonator"),
                                 feedline=xml_parser.get_cpw_params("kcq", "feedline"))


def _variant(spec, **changes):
    return dataclasses.replace(spec, **changes)


class TestLengths:
    def test_centerlines_have_the_requested_lengths(self, spec):
        geometry = pr.build(spec, DBU)
        filter_length = curves.polyline_length(geometry.centerlines["filter"])
        readout_length = curves.polyline_length(geometry.centerlines["readout"])
        hugger_half = geometry.resolved["hugger_half_extent"]
        assert filter_length == pytest.approx(spec.l_pf - hugger_half + spec.l_pfg, abs=1e-6)
        assert readout_length == pytest.approx(spec.l_rr + spec.l_rrg, abs=1e-6)

    def test_taps_are_lpf_below_the_hugger_reference_plane(self, spec):
        geometry = pr.build(spec, DBU)
        r = geometry.resolved
        assert r["hugger_center_y"] - r["tap_y"] == pytest.approx(spec.l_pf)

    def test_pin_q_is_lrr_below_the_tap(self, spec):
        geometry = pr.build(spec, DBU)
        q = next(p for p in geometry.pins if p.name == "Q")
        assert geometry.resolved["tap_y"] - q.position.y == pytest.approx(spec.l_rr)
        assert q.angle_deg == 270.0

    def test_other_lengths_change_geometry(self, spec):
        a = pr.build(spec, DBU)
        b = pr.build(_variant(spec, l_rrg=spec.l_rrg + 500.0), DBU)
        assert b.metal.area() > a.metal.area()


class TestTopology:
    def test_feed_filter_and_readout_are_three_separate_conductors(self, spec):
        # Coupling is capacitive only: the hugger and hammer gaps must cut
        # the metal into exactly feed line / filter / readout resonator.
        assert pr.build(spec, DBU).metal.count() == 3

    def test_pins_with_and_without_feedline(self, spec):
        assert [p.name for p in pr.build(spec, DBU).pins] == ["F1", "F2", "Q"]
        geometry = pr.build(_variant(spec, feedline_length=0.0), DBU)
        assert [p.name for p in geometry.pins] == ["F", "Q"]

    def test_envelope_contains_metal(self, spec):
        geometry = pr.build(spec, DBU)
        assert (geometry.metal - geometry.envelope).is_empty()


class TestValidation:
    def test_lpf_shorter_than_the_hugger_raises(self, spec):
        with pytest.raises(KcqConfigError, match="l_pf"):
            pr.build(_variant(spec, l_pf=40.0), DBU)

    def test_readout_meander_reaching_the_feed_line_raises(self, spec):
        with pytest.raises(KcqConfigError, match="feed and the readout"):
            pr.build(_variant(spec, meander_run=1500.0, l_rrg=4000.0), DBU)

    def test_short_taps_raise(self, spec):
        with pytest.raises(KcqConfigError, match="tap_length"):
            pr.build(_variant(spec, tap_length=1.0, coupler_lead_length=1.0), DBU)

    def test_bend_radius_below_minimum_raises(self, spec):
        with pytest.raises(KcqConfigError, match="bend_radius"):
            pr.build(_variant(spec, bend_radius=10.0), DBU)

    def test_pitch_below_minimum_raises(self, spec):
        with pytest.raises(KcqConfigError, match="meander_pitch"):
            pr.build(_variant(spec, meander_pitch=100.0), DBU)

    def test_feed_and_resonator_must_share_layers(self, spec):
        other = dict(spec.feedline, layer="7/0")
        with pytest.raises(KcqConfigError, match="share layers"):
            pr.build(_variant(spec, feedline=other), DBU)

    def test_hugger_too_close_to_feedline_raises(self, spec):
        with pytest.raises(KcqConfigError, match="too close to the feed line"):
            pr.build(_variant(spec, feed_stub_length=0.0, coupler_lead_length=8.0,
                              tap_length=60.0), DBU)


def _taps(spec):
    r = pr.build(spec, DBU)
    return r.paths["readout"][0], r.paths["filter"][0]


def _readout_length(geometry):
    return curves.polyline_length(geometry.centerlines["readout"])


class TestEditablePaths:
    def test_default_paths_are_the_meander_and_reproduce_it(self, spec):
        auto = pr.build(spec, DBU)
        again = pr.build(_variant(spec, readout_path=auto.paths["readout"],
                                  filter_path=auto.paths["filter"]), DBU)
        assert (auto.metal ^ again.metal).is_empty()

    def test_custom_paths_keep_the_lengths(self, spec):
        t_r, t_f = _taps(spec)
        readout = [t_r, pya.DPoint(t_r.x, t_r.y + 600), pya.DPoint(t_r.x - 900, t_r.y + 600)]
        filtr = [t_f, pya.DPoint(t_f.x, t_f.y - 800), pya.DPoint(t_f.x + 700, t_f.y - 800)]
        geometry = pr.build(_variant(spec, readout_path=readout, filter_path=filtr), DBU)
        hugger_half = geometry.resolved["hugger_half_extent"]
        assert _readout_length(geometry) == pytest.approx(spec.l_rr + spec.l_rrg, abs=1e-6)
        assert curves.polyline_length(geometry.centerlines["filter"]) == pytest.approx(
            spec.l_pf - hugger_half + spec.l_pfg, abs=1e-6)
        # Only the end moved: the corners are where they were drawn.
        assert geometry.paths["readout"][1] == readout[1]
        assert geometry.paths["readout"][2].y == pytest.approx(readout[2].y)

    def test_start_is_pinned_to_the_tap_and_leaves_it_straight(self, spec):
        t_r, _ = _taps(spec)
        drawn = [pya.DPoint(t_r.x + 13, t_r.y - 7), pya.DPoint(t_r.x + 25, t_r.y + 700),
                 pya.DPoint(t_r.x - 900, t_r.y + 700)]
        path = pr.build(_variant(spec, readout_path=drawn), DBU).paths["readout"]
        assert path[0] == t_r
        assert path[1].x == pytest.approx(t_r.x)

    def test_too_long_path_is_cut_and_loses_corners(self, spec):
        t_r, _ = _taps(spec)
        drawn = [t_r, pya.DPoint(t_r.x, t_r.y + 600), pya.DPoint(t_r.x - 1600, t_r.y + 600),
                 pya.DPoint(t_r.x - 1600, t_r.y - 400)]
        geometry = pr.build(_variant(spec, readout_path=drawn, l_rrg=1800.0), DBU)
        assert len(geometry.paths["readout"]) == 3
        assert _readout_length(geometry) == pytest.approx(spec.l_rr + 1800.0, abs=1e-6)

    def test_path_leaving_its_tap_backwards_raises(self, spec):
        t_r, _ = _taps(spec)
        with pytest.raises(KcqConfigError, match="must leave its tap"):
            pr.build(_variant(spec, readout_path=[t_r, pya.DPoint(t_r.x, t_r.y - 300)]), DBU)

    def test_path_running_into_itself_raises(self, spec):
        t_r, _ = _taps(spec)
        drawn = [t_r, pya.DPoint(t_r.x, t_r.y + 800), pya.DPoint(t_r.x - 400, t_r.y + 800),
                 pya.DPoint(t_r.x - 400, t_r.y - 800), pya.DPoint(t_r.x + 400, t_r.y - 800)]
        with pytest.raises(KcqConfigError, match="passes within"):
            pr.build(_variant(spec, readout_path=drawn, l_rrg=4000.0), DBU)

    def test_path_crossing_the_filter_raises(self, spec):
        t_r, _ = _taps(spec)
        drawn = [t_r, pya.DPoint(t_r.x, t_r.y + 300), pya.DPoint(t_r.x + 900, t_r.y + 300)]
        with pytest.raises(KcqConfigError, match="filter and the readout"):
            pr.build(_variant(spec, readout_path=drawn), DBU)


def _declaration():
    return pya.Library.library_by_name("kcq", "kcq").layout().pcell_declaration("PurcellReadout")


def _coerce(declaration, layout, values):
    names = [p.name for p in declaration.get_parameters()]
    out = declaration.coerce_parameters(layout, [values[n] for n in names])
    return dict(zip(names, out))


class TestPCellPaths:
    def test_editing_a_path_switches_to_custom_and_back(self):
        layout = pya.Layout()
        layout.dbu = DBU
        layout.technology_name = "kcq"
        decl = _declaration()
        values = {p.name: p.default for p in decl.get_parameters()}

        values = _coerce(decl, layout, values)  # fills the paths with the meander
        meander = list(values["readout_path"].each_point())
        assert len(meander) > 2 and not values["custom_paths"]

        t_r = meander[0]
        edited = [t_r, pya.DPoint(t_r.x, t_r.y + 600), pya.DPoint(t_r.x - 500, t_r.y + 600)]
        values["readout_path"] = pya.DPath(edited, 1.0)
        values = _coerce(decl, layout, values)
        assert values["custom_paths"]
        fitted = list(values["readout_path"].each_point())
        assert len(fitted) == 3 and fitted[1] == edited[1]
        assert fitted[2].x < edited[2].x  # extended to keep Lrrg

        values["custom_paths"] = False
        values = _coerce(decl, layout, values)
        assert not values["custom_paths"]
        assert list(values["readout_path"].each_point()) == meander

    def test_custom_path_reaches_the_layout(self):
        layout = pya.Layout()
        layout.dbu = DBU
        layout.technology_name = "kcq"
        default = layout.create_cell("PurcellReadout", "kcq", {})
        t_r = pr.build(pr.PurcellReadoutSpec(
            resonator=xml_parser.get_cpw_params("kcq", "resonator"),
            feedline=xml_parser.get_cpw_params("kcq", "feedline")), DBU).paths["readout"][0]
        path = pya.DPath([t_r, pya.DPoint(t_r.x, t_r.y + 600),
                          pya.DPoint(t_r.x - 500, t_r.y + 600)], 1.0)
        custom = layout.create_cell("PurcellReadout", "kcq",
                                    {"custom_paths": True, "readout_path": path})
        metal_li = layout.layer(1, 1)
        a = pya.Region(default.shapes(metal_li))
        b = pya.Region(custom.shapes(metal_li))
        assert not b.is_empty() and not (a ^ b).is_empty()
        q = {c: next(p for p in pins.get_pins(c, layout) if p.name == "Q").position
             for c in (default, custom)}
        assert q[default] == q[custom]


class TestPCell:
    def test_produces_geometry_pins_and_metadata(self):
        layout = pya.Layout()
        layout.dbu = DBU
        layout.technology_name = "kcq"
        cell = layout.create_cell("PurcellReadout", "kcq", {})
        assert cell is not None
        metal = pya.Region(cell.shapes(layout.layer(1, 1)))
        gap = pya.Region(cell.shapes(layout.layer(1, 0)))
        assert metal.merged().count() == 3
        assert (metal & gap).is_empty()
        assert sorted(p.name for p in pins.get_pins(cell, layout)) == ["F1", "F2", "Q"]
        assert metadata.read_pointer(cell, layout) is not None

    def test_lengths_reach_the_layout(self):
        layout = pya.Layout()
        layout.dbu = DBU
        layout.technology_name = "kcq"
        short = layout.create_cell("PurcellReadout", "kcq", {"l_rr": 1000.0})
        long_ = layout.create_cell("PurcellReadout", "kcq", {"l_rr": 1500.0})
        q_short = next(p for p in pins.get_pins(short, layout) if p.name == "Q")
        q_long = next(p for p in pins.get_pins(long_, layout) if p.name == "Q")
        assert q_short.position.y - q_long.position.y == pytest.approx(500.0, abs=1e-3)
