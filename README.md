# Potato Pipeline

Build structural analysis pipelines graphically (Simulink style): MSC Nastran HDF5 results →
data manipulation, hand calculations, custom Python → Word report. Re-run the pipeline when
the input changes and the report is regenerated.

Status: under development (see [`CHANGELOG.md`](CHANGELOG.md)). Specification:
[`docs/spec/`](docs/spec/README.md).

## Installation

Potato Pipeline needs **Python 3.12 or later** and runs on Windows and Linux. The GUI opens
in Chrome or Edge, or in a Firefox tab.

### Windows: `install.bat`

Install Python and get the code (steps 1 and 2 below), then double-click `install.bat` in
the unpacked folder, or run it from a terminal:

```bat
install.bat            :: the tool, without the FE view block
install.bat --fem      :: the tool with the FE view block (about 800 MB more)
```

It always installs into `.venv` in its own folder, whatever folder the terminal is in. It
shows the folder, the Python it found and whether the FE view is included, and asks before
it changes anything. Running it again after downloading a new version updates the install.
Then start the tool with `apb-gui.bat` (double-click, or drop a pipeline file on it).

### With pip (no uv needed)

1. Install Python 3.12 or later, e.g. from [python.org](https://www.python.org/downloads/).
   Check with `python --version`.
2. Get the code: on GitHub, *Code > Download ZIP*, and unpack it. You can also use
   `git clone https://github.com/thuswm/potato-pipeline.git`. The download includes the
   examples.
3. In the unpacked folder, create a virtual environment and install the tool into it.
   Choose with or without the **FE view** block, which draws images of the FE model and
   needs PyVista/VTK (about 800 MB, so it is optional):

   | | Install command |
   |---|---|
   | without FE view | `python -m pip install .` |
   | with FE view | `python -m pip install ".[fem]"` |

   Windows (PowerShell or cmd), **without activating** the environment (always calls the
   `.venv`'s own Python, nothing else to remember):

   ```bat
   python -m venv .venv
   .venv\Scripts\python -m pip install ".[fem]"
   .venv\Scripts\apb gui examples\test_case.apb.json
   ```

   Windows, **with activating** (then `python` and `apb` mean the `.venv`'s, in this
   terminal only):

   ```bat
   python -m venv .venv
   .venv\Scripts\activate
   python -m pip install ".[fem]"
   apb gui examples\test_case.apb.json
   ```

   If `python` is not found but the `py` launcher is installed (it comes with the
   python.org installer), use `py -m venv .venv` for the first line. If PowerShell refuses
   to run `activate`, use the way without activating, or cmd.

   Linux:

   ```sh
   python3 -m venv .venv
   .venv/bin/python -m pip install ".[fem]"
   .venv/bin/apb gui examples/test_case.apb.json
   ```

   (or `source .venv/bin/activate` first, then `python -m pip …` and `apb …`).

   Leave out `[fem]` in these commands for the tool without FE view.

4. Run it later: `.venv\Scripts\apb gui` (Windows), `.venv/bin/apb gui` (Linux), or
   `apb gui` while the environment is active. `python -m apb …` works as well, and
   `apb --version` shows the installed version.

If git is installed, the tool alone, without the examples, can be installed straight from
GitHub, a given release or the latest:

```sh
python -m pip install git+https://github.com/thuswm/potato-pipeline@v0.1.0
python -m pip install "analysis-pipeline-builder[fem] @ git+https://github.com/thuswm/potato-pipeline"
```

To update, download the new version and run the install command of step 3 again in the
same environment (or `install.bat` again).

### Adding the FE view later

If the tool is installed without it, the *FE view* block, the block library (an "[fem]"
mark) and a notice when a pipeline with FE views is opened give the exact command, with the
full path of the tool's Python, e.g.:

```bat
"C:\work\potato-pipeline\.venv\Scripts\python.exe" -m pip install "pyvista>=0.49.3"
```

It works from any folder, without activating. Restart the tool afterwards. The other
blocks work without it; the example `examples/test_case.apb.json` uses FE views.

### Stresses and displacements as colours

The FE view can show displacements or CQUAD4 stresses as colours on the model. These images are
drawn by potato-mess (0.12 or later), a separate tool that is not publicly available yet. It is
optional: without it *Result colours* is switched off, and everything else works. A block of
your own with a figure output ([Adding your own blocks](#adding-your-own-blocks)) can supply
such images from any other tool; the report takes them the same way.

1. Request the results in the Nastran deck: `STRESS(PLOT) = ALL` (with or without `CORNER`),
   `DISPLACEMENT(PLOT) = ALL`, and the `.h5` file with `HDF5OUT` in the bulk data.
2. Set the unit system of the results in *Pipeline › Variables and settings…*. It gives the unit
   in the legend (`SI`: Pa, `SI_mm`: MPa); the values are not converted.
3. Add an *FE view*, choose the `.h5` file, show the *deformed* shape and set *Result colours*
   to *Stress von Mises*. The colours are the values at the element centres; *Average at the
   grids* gives a smooth picture. Elements without stresses in the file are grey.
4. *Legend from* and *Legend to* fix the legend, e.g. to compare load cases. Values above it are
   magenta, values below it light blue.

**FE view without a graphics card.** On a virtual machine, a remote server or a PC without
working OpenGL, drawing can fail with "no usable OpenGL on this computer". Replace VTK with
its software rendering build (slower, works everywhere; Python 3.12 only for now). In the
tool's folder (Linux: `.venv/bin/python`):

```bat
.venv\Scripts\python -m pip uninstall -y vtk
.venv\Scripts\python -m pip install --extra-index-url https://wheels.vtk.org vtk-osmesa
```

### With uv

```sh
uv sync --extra fem          # without "--extra fem": no FE view
uv run apb gui examples/test_case.apb.json
```

## Quick start

```sh
apb --help                                  # all commands
apb gui examples/fastener_loads.apb.json    # graphical editor in its own window
apb gui examples/test_case.apb.json         # modal + CBUSH margins on real Nastran files
apb run examples/test_case.apb.json         # run a pipeline without the GUI
apb h5view examples/fem/modal.h5            # look through an HDF5 result file
```

## Working on the canvas

- **Adding blocks:** click a block in the *Block library* (it lands in the middle of the
  view), or drag it to where you want it. The library's buttons expand or collapse all
  categories; the search field filters them.
- **Connecting:** drag from an output dot to an input dot. Ports are coloured by type, and
  connectors between incompatible types are refused with a message.
- **Selecting several blocks:** Ctrl+click adds or removes a block, Shift+drag on the empty
  canvas draws a box, Ctrl+A selects all, Esc clears. Drag one of them to move them all;
  Delete removes them (after asking).
- **Connectors:** *Pipeline › Variables and settings… › Connectors*: right-angled (default
  for new pipelines) or curved. Drag the vertical part of a right-angled connector sideways
  to move it.
- **Groups:** select blocks and press *Group* in the panel (or Ctrl+G). They become one
  group block; every connector that crosses its border becomes a port of the group block,
  labelled with the block inside, so you still see what goes where. Double-click a group
  to open it: its blocks, stubs for the outside ends, and a path bar *Pipeline › Name*
  (Esc goes back). Drop a connector on a group block to pick the port inside; *Use outside
  the group* in a block's panel makes one of its outputs a port of the group. *Ungroup*
  gives back exactly what was there: groups only change the view, never how the pipeline
  runs. `examples/test_case.apb.json` has two groups, *Fastener check* and *FE figures*.
- **Moving around:** scroll (two fingers on a touchpad, mouse wheel) pans, Ctrl+wheel or
  pinch zooms; *View › Fit to window*.

## Blocks

| Category | Blocks |
|----------|--------|
| Nastran | MSC Nastran analysis (run or reuse results), HDF5 results, eigenvalues, f06 tables (effective mass, grid point weight) |
| Table | Read Excel/CSV, constants, select/rename, filter, sort, computed column, envelope, join, stack, load case table, pick value, convert/set units |
| Loads / checks | Fastener loads (tension/shear), requirement check |
| Python | Your own `run(...)` function in a `.py` file, with templates |
| Figures | **Graph**: line, scatter, bar, horizontal bar, step, area, histogram and box plots from a table, with series per load case, reference lines and highlighting, sized for the report |
| Figures | **FE view** (optional `[fem]`): an image of the FE model from a Nastran `.h5`, the model with its boundary conditions, a deformed shape or a mode shape (also "the mode with the largest effective mass in X"), seen from a view you set once by rotating the model |
| Output | Write Excel, write CSV, Word report |

## Configuration

The GUI opens in a Chrome or Edge app window (no tabs or address bar). It is a separate
window, not a tab in a browser you already have open: it uses its own browser profile, so
the tool can tell when the window is closed. Closing the window or *File > Quit* ends the
program. Without Chrome or Edge, or with `--window browser`, it opens a tab in the default
browser instead; the program then ends 30 s after the last tab was closed. The console
says which of the two was opened.

Settings that are the same for every pipeline on a computer — how MSC Nastran is started
and how the GUI is shown — are set in *File > Settings of this computer…*. They are stored
in `config.toml` (`~/.config/apb/config.toml`, Windows `%APPDATA%\apb\config.toml`),
which can also be edited by hand:

```toml
[nastran]
path = "C:/MSC.Software/MSC_Nastran/2024.1/bin"   # folder with the nastran program
options = ["mem=4gb"]                             # added to every run

[gui]
window = "browser"        # app (default), browser or none
browser = "C:/Program Files/Google/Chrome/Application/chrome.exe"   # optional
```

A value set in a Nastran block wins over the file.

## Adding your own blocks

A block in the library is a small Python class. The usual way to make one:

1. **Try it out in a Python block.** Write the calculation as `run(...)` in a script and
   connect it in a pipeline until the result is right.
2. **Move it into a block class** in a package of your own (`my_blocks/__init__.py`). The
   parameters become a Pydantic model, so the GUI builds the property panel from them:

   ```python
   from typing import Any

   from pydantic import BaseModel, Field

   from apb.engine.block import Block, RunContext
   from apb.engine.types import Port, PortType


   class MarginParams(BaseModel):
       column: str = Field(description="Column holding the load")
       allowable: float = Field(description="Allowable load, same unit as the column")
       safety_factor: float = Field(default=1.5, description="Safety factor")


   class Margin(Block[MarginParams]):
       """Margin of safety per row: MS = allowable / (SF * load) - 1."""

       type_id = "my_blocks.margin"  # unique, never change it once used
       category = "My blocks"  # group in the library
       title = "Margin of safety"
       description = "Adds a column MS = allowable / (SF * load) - 1."
       inputs = (Port("table", PortType.TABLE, label="Loads"),)
       outputs = (Port("table", PortType.TABLE, label="With margins"),)
       Params = MarginParams

       def run(self, params: MarginParams, inputs: dict[str, Any], ctx: RunContext) -> dict[str, Any]:
           table = inputs["table"].copy()
           table["MS"] = params.allowable / (params.safety_factor * table[params.column]) - 1
           ctx.log(f"Lowest margin: {table['MS'].min():.3f}")  # goes to the block log
           return {"table": table}


   BLOCKS = (Margin,)
   ```

3. **Register it** with an entry point in the package's `pyproject.toml` and install the
   package into the same environment as the tool (`pip install -e .`):

   ```toml
   [project.entry-points."apb.blocks"]
   my_blocks = "my_blocks:BLOCKS"
   ```

   After a restart the block is in the library, for everyone who installs the package.

The standard blocks in `src/apb/blocks/` are built the same way and are good examples.
Saving a Python block to a personal or team library straight from the GUI is planned.

## Development

Requires [uv](https://docs.astral.sh/uv/).

```sh
uv sync --extra fem         # create .venv with Python 3.12, all dependencies and [fem]
uv run pytest               # tests
uv run ruff check . && uv run ruff format --check .
uv run mypy src
uv run apb --help           # command line
uv run apb gui examples/fastener_loads.apb.json   # graphical editor in its own window
uv run apb gui examples/test_case.apb.json        # modal + CBUSH margins on real Nastran files
uv run apb h5view examples/fem/modal.h5           # look through an HDF5 result file
uv run playwright install chromium                # once, for the browser tests
```

Tests that draw FE view images are marked `fem` and are skipped without PyVista;
tests of the result colours are marked `mess` and are skipped without potato-mess. A few tests
read real Nastran stresses that are not in this repository, from the folder in the environment
variable `APB_STRESS_DATA`, and are skipped when it is not set.
`uv run python tools/femview_perf.py OUT_DIR` times the FE view on a 100 000-element model.

## License

Copyright 2026 thuswm. Licensed under the [Apache License 2.0](LICENSE). The bundled
[Drawflow](https://github.com/jerosoler/Drawflow) is under the MIT License; see
[NOTICE](NOTICE).
