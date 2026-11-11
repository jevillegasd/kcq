import json

import pya
import pytest

from kcq.assembly import junction_positions as jp
from kcq.assembly.tech_config import load_assembly_config
from kcq.gui import assembly_form
from kcq.utils.errors import KcqConfigError

PH = "junction_placeholder"
DA = (99, 0)


def _place(layout, parent, child, x, y, rot=0, mirror=False):
    parent.insert(pya.DCellInstArray(child.cell_index(), pya.DCplxTrans(1, rot, mirror, x, y)))


def _layout():
    """TOP with a design area (-1000..1000)^2, placeholders at several
    hierarchy levels, a stacked duplicate, a copy-renamed placeholder, an
    array, and an unrelated cell."""
    layout = pya.Layout()
    layout.dbu = 0.001
    top_cell = layout.create_cell("TOP")
    top_cell.shapes(layout.layer(*DA)).insert(pya.DBox(-1000, -1000, 1000, 1000))

    ph = layout.create_cell(PH)
    ph.shapes(layout.layer(98, 0)).insert(pya.DBox(-50, -50, 50, 50))
    copy = layout.create_cell(PH + "$1")  # as KLayout names a copied cell
    other = layout.create_cell("junction_placeholder_old")  # must not match the default name

    _place(layout, top_cell, ph, 0, 500)          # real, top row
    _place(layout, top_cell, copy, -500, 0)       # real, middle row, left
    _place(layout, top_cell, ph, 2000, 0)         # test
    _place(layout, top_cell, ph, 2000, 0)         # stacked duplicate of the above
    _place(layout, top_cell, other, 0, 0)         # ignored

    child = layout.create_cell("CHILD")
    _place(layout, child, ph, 100, 0)
    # rotated by 90 deg and moved: child placeholder (100, 0) -> (0, 100) -> (300, -400)
    _place(layout, top_cell, child, 300, -500, rot=90)
    # 2x1 array of the child: placeholders at (100, -3000) and (300, -3000)
    top_cell.insert(pya.DCellInstArray(child.cell_index(), pya.DTrans(pya.DVector(0, -3000)),
                                       pya.DVector(200, 0), pya.DVector(0, 0), 2, 1))
    return layout, top_cell


def test_find_types_hierarchy_and_sorting():
    layout, _ = _layout()
    result = jp.find_junction_placeholders(layout, PH, DA)
    assert result.items == [
        (0.0, 500.0, "real_qubit"),
        (-500.0, 0.0, "real_qubit"),
        (300.0, -400.0, "real_qubit"),
        (2000.0, 0.0, "test_structure"),
        (100.0, -3000.0, "test_structure"),
        (300.0, -3000.0, "test_structure"),
    ]
    assert result.stacked_duplicates == 1
    assert (result.real_count, result.test_count) == (3, 3)
    assert result.top_cells == ["TOP"]
    assert result.cell_names == [PH, PH + "$1"]
    assert result.design_area_found


def test_missing_design_area_layer_is_reported():
    layout, _ = _layout()
    result = jp.find_junction_placeholders(layout, PH, (98, 7))  # layer absent from the layout
    assert not result.design_area_found
    assert result.real_count == 0 and result.test_count == 6


def test_keep_duplicates_and_custom_name():
    layout, _ = _layout()
    assert len(jp.find_junction_placeholders(layout, PH, DA, keep_duplicates=True).items) == 7
    old = jp.find_junction_placeholders(layout, "JUNCTION_PLACEHOLDER_OLD", pya.LayerInfo(*DA))
    assert old.items == [(0.0, 0.0, "real_qubit")]
    assert len(jp.find_junction_placeholders(layout, "junction_placeholder*", DA).items) == 7


@pytest.mark.parametrize("name, pattern, expected", [
    ("junction_placeholder", "junction_placeholder", True),
    ("Junction_Placeholder$12", "junction_placeholder", True),
    ("junction_placeholder_2", "junction_placeholder", False),
    ("jj_ph_a", "jj_ph_*", True),
])
def test_matches_cell_name(name, pattern, expected):
    assert jp.matches_cell_name(name, pattern) is expected


def test_restrict_to_given_cell_and_missing_cell():
    layout, _ = _layout()
    child_only = jp.find_junction_placeholders(layout, PH, DA, top_cells=[layout.cell("CHILD")])
    assert child_only.items == [(100.0, 0.0, "test_structure")]  # own coordinates, no design area
    assert jp.find_junction_placeholders(layout, "nothing", DA).items == []


def test_real_qubit_wins_over_stacked_test_structure():
    layout = pya.Layout()
    top_cell = layout.create_cell("TOP")
    top_cell.shapes(layout.layer(*DA)).insert(pya.DBox(-60, -60, 60, 60))
    other = layout.create_cell("OTHER")  # second top cell, no design area
    ph = layout.create_cell(PH)
    for cell_ in (top_cell, other):
        _place(layout, cell_, ph, 0, 0)
    result = jp.find_junction_placeholders(layout, PH, DA)
    assert result.items == [(0.0, 0.0, "real_qubit")]
    assert sorted(result.top_cells) == ["OTHER", "TOP"]


def test_entries_and_json_roundtrip(tmp_path):
    items = [(5.0, 0.0, "test_structure"), (0.0, 0.0, "real_qubit"), (-5.0, 10.0, "test_structure")]
    entries = jp.build_entries(items)
    assert [e["josephson_junction_number"] for e in entries] == [1, 2, 3]
    assert [e["position"] for e in entries] == [{"x": 0.0, "y": 0.0}, {"x": -5.0, "y": 10.0}, {"x": 5.0, "y": 0.0}]
    assert entries[0] == {"josephson_junction_number": 1, "qubit_number": None, "type": "real_qubit",
                          "position": {"x": 0.0, "y": 0.0}}

    path = jp.write_positions(items, tmp_path / "pos.json")
    assert json.loads(open(path, encoding="utf-8").read()) == entries


def test_read_layout(tmp_path):
    layout, _ = _layout()
    gds = tmp_path / "die.gds"
    layout.write(str(gds))
    assert len(jp.find_junction_placeholders(jp.read_layout(gds), PH, DA).items) == 6
    with pytest.raises(KcqConfigError):
        jp.read_layout(tmp_path / "missing.gds")


class TestForm:
    @pytest.fixture
    def defaults(self):
        return assembly_form.extract_defaults(load_assembly_config("kcq"))

    def test_defaults_come_from_tech(self, defaults):
        assert defaults["placeholder_cell"] == "junction_placeholder"
        assert defaults["design_area_layer"] == "99/0"

    @pytest.mark.parametrize("text, expected", [("98/0", (98, 0)), ("98.1", (98, 1)), ("98", (98, 0)),
                                                ("a/b", None), ("1/2/3", None), ("-1/0", None)])
    def test_parse_layer(self, text, expected):
        assert assembly_form.parse_layer_str(text) == expected

    def test_output_defaults_next_to_source(self, defaults, tmp_path):
        gds = tmp_path / "frame.GDS"
        gds.write_bytes(b"")
        s = assembly_form.extract_settings_from_fields(dict(defaults, gds=str(gds), keep_duplicates="1"))
        assert s.output_json == str(tmp_path / "frame.json")
        assert s.keep_duplicates is True and s.placeholder_cell == PH and s.design_area_layer == (99, 0)
        s = assembly_form.extract_settings_from_fields(defaults, layout_filename=str(tmp_path / "open.gds"))
        assert s.gds is None and s.output_json == str(tmp_path / "open.json")

    @pytest.mark.parametrize("overrides", [
        {}, {"placeholder_cell": " "}, {"design_area_layer": ""},
        {"gds": "missing.gds"},
    ])
    def test_invalid(self, defaults, overrides):
        # {}: no GDS, unsaved layout and no output file
        with pytest.raises(KcqConfigError):
            assembly_form.extract_settings_from_fields(dict(defaults, **overrides))
