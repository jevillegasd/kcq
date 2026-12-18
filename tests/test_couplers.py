"""Tests for the hammer and hugger coupling capacitors: the geometry in
kcq.geometry.couplers and the HammerCoupler / HuggerCoupler PCells."""

import math

import pya
import pytest

from kcq.geometry import couplers, pins
from kcq.utils import pcell_loader, xml_parser
from kcq.utils.errors import InvalidGeometryError

DBU = 0.001
TRACE, GAP = 10.0, 6.0


@pytest.fixture(scope="module", autouse=True)
def _register_kcq_library():
    pcell_loader.register_library("kcq")


def _um2(region):
    return region.area() * DBU * DBU


class TestSizingRules:
    def test_hammer_rule_reproduces_thesis_figure_sizes(self):
        # Fig. 2.3(a): s_ha = 27.3 and 86.3 um
        assert couplers.hammer_pad_width(27.3) == pytest.approx(16.52, abs=0.01)
        assert couplers.hammer_pad_width(86.3) == pytest.approx(29.38, abs=0.01)

    def test_hugger_rule(self):
        assert couplers.hugger_pad_width(218.6) == pytest.approx(3.2 * math.sqrt(208.6))
        assert couplers.hugger_pad_width(5.0) == 0.0


class TestHammer:
    def _build(self, **kw):
        args = dict(trace_width=TRACE, gap_width=GAP, pad_size=30.0, pad_width=17.0,
                    pad_gap=6.0, lead_length=20.0, dbu=DBU)
        args.update(kw)
        return couplers.hammer(**args)

    def test_two_separate_metal_islands(self):
        geometry = self._build()
        assert geometry.metal.count() == 2

    def test_pad_area(self):
        geometry = self._build()
        leads = 2 * 20.0 * TRACE
        assert _um2(geometry.metal) == pytest.approx(2 * 30.0 * 17.0 + leads)

    def test_envelope_contains_metal_and_leaves_a_gap(self):
        geometry = self._build()
        assert (geometry.metal - geometry.envelope).is_empty()
        assert not (geometry.envelope - geometry.metal).is_empty()

    def test_pins_face_outward_at_half_extent(self):
        geometry = self._build()
        p1, p2 = geometry.pins
        assert geometry.half_extent == pytest.approx(3.0 + 17.0 + 20.0)
        assert (p1.name, p1.position.x, p1.angle_deg) == ("P1", pytest.approx(-40.0), 180.0)
        assert (p2.name, p2.position.x, p2.angle_deg) == ("P2", pytest.approx(40.0), 0.0)

    def test_transform_moves_pins(self):
        geometry = self._build(trans=pya.DCplxTrans(1.0, 90.0, False, 100.0, 0.0))
        p1, p2 = geometry.pins
        assert p2.position.x == pytest.approx(100.0)
        assert p2.position.y == pytest.approx(40.0)
        assert p2.angle_deg == pytest.approx(90.0)
        assert p1.angle_deg == pytest.approx(270.0)

    def test_pad_narrower_than_trace_raises(self):
        with pytest.raises(InvalidGeometryError, match="pad_size"):
            self._build(pad_size=5.0)


class TestHugger:
    def _build(self, **kw):
        args = dict(trace_width=TRACE, gap_width=GAP, pad_length=200.0, pad_width=44.0,
                    pad_gap=6.0, wrap_width=10.0, lead_length=20.0, dbu=DBU)
        args.update(kw)
        return couplers.hugger(**args)

    def test_two_separate_metal_islands(self):
        assert self._build().metal.count() == 2

    def test_inner_pad_is_wrapped_on_three_sides(self):
        geometry = self._build()
        # Probe just outside the inner pad: metal (the C) above, below and
        # at P1's side, but only the inner pad's own lead toward P2.
        def metal_at(x, y):
            box = pya.DBox(x - 0.5, y - 0.5, x + 0.5, y + 0.5).to_itype(DBU)
            return not (geometry.metal & pya.Region(box)).is_empty()
        c_arm = 22.0 + 6.0 + 5.0  # half pad width + gap + half wrap width
        assert metal_at(0.0, 100.0 + 6.0 + 5.0)
        assert metal_at(0.0, -(100.0 + 6.0 + 5.0))
        assert metal_at(-c_arm, 0.0)
        assert metal_at(c_arm, 0.0)        # the inner pad's lead, through the opening
        assert metal_at(c_arm, 50.0)       # the C's arm beside the opening

    def test_pins(self):
        geometry = self._build()
        assert geometry.half_extent == pytest.approx(22.0 + 6.0 + 10.0 + 20.0)
        assert [p.name for p in geometry.pins] == ["P1", "P2"]


class TestCouplerPCells:
    @pytest.mark.parametrize("name", ["HammerCoupler", "HuggerCoupler"])
    def test_registered_with_two_pins_and_sized_from_xml(self, name):
        layout = pya.Layout()
        layout.dbu = DBU
        layout.technology_name = "kcq"
        found = {}
        for cpw_name in ("resonator", "feedline"):
            cell = layout.create_cell(name, "kcq", {"cpw_name": cpw_name})
            assert cell is not None
            pin_list = pins.get_pins(cell, layout)
            assert sorted(p.name for p in pin_list) == ["P1", "P2"]
            found[cpw_name] = pin_list[0].width
            assert not cell.shapes(layout.layer(1, 1)).is_empty()
            assert not cell.shapes(layout.layer(1, 0)).is_empty()
        for cpw_name, width in found.items():
            assert width == pytest.approx(xml_parser.get_cpw_params("kcq", cpw_name)["trace_width"])

    def test_gap_never_covers_metal(self):
        layout = pya.Layout()
        layout.dbu = DBU
        layout.technology_name = "kcq"
        for name in ("HammerCoupler", "HuggerCoupler"):
            cell = layout.create_cell(name, "kcq", {})
            metal = pya.Region(cell.shapes(layout.layer(1, 1)))
            gap = pya.Region(cell.shapes(layout.layer(1, 0)))
            assert (metal & gap).is_empty()
