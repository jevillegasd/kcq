# Josephson junction placement and wafer assembly: user guide

This guide explains how to use the five macros in the KLayout menu
**kcq > Josephson junctions automatic placement**:

| # | Menu entry | Input | Output |
|---|------------|-------|--------|
| 1 | Extract Junction Positions | A die-frame GDS (or the open cell) with junction placeholder cells | **Positions JSON** |
| 2 | Save Junction Parameters | A junction PCell selected in the layout | An entry in the **parameters JSON** |
| 3 | Place Junctions | Positions JSON + parameters JSON | Junctions added to the open layout |
| 4 | Build Wafer | Die GDS + positions JSON + parameters JSON (+ optional files) | A multi-die wafer layout (GDS) |
| 5 | Export for RT Resistance Measurement | Fabrication GDS + the same two JSON files | RT measurement JSON (+ CSV) |

The macros are numbered in process order. You normally run 1 and 2 once to prepare the
two JSON files, use 3 to check the junctions on one die, run 4 to build the wafer for
fabrication, and run 5 when the wafer goes to the probe station.

Example files are in [`doc/examples/`](examples/):
[`junction_positions_example.json`](examples/junction_positions_example.json),
[`junction_parameters_example.json`](examples/junction_parameters_example.json) and
[`die_inserts_example.json`](examples/die_inserts_example.json).

---

## Contents

- [The two JSON files](#the-two-json-files)
- [1. Extract Junction Positions](#1-extract-junction-positions)
- [2. Save Junction Parameters](#2-save-junction-parameters)
- [3. Place Junctions](#3-place-junctions)
- [4. Build Wafer](#4-build-wafer)
- [5. Export for RT Resistance Measurement](#5-export-for-rt-resistance-measurement)
- [Junction width variation per column](#junction-width-variation-per-column)
- [Complete workflow example](#complete-workflow-example)
- [Technology settings](#technology-settings-wafer_assemblyjson)
- [Troubleshooting](#troubleshooting)

---

## The two JSON files

Every macro except Save Junction Parameters reads one or both of these files. The GDS does
not store junction numbers, qubit numbers or targets, so keep the files the wafer was built
with: you need them again for the RT export.

### Positions file: *where* each junction goes

The positions file is a list with one entry per junction. Positions are in µm, relative to the
origin of the die cell.

```json
[
  {
    "josephson_junction_number": 1,
    "qubit_number": "q0",
    "type": "real_qubit",
    "position": {"x": -4000.0, "y": 1000.0}
  },
  {
    "josephson_junction_number": 11,
    "qubit_number": null,
    "type": "test_structure",
    "position": {"x": -7300.0, "y": 6000.0}
  }
]
```

| Key | Meaning |
|-----|---------|
| `josephson_junction_number` | Unique number of the junction, 1..N. |
| `qubit_number` | The qubit the junction belongs to (e.g. `"q0"`). It selects the entry in `qubit_parameters`. Use `null` for junctions that take `default_parameters`. |
| `type` | `real_qubit` or `test_structure`. Recorded in the RT export. |
| `position` | `x`, `y` in µm from the die origin. |

Macro 1 creates this file. You fill in `qubit_number` by hand.

### Parameters file: *what* each junction is

Each entry names a PCell of the `kcq` library and stores **all** of its parameters, exactly as
in the PCell dialog:

```json
{
  "default_parameters": {
    "description": "Junctions without qubit_number (e.g. test structures)",
    "pcell": "Manhattan",
    "parameters": { "junction_width_b": 0.25, "junction_width_t": 0.3, "l_layer": "2/0", "...": "..." },
    "rotation": 180.0,
    "mirror_y": true
  },
  "qubit_parameters": {
    "q0": {
      "pcell": "Manhattan",
      "parameters": { "junction_width_b": 0.225, "...": "..." },
      "rotation": 180.0,
      "mirror_y": true,
      "target_resistance_ohm": 12500,
      "target_critical_current_nA": 25.0,
      "target_frequency_ghz": 5.2
    }
  },
  "junction_overrides": {
    "5": { "pcell": "ManhattanSQUID", "parameters": { "...": "..." } }
  }
}
```

**Which entry a junction uses:**

1. `junction_overrides["<josephson_junction_number>"]` if one exists, otherwise
2. `qubit_parameters["<qubit_number>"]` if the junction has a `qubit_number`, otherwise
3. `default_parameters`.

Things to know:

- Entries are **not merged**. Each one is a full snapshot. A parameter left out takes the PCell's
  default value, not the value from `default_parameters`.
- A `qubit_number` that has no entry in `qubit_parameters` is an error. It does not fall back to
  `default_parameters`.
- `rotation` (degrees) and `mirror_y` orient the instance. The mirror is applied first.
- Layers are written as `"layer/datatype"`, e.g. `"2/0"`.
- `description` and the three `target_*` keys are optional. They are written by hand, kept when
  macro 2 overwrites an entry, and copied into the RT export.

You normally write entries with macro 2 rather than by hand.

---

## 1. Extract Junction Positions

**Purpose:** create the positions file from a die frame that marks each junction location with
a placeholder cell.

### Before you run it

In the die-frame layout, place one instance of a placeholder cell (default name
`junction_placeholder`) where each junction goes. The **origin** of each placeholder is the
junction position. Draw the die's design area on the design-area layer (default `99/0`).
Placeholders inside it become real qubits, and placeholders outside it become test structures.

### Dialog

| Field | Description |
|-------|-------------|
| **GDS file** | The die-frame GDS to analyse. Leave it empty to analyse the current cell of the open layout. |
| **Placeholder cell name** | Name of the placeholder cell. It is case-insensitive, and the wildcards `*` and `?` are allowed. KLayout copies such as `junction_placeholder$1` also match. |
| **Design area layer** | `layer/datatype`, e.g. `99/0`. |
| **Keep placeholders stacked at the same position** | When this is off (the default), several placeholders at the same position count as one junction. |
| **Save positions as** | Output JSON. If it is empty, the file is `<GDS or layout file name>.json`, next to it. |

### What it does

1. It finds every placeholder instance, at any hierarchy level. Arrays, rotations and mirrors are
   taken into account.
2. It types each one `real_qubit` (origin inside the design area) or `test_structure`.
3. It sorts the entries: real qubits first, then top to bottom, then left to right.
4. It numbers them `josephson_junction_number` 1..N.
5. It writes the file with `qubit_number: null` for every entry.

A summary shows how many real qubits and test structures were found. The macro never changes
the layout.

### After you run it

Open the JSON file and **fill in `qubit_number`** for each junction that belongs to a qubit
(e.g. `"q0"`, `"q1"`). Leave `null` for junctions that should use `default_parameters`.

### Tips

- Extract from the **same die GDS** that you will give to Build Wafer, so the positions use the
  same origin.
- If the GDS has several top cells, placeholders from all of them are listed, each in its own top
  cell's coordinates, and a message warns you. Build Wafer only uses the top cell named `TOP`, so
  check that the positions come from that cell.
- If the summary warns that nothing is on the design-area layer, every junction is a
  `test_structure`. Choose the layer that actually outlines the design area and run the macro
  again.

---

## 2. Save Junction Parameters

**Purpose:** add or update an entry of the parameters file from a junction you have tuned in
the layout.

### Before you run it

1. Place a junction PCell from the `kcq` library (e.g. `Manhattan` or `ManhattanSQUID`) and set
   its parameters in the PCell dialog.
2. Rotate or mirror the instance as it should appear on the die.
3. **Select exactly one instance.** You can also select a junction container placed by macro 3
   or 4 (a `cl<n>_jj_...` cell). The PCell inside it is used.

### Dialog

| Field | Description |
|-------|-------------|
| *(summary line)* | The selected PCell, its number of parameters, its rotation and whether it is mirrored. |
| **Junction parameters JSON** | The file to write. It is created if it does not exist, and its folder must exist. |
| **Save into** | `qubit_parameters` (by qubit number), `junction_overrides` (by junction number), or `default_parameters`. |
| **Qubit / junction number** | For example `q0` for `qubit_parameters`, or `5` for `junction_overrides` (an integer ≥ 1). It is ignored for `default_parameters`. |

### What it does

It writes the PCell name, **every** parameter value, the rotation and the mirror into the chosen
entry. If the entry already exists, the macro asks before replacing it. The existing
`description` and `target_*` values are kept. Float noise such as `0.17500000000000002` is
rounded to `0.175`. The layout is not changed.

### Tips

- Repeat the macro for each qubit (`q0`, `q1`, ...) and once for `default_parameters` if some
  junctions have no `qubit_number`.
- Add `target_resistance_ohm`, `target_critical_current_nA` and `target_frequency_ghz` to each
  entry by hand. Macro 5 copies them into the measurement sheet.
- If you save from a junction placed by macro 3 or 4, you save its **drawn** width, which includes
  the column sweep. To store the nominal width, save from a column-1 junction placed with preset
  1, 3 or 4, or from a junction placed with variation `5` (none).
- Only PCells of the `kcq` library can be saved. Magnified instances are refused: only rotation
  and mirror can be stored.

---

## 3. Place Junctions

**Purpose:** add junctions to the layout that is open, for example to check them on a single
die before you build a wafer, or to add them to dies you placed by hand.

### Two modes

| Selection when you start the macro | Where the junctions go | Column used for the width sweep |
|------------------------------------|------------------------|---------------------------------|
| **One or more die instances selected** (all in the same parent cell) | Into the parent cell, at each selected instance's origin + the positions | Each die's rank among the distinct x positions, left to right. The column fields are greyed out. |
| **Nothing selected** | Into the current cell, at its origin + the positions | The **Column index** and **Number of columns** typed in the dialog |

### Dialog

| Field | Description |
|-------|-------------|
| **Junction parameters JSON** | Required. |
| **Junction positions JSON** | Required. |
| **Junction width variation per column** | See [Junction width variation per column](#junction-width-variation-per-column). A preview shows the offset of each column. |
| **Column index** / **Number of columns** | Used only when nothing is selected. |

### What it does

- If the layout does not use the `kcq` technology, the macro offers to switch it, because the
  junction PCells only exist in that technology.
- For each position it places a container cell named `cl<column>_jj_w<width>nm_<hash>`. The cell
  holds the junction PCell, the EBL writefield box and the patch pads. Identical junctions share
  one cell.
- The whole placement is a **single Undo step**. Press Ctrl+Z to remove it.

---

## 4. Build Wafer

**Purpose:** build the full multi-die fabrication layout in a new view.

### Dialog

| Field | Default | Description |
|-------|---------|-------------|
| **Single cell/die GDS** *(required)* | — | Layout of one die, repeated at every matrix position. Its bounding box sets the die size. If the file has several top cells, the one named `TOP` is used. |
| **Junction parameters JSON** | — | Required when a positions file is given. |
| **Junction positions JSON** | — | Leave it empty to build the wafer **without junctions**. |
| **Die inserts JSON** | — | Optional extra GDS cells (bridges, crossovers, ...) placed in every die. See below. |
| **Alignment marker GDS** | built-in cross | Placed at every die-gap crossing and outer corner. |
| **Etch test structure GDS** | built-in line comb | Placed in the header and the footer. |
| **Header title** | `FAB153` | Text written above the die matrix. Empty: no title. |
| **Sample size (mm)** | `45x45` | Sample outline (layer `100/3`). `45` means 45 × 45. You get a warning if the matrix does not fit. |
| **Matrix (rows x cols)** | `3x3` | Number of die rows and columns, e.g. `2x4`. |
| **Die gap, edge to edge (µm)** | `400` | Space between neighbouring dies. `400x300` sets x and y separately. Pitch = die size + gap. |
| **Junction width variation per column** | `1` | See [Junction width variation per column](#junction-width-variation-per-column). |
| **Save as GDS** | — | Output file. Empty: the wafer is only shown, not saved. |

The fields remember their last values between KLayout sessions (stored in
`~/.klayout/kcq_assembly_last.json`).

### What it builds

The result is a new layout tab with top cell **`multi_die_wafer`** containing:

1. **`sample`**: the sample outline, centred on (0, 0).
2. **The die matrix**: rows × cols dies, centred on (0, 0). There is one die cell per column
   (`single_die_col1`, `single_die_col2`, ...), each made of the die frame plus the inserts.
3. **Junctions** in every die, with the junction width set for that die's column. They are placed
   directly in `multi_die_wafer`, not inside the die cells.
4. **Alignment markers** at every die-gap crossing and outer corner, so (rows + 1) × (cols + 1)
   markers.
5. **`header`** (etch structure + title) above the matrix and **`footer`** (etch structure)
   below it.

The wafer is built off-screen first, so an input error never leaves a half-built view behind.
The summary shows the die size, the pitch, the number of junctions and any warnings.

### Die inserts file

```json
[
  {"gds": "benasque_bridge_70um.gds", "x": 0.0, "y": 1000.0},
  {"gds": "crossover_v1.gds", "x": 0.0, "y": -1000.0, "rotation": 0.0, "mirror": false}
]
```

`x`/`y` are in µm from the die origin. Relative `gds` paths are resolved from the folder of the
inserts JSON file. `rotation` and `mirror` are optional.

---

## 5. Export for RT Resistance Measurement

**Purpose:** produce the list of junctions to probe at room temperature, with their design
targets and the alignment-marker positions, ready to be filled in at the probe station.

### Dialog

| Field | Description |
|-------|-------------|
| **Fabrication GDS** | The wafer built by macro 4. Leave it empty to use the current layout. |
| **Junction parameters JSON** *(required)* | The file the wafer was built with. It provides the `target_*` values and the nominal width. |
| **Junction positions JSON** *(required)* | The file the wafer was built with. It provides the junction number, qubit and type, matched by position in each die. Both files default to the last ones used in Build Wafer. |
| **Alignment marker cell** | Name pattern of the marker cells. The default is `alignment_marker*`. Markers inside the dies are ignored. |
| **Save as** | Output JSON. Empty: `<GDS or layout name>_rt_resistance.json`, next to the layout. |
| **Also save CSV tables** | Also writes `<name>_junctions.csv` and `<name>_markers.csv`. |

### What it does

- It finds every junction container (`cl<n>_jj_...`) and every die (`single_die*`). Dies are
  numbered **row 1 = top, column 1 = left**.
- It matches each junction to a positions-file entry by its position inside its die (tolerance
  0.01 µm). From that entry it fills in `josephson_junction_number`, `qubit_number` and `type`,
  and from the parameters file it takes the targets and the nominal width.
- It records the **drawn** `junction_width_b` (including the column sweep) next to the
  `nominal_junction_width_b`. The targets are design values for the nominal width.
- It lists the alignment markers and flags the four outermost ones (top-left, top-right,
  bottom-left, bottom-right) as wafer-alignment references.
- It adds a `wafer` section with the sample outline, the die grid (rows, columns, pitch, die size)
  and each die's origin and outline.
- It gives every junction `measured_resistance_ohm: null`, for you to fill in during the
  measurement. The CSV has an empty column for it.

Coordinates are those of the layout as drawn: +x right, +y up, in µm. The layout defines no
wafer flat or notch, so load the sample with the layout's top (+y) edge on the side you use as
reference on the probe station.

### Output columns (junctions CSV)

`die_row, die_column, josephson_junction_number, qubit_number, type, x_um, y_um, x_in_die_um,
y_in_die_um, junction_width_b_um, nominal_junction_width_b_um, target_resistance_ohm,
target_critical_current_nA, target_frequency_ghz, measured_resistance_ohm`

### Warnings you may see

| Warning | Likely cause |
|---------|--------------|
| *N junction(s) are at no position of the positioning file* | The positions file is not the one the wafer was built with, or junctions were moved by hand. |
| *Die row R, column C: N of M positions have no junction* | Junctions were deleted from that die, or the wafer was built from a different positions file. |
| *No alignment marker found* | The marker cell has another name: set **Alignment marker cell** accordingly. |
| *The parameters file has no target_\* values* | Add the `target_*` keys to the parameters entries. |

If **none** of the junctions match a position, the export stops with an error and asks you to
choose the files the wafer was built with.

---

## Junction width variation per column

Macros 3 and 4 can change `junction_width_b` from one die column to the next, so one wafer covers
a range of junction sizes. `junction_width_t` moves by the same amount, so the top finger keeps
its extra width. PCells without a `junction_width_b` parameter are not swept, and no width goes
below 10 nm.

| Entry | Effect (columns numbered 1..N from the left) |
|-------|----------------------------------------------|
| `1` *(default)* | +25 nm per column. Column 1 is nominal. |
| `2` | Centred ±25 nm: the middle column is nominal (e.g. 3 columns: −25, 0, +25 nm). |
| `3` | +10 nm per column. Column 1 is nominal. |
| `4` | +10 % per column (column 1 = 100 %, column 2 = 110 %, ...). |
| `5` or `none` | No variation. |
| `20nm`, `0.025` (µm), `-10nm` | A custom step per column. Column 1 is nominal. |
| `10%`, `-5%` | A custom percentage step per column. |
| `0, 25nm, 50nm` | An explicit offset for each column. The list repeats if there are more columns than values. |

The dialog shows a live preview of the offset applied to each column. The column number is also
in each junction container's name (`cl2_jj_w250nm_...`).

---

## Complete workflow example

1. **Prepare the die frame.** In `my_die.gds`, add a `junction_placeholder` instance at each
   junction location and outline the design area on layer `99/0`.
2. **Run macro 1** on `my_die.gds`. This writes `my_die.json`. Open it and set `qubit_number` for
   each real-qubit junction (`"q0"`, `"q1"`, ...).
3. **Tune one junction per qubit.** Place a `Manhattan` PCell, set its widths and layers, and
   orient it.
4. **Run macro 2** for each qubit (`qubit_parameters`, key `q0`, then `q1`, ...) and once for
   `default_parameters`, all into `my_params.json`. Add the `target_*` values by hand.
5. **Check one die.** Open `my_die.gds`, select nothing, and **run macro 3** with column 1 of 1
   and variation `5`. Inspect the junctions, then undo.
6. **Run macro 4** with `my_die.gds`, `my_params.json` and `my_die.json`, a `3x3` matrix and
   variation `1`, and save the result as `wafer.gds`. Send `wafer.gds` for fabrication.
7. **Run macro 5** on `wafer.gds` with the same two JSON files, and tick *Also save CSV tables*.
   Take `wafer_rt_resistance_junctions.csv` to the probe station and fill in
   `measured_resistance_ohm`.

Keep `my_params.json` and `my_die.json` with `wafer.gds`. Step 7 needs exactly these files.

---

## Technology settings (`wafer_assembly.json`)

Layers and sizes of the shapes that the macros generate are read from
[`tech/kcq/wafer_assembly.json`](../tech/kcq/wafer_assembly.json):

| Key | Default | Used for |
|-----|---------|----------|
| `layers.writefield` | `100/6` | EBL writefield box around each junction |
| `writefield_size_um` | `100` | Size of that box |
| `layers.patch_pad`, `patch_pads_um` | `3/0`, two pads | Patch pads around each junction |
| `layers.sample` | `100/3` | Sample outline |
| `default_sample_size_um`, `default_die_gap_um` | 45000², 400 | Used when the dialog value is missing |
| `test_structure_margin_um` | `500` | Distance from the die matrix to the header and footer |
| `title_height_um`, `title_offset_y_um` | `2000`, `1200` | Title size and position in the header |
| `fallback_marker`, `fallback_etch` | — | Built-in marker and etch comb when no GDS is given |
| `extract_placeholder_cell`, `layers.extract_design_area` | `junction_placeholder`, `99/0` | Defaults of macro 1's dialog |

Shapes from imported GDS files (die frame, markers, inserts, etch structure) keep their own
layers. Junction PCells use the layers saved in the parameters file.

---

## Troubleshooting

| Message | What to do |
|---------|------------|
| *Select exactly one PCell instance of the kcq library* (macro 2) | Select a single instance, not a shape or several objects. |
| *PCell '...' comes from library '...'* (macro 2) | Only PCells of the `kcq` library can be saved. Place the junction from the `kcq` library. |
| *qubit_number 'qX' is not in the parameters file's qubit_parameters* | Add a `qX` entry with macro 2, or correct the `qubit_number` in the positions file. |
| *Junction N has no qubit_number and the parameters file has no default_parameters* | Save a `default_parameters` entry with macro 2. |
| *... has no 'pcell'* | The parameters file is in the old format (`junction_type`, ...). Save each entry again with macro 2. |
| *Could not create PCell ... from library 'kcq'* | The layout is not using the `kcq` technology. Accept the switch offered by macro 3. |
| *'...' has several top cells and none is named TOP* (macro 4) | Rename the die's top cell to `TOP`, or save a GDS with a single top cell. |
| *Die matrix exceeds the sample size* (warning) | Increase the sample size, or reduce the matrix or the gap. |
| *Select die instances that all live in the same parent cell* (macro 3) | Select dies from one cell only, or select nothing to place relative to the current cell. |
| *The current layout has no file name: choose an output JSON file* | Save the layout first, or fill in the output field. |
