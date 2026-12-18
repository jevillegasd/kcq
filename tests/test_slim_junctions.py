"""SlimJJ / SlimSQUID PCells.

The expected dimensions come from the `S*_slimJJ_<W>x<H>` and `squid*_slimJJ` cells of
the qf04h007 slimJJ fab layout these PCells replicate (junction point at the origin).
"""

import pya
import pytest

from kcq.utils import pcell_loader

JJ_LAYER = (2, 0)
OPENING_LAYER = (1, 0)
PATCH_LAYER = (3, 0)


@pytest.fixture(scope="module", autouse=True)
def _register_kcq_library():
    pcell_loader.register_library("kcq")


def _new_layout():
    layout = pya.Layout()
    layout.dbu = 0.001
    layout.technology_name = "kcq"
    return layout


def _region(layout, cell, layer):
    return pya.Region(cell.begin_shapes_rec(layout.layer(*layer))).merged()


def _dbox(layout, region):
    return region.bbox().to_dtype(layout.dbu)


def _width_at(layout, region, x0, x1, y0, y1):
    """Width along x of `region` inside the window (µm)."""
    window = pya.Region(pya.DBox(x0, y0, x1, y1).to_itype(layout.dbu))
    return _dbox(layout, region & window).width()


class TestSlimJJ:
    def test_reference_geometry(self):
        layout = _new_layout()
        cell = layout.create_cell("SlimJJ", "kcq", {"width_jj": 0.2, "width_cross": 0.274})
        assert cell is not None

        jj = _region(layout, cell, JJ_LAYER)
        box = _dbox(layout, jj)
        assert (box.left, box.bottom, box.right, box.top) == pytest.approx((-10.324, -10.324, 3.0, 3.0))
        # junction finger: width_jj up to lead_split below the crossing, then lead_width_min
        assert _width_at(layout, jj, -1, 1, -1.5, -0.5) == pytest.approx(0.2)
        assert _width_at(layout, jj, -1, 1, -6.0, -5.0) == pytest.approx(0.253, abs=0.0015)  # odd nm width: grid rounding
        # cross finger height
        window = pya.Region(pya.DBox(-6, -1, -5, 1).to_itype(layout.dbu))
        assert _dbox(layout, jj & window).height() == pytest.approx(0.274)

        opening = _region(layout, cell, OPENING_LAYER)
        box = _dbox(layout, opening)
        assert (box.left, box.bottom, box.right, box.top) == pytest.approx((-10.0, -10.0, 0.75, 0.75))
        assert opening.count() == 2

        patch = _region(layout, cell, PATCH_LAYER)
        box = _dbox(layout, patch)
        assert (box.left, box.bottom, box.right, box.top) == pytest.approx((-12.45, -12.45, 7.5, 7.5))
        assert patch.count() == 2

    def test_narrow_junction_widens_to_lead_width_min_only(self):
        layout = _new_layout()
        cell = layout.create_cell("SlimJJ", "kcq", {"width_jj": 0.35})
        jj = _region(layout, cell, JJ_LAYER)
        assert _width_at(layout, jj, -1, 1, -1.5, -0.5) == pytest.approx(0.35)
        assert _width_at(layout, jj, -1, 1, -6.0, -5.0) == pytest.approx(0.35)

    def test_straight_patch_style_centres_patches_on_leads(self):
        layout = _new_layout()
        cell = layout.create_cell("SlimJJ", "kcq", {
            "patch_style": 1, "patch_outer": 16.612, "patch_along": 10.0, "patch_across": 6.034})
        box = _dbox(layout, _region(layout, cell, PATCH_LAYER))
        assert (box.left, box.bottom, box.right, box.top) == pytest.approx(
            (-16.612, -16.612, 3.017, 3.017))

    def test_optional_layers_and_rotation(self):
        layout = _new_layout()
        cell = layout.create_cell("SlimJJ", "kcq", {
            "draw_opening": False, "draw_patch": False, "angle": 90.0})
        assert _region(layout, cell, OPENING_LAYER).is_empty()
        assert _region(layout, cell, PATCH_LAYER).is_empty()
        box = _dbox(layout, _region(layout, cell, JJ_LAYER))
        # +90 deg: the leads leave to -y (cross) and +x (junction)
        assert (box.left, box.bottom, box.right, box.top) == pytest.approx((-3.0, -10.324, 10.324, 3.0))


def _patch_boxes(layout, cell):
    """(centre x, centre y, width, height) of each patch, sorted by centre x (µm)."""
    boxes = [p.bbox().to_dtype(layout.dbu) for p in _region(layout, cell, PATCH_LAYER).each()]
    return sorted((b.center().x, b.center().y, b.width(), b.height()) for b in boxes)


def _flat(rows):
    return [v for row in rows for v in row]


class TestSlimJJPatchRotation:
    # default patches: cross-lead patch centre (-9.433, 2.5), 6.034 x 10;
    # junction-lead patch centre (2.5, -9.433), 10 x 6.034
    def test_zero_angle_is_the_default_geometry(self):
        layout = _new_layout()
        a = layout.create_cell("SlimJJ", "kcq", {})
        b = layout.create_cell("SlimJJ", "kcq", {"patch_angle": 0.0, "patch_pivot": 1, "patch_mirror": False})
        assert (_region(layout, a, PATCH_LAYER) ^ _region(layout, b, PATCH_LAYER)).is_empty()

    def test_rotation_about_patch_centre(self):
        layout = _new_layout()
        cell = layout.create_cell("SlimJJ", "kcq", {"patch_angle": 90.0})
        assert _flat(_patch_boxes(layout, cell)) == pytest.approx(
            _flat([(-9.433, 2.5, 10.0, 6.034), (2.5, -9.433, 6.034, 10.0)]), abs=0.002)

    def test_rotation_about_lead_axis(self):
        layout = _new_layout()
        cell = layout.create_cell("SlimJJ", "kcq", {"patch_angle": 90.0, "patch_pivot": 1})
        # cross patch turns about (-9.433, 0), junction patch about (0, -9.433)
        assert _flat(_patch_boxes(layout, cell)) == pytest.approx(
            _flat([(-11.933, 0.0, 10.0, 6.034), (0.0, -11.933, 6.034, 10.0)]), abs=0.002)

    @pytest.mark.parametrize("mirror", [True, False])
    def test_mirror_keeps_junction_symmetric_about_diagonal(self, mirror):
        layout = _new_layout()
        cell = layout.create_cell("SlimJJ", "kcq", {"patch_angle": 30.0, "patch_mirror": mirror})
        patch = _region(layout, cell, PATCH_LAYER)
        diagonal_mirror = pya.ICplxTrans(1.0, 90.0, True, 0, 0)  # reflection across y = x
        symmetric = (patch ^ patch.transformed(diagonal_mirror)).merged().sized(-2).is_empty()
        assert symmetric == mirror


class TestSlimSQUID:
    def test_is_two_slim_junctions_spacing_apart(self):
        layout = _new_layout()
        squid = layout.create_cell("SlimSQUID", "kcq", {
            "width_jj_1": 0.2, "width_jj_2": 0.175, "squid_spacing": 50.0, "junction_angle": -45.0})
        assert squid is not None
        assert squid.child_cells() == 2

        expected_cells = []
        for width, x in ((0.2, 25.0), (0.175, -25.0)):
            jj = layout.create_cell("SlimJJ", "kcq", {"width_jj": width, "angle": -45.0})
            expected_cells.append((jj, x))
        for layer in (JJ_LAYER, OPENING_LAYER, PATCH_LAYER):
            expected = pya.Region()
            for jj, x in expected_cells:
                shift = pya.ICplxTrans(pya.DCplxTrans(pya.DVector(x, 0.0)), layout.dbu)
                expected += _region(layout, jj, layer).transformed(shift)
            assert (_region(layout, squid, layer) ^ expected.merged()).is_empty(), layer

    def test_patch_rotation_can_square_patches_with_the_squid_axes(self):
        layout = _new_layout()
        squid = layout.create_cell("SlimSQUID", "kcq", {
            "junction_angle": -45.0, "patch_angle": 45.0, "patch_mirror": False})
        sizes = sorted((w, h) for _, _, w, h in _patch_boxes(layout, squid))
        assert _flat(sizes) == pytest.approx(
            _flat([(6.034, 10.0), (6.034, 10.0), (10.0, 6.034), (10.0, 6.034)]), abs=0.003)

    def test_spacing_is_coerced_to_keep_patches_apart(self):
        layout = _new_layout()
        cell = layout.create_cell("SlimSQUID", "kcq", {})
        decl = cell.pcell_declaration()
        decl.patch_outer = 12.45
        decl.width_jj_1, decl.width_jj_2 = 0.2, 0.175
        decl.squid_spacing = 5.0
        decl.coerce_parameters_impl()
        assert decl.squid_spacing == pytest.approx(24.9)
