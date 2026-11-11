"""Qt form dialogs for the kcq wafer-assembly macros (Build Wafer, Place
Junctions, Extract Junction Positions, Save Junction Parameters, Export for
RT Resistance Measurement).

GUI-only: pya.QDialog exists inside the KLayout application, not in the
standalone `klayout` PyPI package, so this module is never imported by the
test suite. Field parsing/validation is in kcq.gui.assembly_form (tested).

Plain pya.QDialog subclasses with explicit OK/Cancel buttons -- the pattern
of pymacros/path_to_waveguide.lym (KLayout's QInputDialog statics do not
return (value, ok) tuples).
"""

import pya

from kcq.assembly import junction_config as jc
from kcq.gui import assembly_form
from kcq.utils.errors import KcqError

GDS_FILTER = "Layout files (*.gds *.GDS *.gds2 *.oas *.OAS);;All files (*)"
JSON_FILTER = "JSON files (*.json);;All files (*)"

VARIATION_HELP = ("1: +25nm/col   2: centred +/-25nm   3: +10nm/col   4: +10%/col   5: none\n"
                  "or '20nm', '0.025' (um), '10%', or per-column values '0, 25nm, 50nm'")


class _FormDialog(pya.QDialog):
    """Grid of labelled fields + OK/Cancel. Subclasses add rows, then
    implement _accept_values(fields) which raises KcqError if invalid."""

    def __init__(self, parent, title: str, values: dict):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._title = title
        self._values = dict(values)
        self._edits = {}
        self._checks = {}
        self._combos = {}
        self._grid = pya.QGridLayout(self)
        self.setLayout(self._grid)
        self._row = 0
        self.accepted_fields = None

    # -- row builders ------------------------------------------------------
    def _label(self, text: str):
        label = pya.QLabel(self)
        label.text = text
        self._grid.addWidget(label, self._row, 0)

    def add_text(self, key: str, text: str, tooltip: str = "", description: str = ""):
        self._label(text)
        edit = pya.QLineEdit(self)
        edit.text = self._values.get(key, "")
        if tooltip:
            edit.toolTip = tooltip
        self._grid.addWidget(edit, self._row, 1, 1, 2)
        self._edits[key] = edit
        self._row += 1
        if description:
            self.add_description(description)
        return edit

    def add_file(self, key: str, text: str, file_filter: str, save: bool = False,
                 description: str = ""):
        self._label(text)
        edit = pya.QLineEdit(self)
        edit.text = self._values.get(key, "")
        self._grid.addWidget(edit, self._row, 1)
        button = pya.QPushButton(self)
        button.text = "Browse..."

        def browse():
            if save:
                path = pya.QFileDialog.getSaveFileName(self, text, edit.text, file_filter)
            else:
                path = pya.QFileDialog.getOpenFileName(self, text, edit.text, file_filter)
            if path:
                edit.text = path

        button.clicked = browse
        self._grid.addWidget(button, self._row, 2)
        self._edits[key] = edit
        self._row += 1
        if description:
            self.add_description(description)
        return edit

    def add_note(self, text: str = ""):
        label = pya.QLabel(self)
        label.text = text
        label.wordWrap = True
        self._grid.addWidget(label, self._row, 1, 1, 2)
        self._row += 1
        return label

    def add_description(self, text: str):
        """Short grey help line under the field just added."""
        label = self.add_note(text)
        label.styleSheet = "color: gray;"
        return label

    def add_check(self, key: str, text: str):
        box = pya.QCheckBox(self)
        box.text = text
        box.checked = self._values.get(key) == "1"
        self._grid.addWidget(box, self._row, 1, 1, 2)
        self._checks[key] = box
        self._row += 1
        return box

    def add_combo(self, key: str, text: str, choices):
        """Drop-down of (value, label) choices; fields()[key] is the value."""
        self._label(text)
        combo = pya.QComboBox(self)
        for _value, label in choices:
            combo.addItem(label)
        values = [value for value, _label in choices]
        current = self._values.get(key)
        combo.currentIndex = values.index(current) if current in values else 0
        self._grid.addWidget(combo, self._row, 1, 1, 2)
        self._combos[key] = (combo, values)
        self._row += 1
        return combo

    def add_buttons(self):
        ok_button = pya.QPushButton(self)
        ok_button.text = "OK"
        ok_button.clicked = self._on_ok
        cancel_button = pya.QPushButton(self)
        cancel_button.text = "Cancel"
        cancel_button.clicked = lambda: self.reject()
        self._grid.addWidget(ok_button, self._row, 1)
        self._grid.addWidget(cancel_button, self._row, 2)
        self._row += 1

    # -- behaviour ---------------------------------------------------------
    def fields(self) -> dict:
        values = {key: edit.text for key, edit in self._edits.items()}
        values.update({key: "1" if box.checked else "" for key, box in self._checks.items()})
        values.update({key: choices[combo.currentIndex] for key, (combo, choices) in self._combos.items()})
        return values

    def _accept_values(self, fields: dict):
        raise NotImplementedError

    def _on_ok(self):
        fields = self.fields()
        try:
            self._accept_values(fields)
        except KcqError as exc:
            pya.MessageBox.warning(self._title, str(exc), pya.MessageBox.Ok)
            return
        self.accepted_fields = fields
        self.accept()


class WaferDialog(_FormDialog):
    """Build Wafer form. After exec_(), `settings` / `output_path` are set
    if OK was pressed (settings stays None on Cancel)."""

    SECTION = "wafer"

    def __init__(self, parent, title: str = "Build Wafer"):
        super().__init__(parent, title, assembly_form.load_state(self.SECTION, assembly_form.WAFER_DEFAULTS))
        self.settings = None
        self.output_path = None

        self.add_file("frame_gds", "Single cell/die GDS *", GDS_FILTER, description=(
            "Layout of one die, repeated at every matrix position. Its bounding box sets the die "
            "size; if the file has several top cells, the one named TOP is used."))
        self.add_file("params_json", "Junction parameters JSON", JSON_FILTER, description=(
            "PCell and parameters of each junction: junction_overrides (by junction number), else "
            "qubit_parameters (by qubit_number), else default_parameters. Write entries with Save "
            "Junction Parameters. Required when a positions file is given."))
        self.add_file("positions_json", "Junction positions JSON", JSON_FILTER, description=(
            "One junction per entry, at x/y (um) from the die cell origin (see Extract Junction "
            "Positions). Leave empty to build the wafer without junctions."))
        self.add_file("inserts_json", "Die inserts JSON (optional)", JSON_FILTER, description=(
            "Extra GDS cells (bridges, crossovers...) placed in every die at the given x/y."))
        self.add_file("marker_gds", "Alignment marker GDS (optional)", GDS_FILTER, description=(
            "Placed at every die-gap crossing and outer corner. Empty: built-in cross."))
        self.add_file("etch_gds", "Etch test structure GDS (optional)", GDS_FILTER, description=(
            "Placed in the header and the footer. Empty: built-in line comb."))
        self.add_text("title", "Header title", description=(
            "Text written above the die matrix. Empty: no title."))
        self.add_text("sample_size", "Sample size (mm)", "e.g. 45 or 50x50", description=(
            "Sample outline (layer 100/3). A warning is shown if the die matrix does not fit."))
        matrix = self.add_text("matrix", "Matrix (rows x cols)", "e.g. 3x3 or 2x4", description=(
            "Number of die rows and columns."))
        self.add_text("die_gap", "Die gap, edge to edge (um)", "e.g. 400 or 400x300", description=(
            "Space between neighbouring dies (x, or x and y). Pitch = die size + gap."))
        variation = self.add_text("column_variation", "Junction width variation per column",
                                  description="Change of junction_width_b from one die column to the next.")
        self.add_note(VARIATION_HELP)
        self._preview = self.add_note()
        self.add_file("output_gds", "Save as GDS (optional)", GDS_FILTER, save=True, description=(
            "File to write the wafer to. Empty: the wafer is only shown, not saved."))
        self.add_note("Output: a new layout tab with top cell multi_die_wafer (sample outline, dies, "
                      "junctions, markers, header and footer).")
        self.add_buttons()

        variation.textChanged = lambda *_: self._update_preview()
        matrix.textChanged = lambda *_: self._update_preview()
        self._update_preview()

    def _update_preview(self):
        fields = self.fields()
        matrix = jc.parse_matrix_str(fields.get("matrix", ""))
        cols = matrix[1] if matrix else 1
        self._preview.text = assembly_form.variation_preview(fields.get("column_variation", ""), cols)

    def _accept_values(self, fields):
        self.settings, self.output_path = assembly_form.wafer_settings_from_fields(fields)
        assembly_form.save_state(self.SECTION, fields)


class JunctionDialog(_FormDialog):
    """Place Junctions form. `columns_from_selection` (int or None): when
    die instances are selected, their columns are derived from the
    selection and the column fields are informational only."""

    SECTION = "junctions"

    def __init__(self, parent, columns_from_selection=None, title: str = "Place Junctions"):
        values = assembly_form.load_state(self.SECTION, assembly_form.JUNCTION_DEFAULTS)
        if columns_from_selection:
            values["num_cols"] = str(columns_from_selection)
            values["col_idx"] = "1"
        super().__init__(parent, title, values)
        self.settings = None

        self.add_file("params_json", "Junction parameters JSON *", JSON_FILTER, description=(
            "PCell and parameters of each junction (write entries with Save Junction Parameters)."))
        self.add_file("positions_json", "Junction positions JSON *", JSON_FILTER)
        variation = self.add_text("column_variation", "Junction width variation per column")
        self.add_note(VARIATION_HELP)
        col_idx = self.add_text("col_idx", "Column index")
        num_cols = self.add_text("num_cols", "Number of columns")
        if columns_from_selection:
            col_idx.enabled = False
            num_cols.enabled = False
            self.add_note(f"{columns_from_selection} column(s) derived from the selected die instances; "
                          "junctions are placed relative to each selected instance's origin.")
        else:
            self.add_note("No die instance selected: junctions are placed relative to the "
                          "origin of the current cell.")
        self._preview = self.add_note()
        self.add_buttons()

        for edit in (variation, num_cols):
            edit.textChanged = lambda *_: self._update_preview()
        self._update_preview()

    def _update_preview(self):
        fields = self.fields()
        try:
            cols = int(fields.get("num_cols", "1"))
        except ValueError:
            cols = 1
        self._preview.text = assembly_form.variation_preview(fields.get("column_variation", ""), cols)

    def _accept_values(self, fields):
        self.settings = assembly_form.junction_settings_from_fields(fields)
        assembly_form.save_state(self.SECTION, fields)


class ExtractDialog(_FormDialog):
    """Extract Junction Positions form. `layout_filename` is the current
    layout's file (None if no layout is open or it was never saved).
    After exec_(), `settings` is set if OK was pressed."""

    SECTION = "extract"

    def __init__(self, parent, cfg, layout_open: bool, layout_filename=None,
                 title: str = "Extract Junction Positions"):
        defaults = assembly_form.extract_defaults(cfg)
        values = assembly_form.load_state(self.SECTION, defaults)
        values["output_json"] = ""  # always derived from the source unless typed
        super().__init__(parent, title, values)
        self._layout_filename = layout_filename
        self.settings = None

        self.add_file("gds", "GDS file", GDS_FILTER)
        self.add_note("Leave empty to analyse the current cell of the open layout."
                      if layout_open else "No layout is open: choose a GDS file.")
        self.add_text("placeholder_cell", "Placeholder cell name",
                      "Junction positions are the origins of this cell's instances. "
                      "Case-insensitive; wildcards * and ? allowed; copies named <name>$1 also match.")
        self.add_text("design_area_layer", "Design area layer", "layer/datatype, e.g. 99/0")
        self.add_check("keep_duplicates", "Keep placeholders stacked at the same position")
        self.add_file("output_json", "Save positions as", JSON_FILTER, save=True)
        self.add_note("Empty: [GDS or layout file name].json")
        self.add_buttons()

    def _accept_values(self, fields):
        self.settings = assembly_form.extract_settings_from_fields(fields, self._layout_filename)
        state = dict(fields)
        state.pop("output_json", None)
        assembly_form.save_state(self.SECTION, state)


class SaveParamsDialog(_FormDialog):
    """Save Junction Parameters form. `summary` describes the selected PCell.
    After exec_(), `settings` is set if OK was pressed."""

    SECTION = "save_params"

    def __init__(self, parent, summary: str, title: str = "Save Junction Parameters"):
        values = assembly_form.load_state(self.SECTION, assembly_form.SAVE_PARAMS_DEFAULTS)
        super().__init__(parent, title, values)
        self.settings = None

        self.add_note(summary)
        self.add_file("params_json", "Junction parameters JSON *", JSON_FILTER, save=True, description=(
            "Created if it does not exist. The entry's description and target_* values are kept."))
        self.add_combo("section", "Save into", assembly_form.SAVE_PARAMS_SECTIONS)
        self.add_text("key", "Qubit / junction number", "e.g. q0 or 5", description=(
            "qubit_number (e.g. q0) or josephson_junction_number (e.g. 5); "
            "ignored for default_parameters."))
        self.add_buttons()

    def _accept_values(self, fields):
        self.settings = assembly_form.save_params_settings_from_fields(fields)
        assembly_form.save_state(self.SECTION, fields)


class RtExportDialog(_FormDialog):
    """Export for RT Resistance Measurement form. After exec_(), `settings`
    is set if OK was pressed."""

    SECTION = "rt_export"

    def __init__(self, parent, layout_open: bool, layout_filename=None,
                 title: str = "Export for RT Resistance Measurement"):
        values = assembly_form.load_state(self.SECTION, assembly_form.rt_defaults())
        values["output_json"] = ""  # always derived from the source unless typed
        super().__init__(parent, title, values)
        self._layout_filename = layout_filename
        self.settings = None

        heading = pya.QLabel(self)
        heading.text = ("<b>Room-temperature (RT) resistance measurement</b><br>"
                        "Exports, for the RT resistance measurement of the Josephson junctions, every "
                        "junction of a fabrication GDS (number, qubit, type, position, junction_width_b "
                        "and the target resistance, critical current and frequency) and the positions "
                        "of the alignment markers.")
        heading.wordWrap = True
        self._grid.addWidget(heading, self._row, 0, 1, 3)
        self._row += 1

        self.add_file("gds", "Fabrication GDS", GDS_FILTER, description=(
            "Wafer built with Build Wafer (or quantum_processor_gds). "
            + ("Leave empty to use the current layout." if layout_open else "No layout is open: choose a file.")))
        self.add_file("params_json", "Junction parameters JSON *", JSON_FILTER, description=(
            "The file the wafer was built with: provides the target_* values "
            "and the nominal junction_width_b of each entry."))
        self.add_file("positions_json", "Junction positions JSON *", JSON_FILTER, description=(
            "The file the wafer was built with: provides josephson_junction_number, qubit_number "
            "and type, matched by position in each die."))
        self.add_text("marker_pattern", "Alignment marker cell", "cell name, * and ? allowed", description=(
            "Name of the marker cell (wildcards allowed). Markers inside the dies are ignored."))
        self.add_file("output_json", "Save as", JSON_FILTER, save=True, description=(
            "Empty: [GDS or layout file name]_rt_resistance.json, next to the layout."))
        self.add_check("write_csv", "Also save CSV tables")
        self.add_description("[name]_junctions.csv, with an empty measured_resistance_ohm column to "
                             "fill in, and [name]_markers.csv.")
        self.add_note("Each junction gets measured_resistance_ohm = null, to fill in with the measurement. "
                      "Positions are in um, in wafer coordinates (and relative to the die origin). "
                      "Targets are design values for the nominal width, before the column sweep.")
        self.add_buttons()

    def _accept_values(self, fields):
        self.settings = assembly_form.rt_settings_from_fields(fields, self._layout_filename)
        state = dict(fields)
        state.pop("output_json", None)
        assembly_form.save_state(self.SECTION, state)
