"""Multi-die wafer assembly and Josephson junction placement.

- kcq.assembly.junction_config: parameters / positioning JSON files (one
  kcq PCell + its parameters per entry) and per-column junction-width sweeps.
- kcq.assembly.tech_config: the technology's wafer_assembly.json (layers,
  writefield size, margins, ...).
- kcq.assembly.junctions: maps entries onto PCells, places junction container
  cells into a layout, and snapshots a placed PCell into an entry.
- kcq.assembly.wafer: builds the full multi-die wafer layout.

Everything here is headless (plain pya); the GUI triggers live in
kcq.gui.assembly_dialogs and pymacros/*.lym.
"""
