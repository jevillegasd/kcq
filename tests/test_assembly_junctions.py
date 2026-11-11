import pya
import pytest

from kcq.assembly import junction_config as jc
from kcq.assembly import junctions
from kcq.assembly.tech_config import load_assembly_config
from kcq.utils import pcell_loader
from kcq.utils.errors import KcqConfigError


def _manhattan(width_b, width_t):
    return {"pcell": "Manhattan", "rotation": 180.0, "mirror_y": True,
            "parameters": {"junction_width_b": width_b, "junction_width_t": width_t, "finger_size": 6.5,
                           "conn_width": 8.0, "conn_height": 10.0, "l_layer": "2/0", "patch_layer": "4/0"}}


PARAMS = {
    "default_parameters": _manhattan(0.25, 0.30),
    "qubit_parameters": {"q0": _manhattan(0.225, 0.275)},
}
POSITIONS = [
    {"josephson_junction_number": 1, "qubit_number": "q0", "position": {"x": -100.0, "y": 50.0}},
    {"josephson_junction_number": 2, "qubit_number": None, "position": {"x": 200.0, "y": 0.0}},
    {"josephson_junction_number": 3, "qubit_number": None, "position": {"x": 300.0, "y": 0.0}},
]


@pytest.fixture(scope="module", autouse=True)
def _register_kcq_library():
    pcell_loader.register_library("kcq")


@pytest.fixture(scope="module")
def cfg():
    return load_assembly_config("kcq")


def _new_layout():
    layout = pya.Layout()
    layout.dbu = 0.001
    layout.technology_name = "kcq"
    return layout, layout.create_cell("TOP")


def _junction_insts(layout, parent_cell):
    return [i for i in parent_cell.each_inst() if "_jj_" in layout.cell(i.cell_index).name]


def _pcell_params(layout, container):
    (inst,) = list(container.each_inst())
    return layout.cell(inst.cell_index).pcell_parameters_by_name(), inst


def test_ensure_library_and_declared_parameters():
    junctions.ensure_library("kcq")
    declared = junctions.declared_parameters("kcq")
    assert {"Manhattan", "ManhattanSQUID"} <= set(declared)
    assert declared["Manhattan"]["junction_width_b"][0] == pya.PCellParameterDeclaration.TypeDouble
    assert {"Transmon", "Waveguide"} <= set(declared)  # every PCell of the library


def test_places_one_container_per_entry_at_origin_offset(cfg):
    layout, parent_cell = _new_layout()
    n = junctions.place_junctions(layout, parent_cell, POSITIONS, PARAMS, origin=(1000.0, -500.0), cfg=cfg)
    assert n == 3
    insts = _junction_insts(layout, parent_cell)
    got = sorted((round(i.dcplx_trans.disp.x, 3), round(i.dcplx_trans.disp.y, 3)) for i in insts)
    assert got == [(900.0, -450.0), (1200.0, -500.0), (1300.0, -500.0)]


def test_container_contents_and_layers(cfg):
    layout, parent_cell = _new_layout()
    junctions.place_junctions(layout, parent_cell, POSITIONS[:1], PARAMS, cfg=cfg)
    container = layout.cell(_junction_insts(layout, parent_cell)[0].cell_index)
    assert container.name.startswith("cl1_jj_w225nm_")

    wf = container.shapes(layout.layer(cfg.layers["writefield"]))
    boxes = [s.dbbox() for s in wf.each()]
    assert boxes == [pya.DBox(-50, -50, 50, 50)]
    assert wf.size() == 1
    assert container.shapes(layout.layer(cfg.layers["patch_pad"])).size() == len(cfg.patch_pads_um)

    params, inst = _pcell_params(layout, container)
    assert params["junction_width_b"] == pytest.approx(0.225)
    assert params["junction_width_t"] == pytest.approx(0.275)
    assert inst.dcplx_trans == pya.DCplxTrans(1.0, 180.0, True, 0.0, 0.0)
    # The junction geometry itself lands on the junction layer
    jj_region = pya.Region(container.begin_shapes_rec(layout.layer(2, 0)))
    assert not jj_region.is_empty()


def test_column_sweep_and_cache_reuse(cfg):
    layout, parent_cell = _new_layout()
    variation = jc.parse_column_variation("1", num_cols=3)
    cache = junctions.JunctionCache(layout)
    for col in (1, 2, 3):
        for origin in ((0.0, 0.0), (0.0, 5000.0)):  # two dies per column
            junctions.place_junctions(layout, parent_cell, POSITIONS, PARAMS, origin=origin, col_idx=col,
                                      num_cols=3, variation=variation, cfg=cfg, cache=cache)
    insts = _junction_insts(layout, parent_cell)
    assert len(insts) == 3 * 2 * 3
    containers = {i.cell_index for i in insts}
    # per column: q0 junction + one shared default junction (entries 2 and 3 are identical)
    assert len(containers) == 3 * 2
    widths = sorted((_pcell_params(layout, layout.cell(ci))[0]["junction_width_b"],
                     _pcell_params(layout, layout.cell(ci))[0]["junction_width_t"]) for ci in containers)
    # the top finger follows the bottom one (extra width kept)
    assert [w for pair in widths for w in pair] == pytest.approx(
        [0.225, 0.275, 0.25, 0.30, 0.25, 0.30, 0.275, 0.325, 0.275, 0.325, 0.30, 0.35])


def test_entry_pcell_is_used(cfg):
    layout, parent_cell = _new_layout()
    params = {"junction_overrides": {"1": {"pcell": "ManhattanSQUID",
                                           "parameters": {"squid_spacing": 15.0, "draw_cap": False}}}}
    junctions.place_junctions(layout, parent_cell, POSITIONS[:1], params, cfg=cfg)
    container = layout.cell(_junction_insts(layout, parent_cell)[0].cell_index)
    params, inst = _pcell_params(layout, container)
    assert layout.cell(inst.cell_index).pcell_declaration().name() == "ManhattanSQUID"
    assert params["squid_spacing"] == 15.0


def test_pcell_without_junction_width(cfg):
    layout, parent_cell = _new_layout()
    params = {"default_parameters": {"pcell": "AlignmentMarks", "parameters": {}}}
    variation = jc.parse_column_variation("1", num_cols=2)
    junctions.place_junctions(layout, parent_cell, POSITIONS[1:2], params, col_idx=2, num_cols=2,
                              variation=variation, cfg=cfg)
    container = layout.cell(_junction_insts(layout, parent_cell)[0].cell_index)
    assert container.name.startswith("cl2_jj_AlignmentMarks_")


def test_bad_entries_name_the_junction(cfg):
    layout, parent_cell = _new_layout()
    bad = {"default_parameters": {"pcell": "Manhattan", "parameters": {"nope": 1}}}
    with pytest.raises(KcqConfigError, match="Junction 2: .*nope"):
        junctions.place_junctions(layout, parent_cell, POSITIONS[1:2], bad, cfg=cfg)
    with pytest.raises(KcqConfigError, match="'q0'"):
        junctions.place_junctions(layout, parent_cell, POSITIONS[:1], {"qubit_parameters": {}}, cfg=cfg)


@pytest.fixture(scope="module")
def declared():
    return junctions.declared_parameters("kcq")


class TestToKcqJunction:
    def test_values_are_decoded(self, declared):
        j = junctions.to_kcq_junction(PARAMS["default_parameters"], declared)
        assert j.pcell_name == "Manhattan" and j.rotation == 180.0 and j.mirror_y is True
        assert j.params["l_layer"].is_equivalent(pya.LayerInfo(2, 0))
        assert j.width_b == 0.25 and j.params["junction_width_t"] == 0.30

    def test_width_defaults_to_the_pcell_default(self, declared):
        j = junctions.to_kcq_junction({"pcell": "Manhattan"}, declared, 2, 2, jc.parse_column_variation("1"))
        default_b = declared["Manhattan"]["junction_width_b"][1]
        default_t = declared["Manhattan"]["junction_width_t"][1]
        assert j.width_b == pytest.approx(default_b + 0.025)
        assert j.params["junction_width_t"] == pytest.approx(default_t + 0.025)

    @pytest.mark.parametrize("entry, match", [
        ({"pcell": "Nope"}, "not in the technology library"),
        ({"pcell": "Manhattan", "parameters": {"bogus": 1}}, "bogus"),
        ({"pcell": "Manhattan", "parameters": {"l_layer": ""}}, "invalid layer"),
        ({"pcell": "Manhattan", "parameters": {"junction_width_b": "wide"}}, "must be a number"),
    ])
    def test_errors(self, declared, entry, match):
        with pytest.raises(KcqConfigError, match=match):
            junctions.to_kcq_junction(entry, declared)

    def test_shape_values_round_trip(self):
        path = pya.DPath([pya.DPoint(0, 0), pya.DPoint(10, 0)], 2.0)
        encoded = junctions.encode_value(path)
        assert encoded == {"shape": "DPath", "value": path.to_s()}
        assert junctions.decode_value(encoded, pya.PCellParameterDeclaration.TypeShape) == path
        assert junctions.encode_value([pya.LayerInfo(1, 2), 3]) == ["1/2", 3]


class TestInstanceEntry:
    def test_placed_pcell_round_trips(self, cfg):
        layout, top = _new_layout()
        cell = layout.create_cell("ManhattanSQUID", "kcq", {"junction_width_b": 0.21, "squid_spacing": 12.0,
                                                             "l_layer": pya.LayerInfo(2, 0)})
        inst = top.insert(pya.DCellInstArray(cell.cell_index(), pya.DCplxTrans(1, -90, True, 30, 40)))
        entry = junctions.instance_entry(inst, "kcq")
        assert entry["pcell"] == "ManhattanSQUID"
        assert entry["rotation"] == 270.0 and entry["mirror_y"] is True
        assert entry["parameters"]["l_layer"] == "2/0"
        assert entry["parameters"]["squid_spacing"] == 12.0
        # every declared parameter is saved, and the entry maps back unchanged
        declared = junctions.declared_parameters("kcq")
        assert set(entry["parameters"]) == set(declared["ManhattanSQUID"])
        j = junctions.to_kcq_junction(entry, declared)
        assert j.params["junction_width_b"] == 0.21 and j.params["l_layer"].is_equivalent(pya.LayerInfo(2, 0))

    def test_placed_junction_container(self, cfg):
        layout, parent_cell = _new_layout()
        junctions.place_junctions(layout, parent_cell, POSITIONS[:1], PARAMS, cfg=cfg)
        (container_inst,) = _junction_insts(layout, parent_cell)
        entry = junctions.instance_entry(container_inst, "kcq")
        assert entry["pcell"] == "Manhattan" and entry["rotation"] == 180.0 and entry["mirror_y"] is True
        assert entry["parameters"]["junction_width_b"] == 0.225

    def test_rejects_non_library_and_magnified_instances(self, cfg):
        layout, top = _new_layout()
        plain = layout.create_cell("PLAIN")
        with pytest.raises(KcqConfigError, match="exactly one PCell"):
            junctions.instance_entry(top.insert(pya.DCellInstArray(plain.cell_index(), pya.DTrans())), "kcq")
        cell = layout.create_cell("Manhattan", "kcq", {})
        with pytest.raises(KcqConfigError, match="'other'"):
            junctions.instance_entry(top.insert(pya.DCellInstArray(cell.cell_index(), pya.DTrans())), "other")
        big = top.insert(pya.DCellInstArray(cell.cell_index(), pya.DCplxTrans(2.0)))
        with pytest.raises(KcqConfigError, match="magnified"):
            junctions.instance_entry(big, "kcq")


def test_wrong_technology_gives_clear_error(cfg):
    layout = pya.Layout()
    parent_cell = layout.create_cell("TOP")
    with pytest.raises(Exception, match="technology"):
        junctions.place_junctions(layout, parent_cell, POSITIONS[:1], PARAMS, cfg=cfg)


@pytest.mark.parametrize("xs, expected", [
    ([0.0, 16000.0, -16000.0, 0.0], [2, 3, 1, 2]),
    ([5.0, 5.4], [1, 1]),
    ([], []),
])
def test_column_indices(xs, expected):
    assert junctions.column_indices(xs) == expected
