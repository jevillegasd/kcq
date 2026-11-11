import csv
import json

import pya
import pytest

from kcq.assembly import junction_config as jc
from kcq.assembly import rt_export as rt
from kcq.assembly import wafer
from kcq.assembly.junctions import place_junctions
from kcq.assembly.tech_config import load_assembly_config
from kcq.assembly.junction_positions import read_layout
from kcq.gui import assembly_form
from kcq.utils import pcell_loader
from kcq.utils.errors import KcqConfigError

HALF = 2500.0  # 5 mm die
GAP = 500.0
PITCH = 2 * HALF + GAP

def _jj(width_b, **extra):
    return {"pcell": "Manhattan",
            "parameters": {"junction_width_b": width_b, "junction_width_t": round(width_b + 0.05, 4)},
            **extra}


PARAMS = {
    "default_parameters": _jj(0.25),
    "qubit_parameters": {
        "q0": _jj(0.2, target_resistance_ohm=12500, target_critical_current_nA=25.0, target_frequency_ghz=5.2),
        "q1": _jj(0.25, target_resistance_ohm=11200),
    },
    "junction_overrides": {"3": _jj(0.3, target_resistance_ohm=9000)},
}
POSITIONS = [
    {"josephson_junction_number": 1, "qubit_number": "q0", "type": "real_qubit", "position": {"x": -1000.0, "y": 500.0}},
    {"josephson_junction_number": 2, "qubit_number": "q1", "type": "real_qubit", "position": {"x": 1000.0, "y": 500.0}},
    {"josephson_junction_number": 3, "qubit_number": None, "type": "test_structure", "position": {"x": 0.0, "y": -2000.0}},
]


@pytest.fixture(scope="module", autouse=True)
def _register_kcq_library():
    pcell_loader.register_library("kcq")


@pytest.fixture(scope="module")
def cfg():
    return load_assembly_config("kcq")


def _frame_gds(path):
    """5 mm frame with a die-local cell named like a marker (must be ignored)."""
    layout = pya.Layout()
    layout.dbu = 0.001
    frame = layout.create_cell("TOP")
    frame.shapes(layout.layer(1, 0)).insert(pya.DBox(-HALF, -HALF, HALF, HALF))
    local = layout.create_cell("alignment_marker_local")
    local.shapes(layout.layer(1, 0)).insert(pya.DBox(-5, -5, 5, 5))
    frame.insert(pya.DCellInstArray(local.cell_index(), pya.DTrans(2000.0, 2000.0)))
    layout.write(str(path))
    return str(path)


def _build(tmp_path, cfg, rows=2, cols=3, positions=POSITIONS):
    params = tmp_path / "params.json"
    params.write_text(json.dumps(PARAMS))
    pos = tmp_path / "positions.json"
    pos.write_text(json.dumps(positions))
    layout = pya.Layout()
    layout.dbu = 0.001
    layout.technology_name = "kcq"
    settings = wafer.WaferSettings(
        frame_gds=_frame_gds(tmp_path / "frame.gds"), params_json=str(params), positions_json=str(pos),
        sample_size_um=(30000.0, 30000.0), rows=rows, cols=cols, die_gap_um=(GAP, GAP), column_variation="1")
    result = wafer.build_wafer(layout, settings, cfg)
    return layout, result.wafer_cell


def _export(layout, top_cell, positions=POSITIONS, **kw):
    return rt.extract_rt_parameters(layout, top_cell, positions, PARAMS, **kw)


def test_junction_targets_come_from_the_resolved_entry():
    assert jc.junction_targets(PARAMS, "q0", 1) == {
        "target_resistance_ohm": 12500, "target_critical_current_nA": 25.0, "target_frequency_ghz": 5.2}
    assert jc.junction_targets(PARAMS, "q1", 3)["target_resistance_ohm"] == 9000
    assert jc.junction_targets(PARAMS) == dict.fromkeys(jc.TARGET_KEYS)


def test_wafer_export(tmp_path, cfg):
    layout, wafer_cell = _build(tmp_path, cfg)
    export = _export(layout, wafer_cell)

    assert export.top_cell == "multi_die_wafer"
    assert export.die_count == 6 and len(export.junctions) == 6 * 3
    assert export.unmatched == 0 and export.warnings == []
    assert len(export.markers) == 3 * 4  # the die-local marker cell is ignored
    assert export.marker_cells == ["alignment_marker"]
    assert export.markers[0] == (-1.5 * PITCH, PITCH)  # top left first

    first = export.junctions[0]  # die row 1 (top), column 1 (left), junction 1
    assert first.die == (1, 1) and first.josephson_junction_number == 1
    assert first.qubit_number == "q0" and first.type == "real_qubit"
    assert first.position_in_die == (-1000.0, 500.0)
    assert first.position == (-PITCH - 1000.0, PITCH / 2 + 500.0)
    assert first.targets["target_resistance_ohm"] == 12500

    by_key = {(j.die, j.josephson_junction_number): j for j in export.junctions}
    # column sweep "1": +25 nm per column on the drawn width, nominal unchanged
    assert [by_key[((2, c), 1)].junction_width_b for c in (1, 2, 3)] == [0.2, 0.225, 0.25]
    assert {by_key[((2, c), 1)].nominal_junction_width_b for c in (1, 2, 3)} == {0.2}
    assert by_key[((1, 1), 2)].targets == {"target_resistance_ohm": 11200, "target_critical_current_nA": None,
                                           "target_frequency_ghz": None}
    j3 = by_key[((1, 3), 3)]
    assert j3.qubit_number is None and j3.type == "test_structure"
    assert j3.nominal_junction_width_b == 0.3 and j3.junction_width_b == 0.35
    assert j3.targets["target_resistance_ohm"] == 9000

    order = [(j.die, j.josephson_junction_number) for j in export.junctions]
    assert order == sorted(order)


def test_wafer_frame_and_markers(tmp_path, cfg):
    layout, wafer_cell = _build(tmp_path, cfg)  # 2 rows x 3 columns
    export = _export(layout, wafer_cell)

    assert export.sample_bbox == (-15000.0, -15000.0, 15000.0, 15000.0)
    assert export.die_grid() == {"rows": 2, "columns": 3, "pitch": {"x": PITCH, "y": PITCH},
                                 "die_size": {"x": 2 * HALF, "y": 2 * HALF}}
    assert [(d.row, d.column) for d in export.dies] == [(r, c) for r in (1, 2) for c in (1, 2, 3)]
    top_left = export.dies[0]
    assert top_left.origin == (-PITCH, PITCH / 2) and top_left.cell == "single_die_col1"
    assert top_left.bbox == (-PITCH - HALF, PITCH / 2 - HALF, -PITCH + HALF, PITCH / 2 + HALF)
    # junction positions are die origin + position_in_die
    first = export.junctions[0]
    assert first.position == (top_left.origin[0] + first.position_in_die[0],
                              top_left.origin[1] + first.position_in_die[1])

    # 4 x 3 marker field: corners are numbers 1, 4, 9, 12
    assert export.reference_markers() == [1, 4, 9, 12]
    arm = cfg.marker_arm_length_um / 2.0
    marker = export.marker_details[0]
    assert marker.position == export.markers[0] and marker.cell == "alignment_marker"
    assert marker.bbox == (marker.position[0] - arm, marker.position[1] - arm,
                           marker.position[0] + arm, marker.position[1] + arm)


def test_float_noise_is_removed(tmp_path, cfg):
    layout, wafer_cell = _build(tmp_path, cfg, rows=1, cols=1)
    noisy = json.loads(json.dumps(PARAMS))
    noisy["qubit_parameters"]["q0"]["parameters"]["junction_width_b"] = 0.17500000000000002
    noisy["qubit_parameters"]["q0"]["target_critical_current_nA"] = 25.000000000000004
    export = rt.extract_rt_parameters(layout, wafer_cell, POSITIONS, noisy)
    q0 = next(j for j in export.junctions if j.qubit_number == "q0")
    assert q0.nominal_junction_width_b == 0.175
    assert q0.targets["target_critical_current_nA"] == 25.0


def test_gds_roundtrip_gives_same_export(tmp_path, cfg):
    layout, wafer_cell = _build(tmp_path, cfg)
    gds = tmp_path / "wafer.gds"
    layout.write(str(gds))
    reread = read_layout(gds)
    top_cell = rt.wafer_top_cell(reread)
    assert rt.export_dict(_export(reread, top_cell)) == rt.export_dict(_export(layout, wafer_cell))


def test_unmatched_and_missing_positions(tmp_path, cfg):
    layout, wafer_cell = _build(tmp_path, cfg, rows=1, cols=2)
    export = _export(layout, wafer_cell, positions=POSITIONS[:2])  # junction 3 has no entry
    assert export.unmatched == 2
    unmatched = [j for j in export.junctions if j.josephson_junction_number is None]
    assert len(unmatched) == 2 and all(j.die and j.position_in_die == (0.0, -2000.0) for j in unmatched)
    assert unmatched[0].targets == dict.fromkeys(jc.TARGET_KEYS)
    assert any("no position of the positioning file" in w for w in export.warnings)

    extra = POSITIONS + [{"josephson_junction_number": 4, "position": {"x": 5.0, "y": 5.0}}]
    export = _export(layout, wafer_cell, positions=extra)
    assert sum("1 of 4 positions have no junction" in w for w in export.warnings) == 2


def test_single_die_layout_and_marker_pattern(cfg):
    layout = pya.Layout()
    layout.dbu = 0.001
    layout.technology_name = "kcq"
    die = layout.create_cell("my_chip")
    place_junctions(layout, die, POSITIONS, PARAMS, cfg=cfg)
    mark = layout.create_cell("CROSS")
    die.insert(pya.DCellInstArray(mark.cell_index(), pya.DTrans(-4000.0, 4000.0)))

    export = _export(layout, die)
    assert export.die_count == 0 and len(export.junctions) == 3
    assert all(j.die is None and j.position == j.position_in_die for j in export.junctions)
    assert [j.josephson_junction_number for j in export.junctions] == [1, 2, 3]
    assert export.markers == [] and any("No alignment marker" in w for w in export.warnings)
    assert export.dies == [] and export.die_grid() is None and export.sample_bbox is None
    assert export.reference_markers() == []
    assert _export(layout, die, marker_pattern="cro*").markers == [(-4000.0, 4000.0)]


def test_wafer_top_cell():
    layout = pya.Layout()
    layout.create_cell("multi_die_wafer_R3_C3")
    layout.create_cell("stray")
    assert rt.wafer_top_cell(layout).name == "multi_die_wafer_R3_C3"
    layout.create_cell("multi_die_wafer_other")
    with pytest.raises(KcqConfigError):
        rt.wafer_top_cell(layout)


def test_write_json_and_csv(tmp_path, cfg):
    layout, wafer_cell = _build(tmp_path, cfg, rows=1, cols=1)
    export = _export(layout, wafer_cell)
    path = rt.write_rt_json(export, tmp_path / "out.json", source="wafer.gds", params_json="p.json",
                            positions_json="pos.json")
    data = json.loads(open(path, encoding="utf-8").read())
    assert data["purpose"] == rt.PURPOSE
    assert data["junction_count"] == 3 and data["alignment_marker_count"] == 4
    arm = cfg.marker_arm_length_um / 2.0
    assert data["alignment_markers"][0] == {
        "marker_number": 1, "position": {"x": -PITCH / 2, "y": PITCH / 2}, "cell": "alignment_marker",
        "bbox": {"left": -PITCH / 2 - arm, "bottom": PITCH / 2 - arm, "right": -PITCH / 2 + arm,
                 "top": PITCH / 2 + arm}}
    assert data["alignment_reference_markers"] == [1, 2, 3, 4]
    assert data["wafer"]["sample"]["size"] == {"x": 30000.0, "y": 30000.0}
    assert data["wafer"]["die_grid"] == {"rows": 1, "columns": 1, "pitch": {"x": None, "y": None},
                                         "die_size": {"x": 2 * HALF, "y": 2 * HALF}}
    assert data["wafer"]["dies"] == [{"row": 1, "column": 1, "cell": "single_die_col1",
                                      "origin": {"x": 0.0, "y": 0.0},
                                      "bbox": {"left": -HALF, "bottom": -HALF, "right": HALF, "top": HALF}}]
    assert list(data["junctions"][0]) == [
        "josephson_junction_number", "qubit_number", "type", "die", "position", "position_in_die",
        "junction_width_b", "nominal_junction_width_b", *jc.TARGET_KEYS, "measured_resistance_ohm"]
    assert all(j["measured_resistance_ohm"] is None for j in data["junctions"])
    assert data["junctions"][0]["die"] == {"row": 1, "column": 1}

    junction_csv, marker_csv = rt.write_rt_csv(export, path)
    assert junction_csv == str(tmp_path / "out_junctions.csv")
    with open(junction_csv, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 3 and list(rows[0]) == list(rt.JUNCTION_CSV_COLUMNS)
    assert rows[0]["qubit_number"] == "q0" and rows[0]["measured_resistance_ohm"] == ""
    assert rows[2]["qubit_number"] == ""
    with open(marker_csv, newline="", encoding="utf-8") as f:
        markers = list(csv.DictReader(f))
    assert len(markers) == 4 and all(m["alignment_reference"] == "1" for m in markers)
    assert markers[0]["cell"] == "alignment_marker"


class TestForm:
    def test_defaults_reuse_build_wafer_files(self, tmp_path):
        state = str(tmp_path / "state.json")
        assembly_form.save_state("wafer", {"params_json": "p.json", "positions_json": "pos.json"}, state)
        defaults = assembly_form.rt_defaults(state)
        assert defaults["params_json"] == "p.json" and defaults["positions_json"] == "pos.json"
        assert defaults["marker_pattern"] == rt.DEFAULT_MARKER_PATTERN and defaults["write_csv"] == "1"

    @pytest.fixture
    def files(self, tmp_path):
        for name in ("wafer.gds", "p.json", "pos.json"):
            (tmp_path / name).write_text("")
        return {"gds": str(tmp_path / "wafer.gds"), "params_json": str(tmp_path / "p.json"),
                "positions_json": str(tmp_path / "pos.json"), "marker_pattern": "", "write_csv": "1"}

    def test_output_defaults_next_to_source(self, files, tmp_path):
        s = assembly_form.rt_settings_from_fields(files)
        assert s.output_json == str(tmp_path / "wafer_rt_resistance.json")
        assert s.write_csv and s.marker_pattern == rt.DEFAULT_MARKER_PATTERN
        s = assembly_form.rt_settings_from_fields(dict(files, gds=""), layout_filename=str(tmp_path / "w2.oas"))
        assert s.gds is None and s.output_json == str(tmp_path / "w2_rt_resistance.json")

    @pytest.mark.parametrize("overrides", [{"params_json": ""}, {"positions_json": ""},
                                           {"gds": "missing.gds"}, {"gds": ""}])
    def test_invalid(self, files, overrides):
        # {"gds": ""} without a layout file name: no output location
        with pytest.raises(KcqConfigError):
            assembly_form.rt_settings_from_fields(dict(files, **overrides))
