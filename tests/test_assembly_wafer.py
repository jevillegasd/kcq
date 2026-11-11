import json

import pya
import pytest

from kcq.assembly import wafer
from kcq.assembly.tech_config import load_assembly_config
from kcq.gui import assembly_form
from kcq.utils import pcell_loader
from kcq.utils.errors import KcqConfigError

FRAME_SIZE = 10000.0


@pytest.fixture(scope="module", autouse=True)
def _register_kcq_library():
    pcell_loader.register_library("kcq")


@pytest.fixture(scope="module")
def cfg():
    return load_assembly_config("kcq")


def _write_gds(path, name, half, layer=(1, 0), with_extra_top=False):
    layout = pya.Layout()
    layout.dbu = 0.001
    top = layout.create_cell(name)
    top.shapes(layout.layer(*layer)).insert(pya.DBox(-half, -half, half, half))
    if with_extra_top:
        layout.create_cell("STRAY").shapes(layout.layer(*layer)).insert(pya.DBox(0, 0, 1, 1))
    layout.write(str(path))
    return str(path)


@pytest.fixture
def inputs(tmp_path):
    frame = _write_gds(tmp_path / "frame.gds", "TOP", FRAME_SIZE / 2)
    bridge = _write_gds(tmp_path / "bridge.gds", "BRIDGE", 20.0, layer=(8, 0))
    params = tmp_path / "params.json"
    params.write_text(json.dumps({"default_parameters": {
        "pcell": "Manhattan", "parameters": {"junction_width_b": 0.25, "junction_width_t": 0.3}}}))
    positions = tmp_path / "positions.json"
    positions.write_text(json.dumps([{"position": {"x": -1000.0, "y": 0.0}},
                                     {"position": {"x": 1000.0, "y": 0.0}}]))
    inserts = tmp_path / "inserts.json"
    inserts.write_text(json.dumps([{"gds": "bridge.gds", "x": 0.0, "y": 1000.0}]))
    return {"frame": frame, "bridge": bridge, "params": str(params), "positions": str(positions),
            "inserts": str(inserts), "dir": tmp_path}


def _new_layout():
    layout = pya.Layout()
    layout.dbu = 0.001
    layout.technology_name = "kcq"
    return layout


def _children(layout, cell, prefix):
    return [i for i in cell.each_inst() if layout.cell(i.cell_index).name.startswith(prefix)]


def test_geometry_helpers():
    assert wafer.die_pitch((10000.0, 8000.0), (400.0, 300.0)) == (10400.0, 8300.0)
    xs, ys = wafer.die_origins(2, 3, (100.0, 50.0))
    assert xs == [-100.0, 0.0, 100.0] and ys == [-25.0, 25.0]
    assert len(wafer.marker_positions(2, 3, (100.0, 50.0))) == 3 * 4
    assert (-150.0, -50.0) in wafer.marker_positions(2, 3, (100.0, 50.0))


def test_build_wafer_full(inputs, cfg):
    layout = _new_layout()
    settings = wafer.WaferSettings(
        frame_gds=inputs["frame"], params_json=inputs["params"], positions_json=inputs["positions"],
        title="FAB1", sample_size_um=(45000.0, 45000.0), rows=2, cols=3, die_gap_um=(400.0, 600.0),
        inserts_json=inputs["inserts"])
    result = wafer.build_wafer(layout, settings, cfg)
    wafer_cell = result.wafer_cell

    assert result.die_size_um == (FRAME_SIZE, FRAME_SIZE)
    assert result.pitch_um == (FRAME_SIZE + 400.0, FRAME_SIZE + 600.0)
    assert result.junction_count == 2 * 3 * 2
    assert result.warnings == []

    dies = _children(layout, wafer_cell, "single_die_col")
    assert len(dies) == 6
    die_xs = sorted({round(i.dcplx_trans.disp.x, 3) for i in dies})
    assert die_xs == [-10400.0, 0.0, 10400.0]
    assert len(_children(layout, wafer_cell, "cl")) == 12
    assert len(_children(layout, wafer_cell, "alignment_marker")) == 3 * 4

    # die = frame + insert
    die_cell = layout.cell(dies[0].cell_index)
    assert sorted(layout.cell(i.cell_index).name for i in die_cell.each_inst()) == ["bridge", "frame"]

    sample = layout.cell(_children(layout, wafer_cell, "sample")[0].cell_index)
    assert sample.dbbox() == pya.DBox(-22500, -22500, 22500, 22500)
    assert sample.shapes(layout.layer(cfg.layers["sample"])).size() == 1

    header_inst = _children(layout, wafer_cell, "header")[0]
    expected_y = 1 * (FRAME_SIZE + 600.0) / 2 + (FRAME_SIZE + 600.0) / 2 + cfg.test_structure_margin_um
    assert header_inst.dcplx_trans.disp.y == pytest.approx(expected_y)
    assert _children(layout, wafer_cell, "footer")[0].dcplx_trans.disp.y == pytest.approx(-expected_y)
    header = layout.cell(header_inst.cell_index)
    (title_inst,) = [i for i in header.each_inst() if layout.cell(i.cell_index).name.startswith("TEXT")]
    title_box = title_inst.dbbox()
    assert title_box.height() == pytest.approx(cfg.title_height_um, rel=0.01)
    assert title_box.center().x == pytest.approx(0.0, abs=1.0)
    assert title_box.bottom == pytest.approx(cfg.title_offset_y_um, abs=1.0)


def test_build_wafer_without_junctions_and_oversize_warning(inputs, cfg):
    layout = _new_layout()
    settings = wafer.WaferSettings(frame_gds=inputs["frame"], title="", sample_size_um=(15000.0, 15000.0),
                                   rows=2, cols=2, die_gap_um=(400.0, 400.0))
    result = wafer.build_wafer(layout, settings, cfg)
    assert result.junction_count == 0
    assert len(result.warnings) == 1 and "exceeds" in result.warnings[0]


def test_import_gds_cell_top_selection(tmp_path):
    layout = _new_layout()
    ambiguous = _write_gds(tmp_path / "amb.gds", "A", 5.0, with_extra_top=True)
    with pytest.raises(KcqConfigError, match="several top cells"):
        wafer.import_gds_cell(layout, ambiguous)
    with_top = _write_gds(tmp_path / "t.gds", "TOP", 5.0, with_extra_top=True)
    assert wafer.import_gds_cell(layout, with_top).dbbox() == pya.DBox(-5, -5, 5, 5)
    with pytest.raises(KcqConfigError):
        wafer.import_gds_cell(layout, tmp_path / "missing.gds")


def test_invalid_inputs_raise(inputs, cfg):
    layout = _new_layout()
    with pytest.raises(KcqConfigError):
        wafer.build_wafer(layout, wafer.WaferSettings(frame_gds=inputs["frame"], column_variation="abc"), cfg)
    with pytest.raises(KcqConfigError):
        wafer.build_wafer(layout, wafer.WaferSettings(frame_gds=inputs["frame"], rows=0), cfg)


class TestForm:
    def _fields(self, inputs, **overrides):
        fields = dict(assembly_form.WAFER_DEFAULTS)
        fields.update(frame_gds=inputs["frame"], params_json=inputs["params"],
                      positions_json=inputs["positions"], sample_size="60", matrix="2x4",
                      die_gap="1000x500", column_variation="2")
        fields.update(overrides)
        return fields

    def test_wafer_fields_to_settings(self, inputs):
        settings, output = assembly_form.wafer_settings_from_fields(self._fields(inputs, output_gds=" out.gds "))
        assert settings.sample_size_um == (60000.0, 60000.0)
        assert (settings.rows, settings.cols) == (2, 4)
        assert settings.die_gap_um == (1000.0, 500.0)
        assert settings.column_variation == "2"
        assert settings.marker_gds is None and settings.inserts_json is None
        assert output == "out.gds"

    @pytest.mark.parametrize("overrides", [
        {"frame_gds": ""}, {"frame_gds": "nope.gds"}, {"sample_size": "x"}, {"matrix": "0"},
        {"die_gap": "-5"}, {"column_variation": "zz"}, {"params_json": ""},
    ])
    def test_wafer_fields_invalid(self, inputs, overrides):
        with pytest.raises(KcqConfigError):
            assembly_form.wafer_settings_from_fields(self._fields(inputs, **overrides))

    def test_params_optional_without_positions(self, inputs):
        settings, _ = assembly_form.wafer_settings_from_fields(
            self._fields(inputs, params_json="", positions_json=""))
        assert settings.positions_json is None and settings.params_json is None

    def test_junction_fields(self, inputs):
        fields = dict(assembly_form.JUNCTION_DEFAULTS, params_json=inputs["params"],
                      positions_json=inputs["positions"], col_idx="2", num_cols="3")
        settings = assembly_form.junction_settings_from_fields(fields)
        assert (settings.col_idx, settings.num_cols) == (2, 3)
        with pytest.raises(KcqConfigError):
            assembly_form.junction_settings_from_fields(dict(fields, col_idx="4"))
        with pytest.raises(KcqConfigError):
            assembly_form.junction_settings_from_fields(dict(fields, positions_json=""))

    def test_variation_preview(self):
        assert assembly_form.variation_preview("1", 2).splitlines()[1:] == [
            "Col 1: +0nm (+0.0000um)", "Col 2: +25nm (+0.0250um)"]
        assert assembly_form.variation_preview("zz", 2).startswith("Cannot parse")

    def test_state_roundtrip(self, tmp_path):
        path = str(tmp_path / "sub" / "state.json")
        assert assembly_form.load_state("wafer", {"title": "A"}, path) == {"title": "A"}
        assembly_form.save_state("wafer", {"title": "B", "junk": 1}, path)
        assembly_form.save_state("junctions", {"col_idx": "2"}, path)
        assert assembly_form.load_state("wafer", {"title": "A"}, path) == {"title": "B"}
        assert assembly_form.load_state("junctions", {"col_idx": "1"}, path) == {"col_idx": "2"}
