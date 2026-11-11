import json
from pathlib import Path

import pytest

from kcq.assembly import junction_config as jc
from kcq.gui import assembly_form
from kcq.utils.errors import KcqConfigError


def _entry(pcell="Manhattan", **params):
    return {"pcell": pcell, "parameters": params}


CONFIG = {
    "default_parameters": _entry(junction_width_b=0.25),
    "qubit_parameters": {"q0": {"description": "d", **_entry(junction_width_b=0.225),
                                "target_frequency_ghz": 5.2}},
    "junction_overrides": {"1": _entry("ManhattanSQUID", junction_width_b=0.22)},
}


class TestParsers:
    @pytest.mark.parametrize("text, expected", [
        ("45", (45.0, 45.0)), ("45x50", (45.0, 50.0)), ("45mm", (45.0, 45.0)), ("45 50", (45.0, 50.0)),
        ("0", None), ("abc", None), ("1x2x3", None),
    ])
    def test_size(self, text, expected):
        assert jc.parse_size_str(text) == expected

    @pytest.mark.parametrize("text, expected", [("3", (3, 3)), ("2x4", (2, 4)), ("0x3", None), ("2.5", None)])
    def test_matrix(self, text, expected):
        assert jc.parse_matrix_str(text) == expected

    @pytest.mark.parametrize("text, expected", [("400", (400.0, 400.0)), ("400x300um", (400.0, 300.0)),
                                                ("0", (0.0, 0.0)), ("-1", None)])
    def test_gap(self, text, expected):
        assert jc.parse_gap_str(text) == expected


class TestFiles:
    def test_loads_and_validates(self, tmp_path):
        params = tmp_path / "p.json"
        params.write_text(json.dumps(CONFIG))
        positions = tmp_path / "pos.json"
        positions.write_text(json.dumps([{"position": {"x": 1, "y": 2}}]))
        assert jc.load_junction_config(params)["qubit_parameters"]["q0"]["pcell"] == "Manhattan"
        assert jc.entry_position(jc.load_qubit_positions(positions)[0]) == (1.0, 2.0)

    def test_missing_and_malformed_files_raise(self, tmp_path):
        with pytest.raises(KcqConfigError):
            jc.load_junction_config(tmp_path / "nope.json")
        bad = tmp_path / "bad.json"
        bad.write_text("{not json")
        with pytest.raises(KcqConfigError):
            jc.load_junction_config(bad)
        wrong = tmp_path / "wrong.json"
        wrong.write_text(json.dumps({"a": 1}))
        with pytest.raises(KcqConfigError):
            jc.load_qubit_positions(wrong)

    def test_former_format_is_rejected_with_a_hint(self):
        old = {"default_parameters": {"junction_type": 0, "junction_width_b": 0.25, "junction_width_t": 0.05}}
        with pytest.raises(KcqConfigError, match="no longer read"):
            jc.validate_junction_config(old)

    @pytest.mark.parametrize("data", [
        [], {"qubit_parameters": []}, {"qubit_parameters": {"q0": {"pcell": ""}}},
        {"junction_overrides": {"1": {"pcell": "Manhattan", "parameters": [1]}}},
        {"default_parameters": {"pcell": "Manhattan", "rotation": "left"}},
    ])
    def test_invalid_structure(self, data):
        with pytest.raises(KcqConfigError):
            jc.validate_junction_config(data)

    def test_example_file_is_valid(self):
        example = Path(__file__).parent.parent / "doc" / "examples" / "junction_parameters_example.json"
        config = jc.load_junction_config(example)
        assert config["qubit_parameters"]["q2"]["pcell"] == "ManhattanSQUID"


class TestResolveEntry:
    def test_override_then_qubit_then_default(self):
        assert jc.resolve_entry(CONFIG) is CONFIG["default_parameters"]
        assert jc.resolve_entry(CONFIG, qubit_number=None, junction_number=7) is CONFIG["default_parameters"]
        assert jc.resolve_entry(CONFIG, "q0", 2) is CONFIG["qubit_parameters"]["q0"]
        assert jc.resolve_entry(CONFIG, "q0", 1) is CONFIG["junction_overrides"]["1"]

    def test_unknown_qubit_and_missing_default_raise(self):
        with pytest.raises(KcqConfigError, match="'q9'"):
            jc.resolve_entry(CONFIG, "q9", 4)
        with pytest.raises(KcqConfigError, match="default_parameters"):
            jc.resolve_entry({"qubit_parameters": {}}, None, 4)

    def test_targets_are_not_merged(self):
        assert jc.junction_targets(CONFIG, "q0", 2)["target_frequency_ghz"] == 5.2
        assert jc.junction_targets(CONFIG, "q0", 1) == dict.fromkeys(jc.TARGET_KEYS)


class TestSaveEntry:
    def test_creates_file_and_keeps_description_and_targets(self, tmp_path):
        path = tmp_path / "params.json"
        new = {**_entry(junction_width_b=0.3), "rotation": 90.0, "mirror_y": False}
        assert jc.save_entry(path, jc.QUBIT_SECTION, "q0", new) is False
        assert jc.load_junction_config(path)["qubit_parameters"]["q0"] == new

        path.write_text(json.dumps(CONFIG))
        assert jc.save_entry(path, jc.QUBIT_SECTION, "q0", new) is True
        saved = jc.load_junction_config(path)["qubit_parameters"]["q0"]
        assert saved == {"description": "d", **new, "target_frequency_ghz": 5.2}
        assert list(saved)[:2] == ["description", "pcell"]

    def test_float_noise_is_removed(self, tmp_path):
        path = tmp_path / "params.json"
        jc.save_entry(path, jc.QUBIT_SECTION, "q0",
                      {**_entry(junction_width_b=0.17500000000000002), "rotation": 90.00000000000001})
        saved = jc.load_junction_config(path)["qubit_parameters"]["q0"]
        assert saved["parameters"]["junction_width_b"] == 0.175 and saved["rotation"] == 90.0
        assert jc.clean_number({"a": [1e-7 + 1e-23, 3, "x", None]}) == {"a": [1e-7, 3, "x", None]}

    def test_default_and_override_sections(self, tmp_path):
        path = tmp_path / "params.json"
        jc.save_entry(path, jc.DEFAULT_SECTION, None, _entry("ManhattanSQUID"))
        jc.save_entry(path, jc.OVERRIDE_SECTION, 5, _entry())
        config = jc.load_junction_config(path)
        assert config["default_parameters"]["pcell"] == "ManhattanSQUID"
        assert jc.find_entry(config, jc.OVERRIDE_SECTION, "5")["pcell"] == "Manhattan"
        with pytest.raises(KcqConfigError):
            jc.save_entry(path, "other", "x", _entry())


class TestSaveForm:
    def _fields(self, tmp_path, **kw):
        return {**assembly_form.SAVE_PARAMS_DEFAULTS, "params_json": str(tmp_path / "p.json"), **kw}

    def test_valid(self, tmp_path):
        s = assembly_form.save_params_settings_from_fields(self._fields(tmp_path))
        assert (s.section, s.key) == (jc.QUBIT_SECTION, "q0")
        s = assembly_form.save_params_settings_from_fields(
            self._fields(tmp_path, section=jc.OVERRIDE_SECTION, key=" 07 "))
        assert s.key == "7"
        s = assembly_form.save_params_settings_from_fields(self._fields(tmp_path, section=jc.DEFAULT_SECTION))
        assert s.key is None

    @pytest.mark.parametrize("overrides", [
        {"params_json": ""}, {"params_json": "/no/such/dir/p.json"}, {"key": ""},
        {"section": jc.OVERRIDE_SECTION, "key": "q0"}, {"section": jc.OVERRIDE_SECTION, "key": "0"},
        {"section": "bogus"},
    ])
    def test_invalid(self, tmp_path, overrides):
        with pytest.raises(KcqConfigError):
            assembly_form.save_params_settings_from_fields(self._fields(tmp_path, **overrides))


class TestColumnVariation:
    def test_presets(self):
        widths = lambda v, n=3: [jc.compute_column_width(0.25, c, n, jc.parse_column_variation(v, n))
                                 for c in range(1, n + 1)]
        assert widths("1") == [0.25, 0.275, 0.3]
        assert widths("2") == [0.225, 0.25, 0.275]
        assert widths("3") == [0.25, 0.26, 0.27]
        assert widths("4") == [0.25, 0.275, 0.3]
        assert widths("5") == [0.25, 0.25, 0.25]
        assert widths("20nm") == [0.25, 0.27, 0.29]
        assert widths("0.01") == [0.25, 0.26, 0.27]
        assert widths("-10%") == [0.25, 0.225, 0.2]
        assert widths("0, 25nm, -0.05") == [0.25, 0.275, 0.2]
        assert widths("0, 25nm", 3) == [0.25, 0.275, 0.25]  # explicit list repeats

    def test_width_never_below_10nm(self):
        var = jc.parse_column_variation("-200nm", 3)
        assert jc.compute_column_width(0.25, 3, 3, var) == jc.MIN_JUNCTION_WIDTH_UM

    def test_unparsable_returns_none(self):
        assert jc.parse_column_variation("abc") is None
        assert jc.parse_column_variation("1, x") is None

    def test_summary_has_one_line_per_column(self):
        lines = jc.format_column_summary(jc.parse_column_variation("1", 3), 3)
        assert lines == ["Col 1: +0nm (+0.0000um)", "Col 2: +25nm (+0.0250um)", "Col 3: +50nm (+0.0500um)"]
        assert jc.format_column_summary(None, 2) == ["Col 1: 0nm (uniform)", "Col 2: 0nm (uniform)"]
