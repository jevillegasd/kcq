# CLAUDE.md

kcq is a KLayout Salt package (manifest: `grain.xml`) for circuit-QED chip layout. The Python
code runs inside KLayout's embedded interpreter (`pya`). It is also tested headlessly with the
standalone `klayout` PyPI package. [README.md](README.md) covers the phase roadmap and the
coding standards in prose. This file covers what you need in order to change the code safely.

## Commands

```sh
uv sync                                   # dev env: pytest + klayout (provides pya headlessly)
uv run pytest                             # full suite, ~10 s
uv run pytest tests/test_router.py -k uturn   # one file / one test
```

- `conftest.py` puts `python/` on `sys.path`, so tests import `kcq.*` directly. Nothing is
  pip-installed.
- Known failure: `tests/test_frame_pcell.py::TestFrameLaunchers::test_mismatched_cpw_name_length_raises`.
  KLayout catches exceptions raised inside `produce_impl` and logs them, so they never reach
  the caller of `create_cell` (see "Gotchas"). The other ~364 tests pass.
- There is no linter or formatter config. The only enforced style check is
  `tests/test_standards_lint.py` (see below).

## Layout of the code

| Path | What lives there |
|---|---|
| `python/kcq/geometry/` | `router` (octilinear/Manhattan waypoint routing), `curves` (Euler/arc bends, S-bends), `cpw` (CPW synthesis from waypoints), `ground`, `pins` (pin standard), `meander` (serpentines of exact length), `couplers` (hammer/hugger capacitors), `purcell_readout` (readout resonator + Purcell filter layout) |
| `python/kcq/utils/` | `xml_parser` (technology lookup + `waveguides.xml`), `pcell_loader` (library registration), `connectivity_loader` (`kcq.lyt` `<connectivity>`), `metadata`, `log`, `errors` |
| `python/kcq/pcells/` | Technology-independent PCells (`Waveguide`, `Pin`), merged into every technology's PCell library |
| `python/kcq/assembly/` | Josephson junction placement, multi-die wafer build, junction-position extraction, RT-resistance export. Headless. |
| `python/kcq/gui/` | Logic behind the menu macros (snap, waveguide chain/extend/length, path→waveguide, assembly form parsing) |
| `python/kcq/verification/lint.py` | AST lint for the "shapes, not cell" rule |
| `python/kcq/lvs/`, `python/kcq/simulation/` | Empty placeholders for later phases |
| `tech/kcq/` | The default PDK: `kcq.lyt`, `lyp/kcq.lyp`, `waveguides.xml`, `wafer_assembly.json`, `pcells/`, `fixed_cells/`, `pymacros/register_libraries.py` |
| `pymacros/*.lym` | KLayout menu macros: XML wrappers holding Python in `<text>` |
| `doc/readme.html` | User manual. Code docstrings point to its sections instead of repeating them. |
| `doc/junction_assembly_guide.md`, `doc/examples/` | User guide for the five `assembly_*` macros, with example JSON |
| `doc/purcell_filter_design.md` | Design theory for the readout resonator + Purcell filter chain (from the Swiadek thesis), with corrected equations and how it maps to kcq. Read it before building readout/Purcell PCells or the planned ABCD/S21 module. |

## Architecture rules

**Thin GUI trigger, tested logic.** Each `.lym` macro only reads the selection or dialog,
calls a function in `kcq.gui.*` or `kcq.assembly.*`, and wraps the edit in
`view.transaction(...)` / `view.commit()` inside a `finally`. Put new logic in the Python
package and test it there. Each macro catches `KcqError` and shows it with
`pya.MessageBox.critical`, and has a last-resort `except Exception`.
`kcq/gui/assembly_dialogs.py` uses `pya.QDialog`, which the PyPI `klayout` package does not
have, so no test may import it. Put field parsing in `assembly_form.py` instead, which is tested.

**No hardcoded fabrication values.** Trace width, gap, clearance, bend radius and taper
length come from `xml_parser.get_cpw_params(tech_name, cpw_name)`. Assembly layers and sizes
come from `assembly.tech_config.load_assembly_config(tech)` (`wafer_assembly.json`). Literals
are acceptable only for UX tuning, such as `snap.MAX_SNAP_DISTANCE_UM`, with a comment saying so.

**Shapes, not cell.** Write `cell.shapes(li).insert(...)`, never `cell.insert(...)`. The same
applies to `is_empty`, `each`, `flatten`, `erase` and `clear` on variables named
`cell`/`top`/`top_cell`/`target_cell`. The test `test_kcq_package_source_is_clean` enforces this
over `python/kcq/` only (not over `tech/` or the tests). The check matches only those exact
bare names, so it would also flag a legitimate instance insertion such as
`top.insert(CellInstArray)`. Existing code inserts instances through `parent_cell`,
`container` or `self.cell`. Merge boolean results before writing them.

**Errors and logging.** Raise subclasses of `kcq.utils.errors.KcqError`
(`TechnologyNotFoundError`, `KcqConfigError`, `InvalidGeometryError`), never a bare
`ValueError`/`KeyError`. Log with `get_logger(__name__)`, never `print`.

## PCells and libraries

- `pcell_loader.register_library(tech)` registers two `pya.Library` objects: `"<tech>"` for
  PCells (from `tech/<tech>/pcells/` plus `python/kcq/pcells/`) and `"<tech>_fixed_cells"`
  for the GDS/OAS files in `tech/<tech>/fixed_cells/`. In the GUI, the `$autorun` script
  `tech/kcq/pymacros/register_libraries.py` calls it. In tests, a module-scoped autouse
  fixture calls `pcell_loader.register_library("kcq")`. Copy that fixture into any new test
  that creates PCells.
- PCells are discovered by file name. `Foo.py` must define a top-level class `Foo` that
  subclasses `pya.PCellDeclarationHelper`. Files whose name starts with `_` are helpers, not
  PCells. Each file is loaded on its own, outside any package, so a helper is imported as
  `import _utils`, never with a relative import.
- When a fixed cell is added, its `<stem>.json` sidecar supplies the pins (an imported GDS
  has no pin layer). Missing sidecar → warning only.
- Most PCells take `tech_name` and `cpw_name` parameters and size themselves from
  `waveguides.xml`. A PCell that creates another PCell (for example `ManhattanSQUID` creating
  `Manhattan`) uses `self.layout`, which is the library's own layout. Its
  `technology_name` is set at registration for that reason.

## Gotchas

- `layout.create_cell(name, lib_name, params)` always needs an explicit `lib_name`, because it
  does not fall back to `layout.technology_name`. It also returns `None` unless
  `layout.technology_name = "kcq"`: the libraries are scoped to their technology.
- A component made of several CPW parts (T-junctions, coupler pads) must union all its metal
  and all its envelopes, then write them once with `cpw.insert_cpw_geometry`. Writing each
  part separately lets one part's gap (1/0) etch through another part's trace. A fixed cell uses the two-argument form
  `create_cell(name, "kcq_fixed_cells")`. The three-argument form returns `None` for a fixed cell.
- An exception inside `produce_impl` does not propagate out of `create_cell`. KLayout logs it
  and you get an empty cell. Test validation by calling the helper directly or by checking
  the result, not with `pytest.raises` around `create_cell`.
- In instance-selection code, `ObjectInstPath.cell()` is the child cell and `.source()` is the
  parent cell that contains the instance.
- `xml_parser.find_technology_base_path` checks, in order: a KLayout-registered technology,
  then `KCQ_TECH_PATH` (separated by `os.pathsep`), then the repo's `tech/`. Tests that need
  custom CPW sizes write a temporary technology and point `KCQ_TECH_PATH` at it with
  monkeypatch (see `tests/test_cpw.py`). The parsed `waveguides.xml` is cached per file mtime.
- Units: µm in the API and in JSON, dbu = 0.001. Angles are in degrees, 0 = +x,
  counter-clockwise.

## Layer conventions (default `kcq` tech)

- Base metal uses negative lithography: `1/0` is the gap/keepout envelope, `1/1` the trace
  core, and `1/5` the ground-exclusion (clearance) layer. All CPW types use these same layers.
- Pins are drawn on `(layer, 4)` (`pins.PIN_DATATYPE`). A layer's Level is `layer // 10 + 1`
  (L1 = layers 0–9).
- Junctions are on `2/0`. Bookkeeping layers are `110/x`; metadata pointers are on `110/3`.
  Chip, wafer and writefield markers are on `100/x`.
- `kcq.lyt`'s `<connectivity>` is the single definition of net connectivity. Read it through
  `connectivity_loader`; don't copy it into a separate layer list.

## Assembly specifics

- The junction GDS does not record junction numbers or targets. Placement
  (`assembly.junctions`) and RT export (`assembly.rt_export`) both read them from the
  **positions JSON** and **parameters JSON**. RT export also finds junctions by the names of
  their container cells (`cl<col>_jj_w<nm>nm_<hash>`) and finds dies by `single_die*`. Changing
  those naming schemes breaks export of existing wafers.
- `wafer.py` is a port of an external `quantum_processor_gds` script. Its module docstring
  lists the intended differences.

## Docs

When behaviour visible to users changes, update the matching section of
`doc/readme.html` (and `doc/junction_assembly_guide.md` for the assembly macros). Docstrings
link to readme sections rather than repeating them, so keep the section titles stable.
