# 14 — FE View Block (images of the FE model)

Status: **reviewed** (round 7, 2026-11-26); §3.8–3.11 added and reviewed for round 8
(2026-11-28). Built in round 8. Decided 2026-11-26: renderer **VTK via PyVista**, an optional extra `[fem]` (changed 2026-11-28 from normal dependency); the first
version shows the **undeformed model with boundary conditions** and **deformed shapes / mode
shapes** of models with the elements CQUAD4, CBUSH, RBE2 and CONM2, in the basic coordinate
system; orthographic and perspective projection. Contours come later.

## 1. Purpose

Reports need pictures of the FE model: the model itself, the deformed shape under a load
case, and the main mode shapes. Today these are screenshots from a pre/post-processor,
taken by hand and redone whenever the model changes. The FE view block makes them part of
the pipeline. The user sets the view once by rotating, panning and zooming. After that the
image is re-created on every run from the current results, with no GUI involved.

## 2. Requirements

| ID | Requirement | Prio |
|----|-------------|------|
| FV-01 | Block *FE view*: reads the model and results from an MSC Nastran `.h5` file (a file parameter or the `h5` output of the analysis block) and outputs one image (`Figure` port) | M |
| FV-02 | Undeformed model: CQUAD4 as filled faces with edges, CBUSH as lines, RBE2 as spider lines, CONM2 as points (first version, 2026-11-26) | M |
| FV-02a | Boundary conditions: grids constrained by SPC/SPC1 (and the `PS` field of GRID) shown as symbols with the constrained DOFs (e.g. `123`), switchable | M |
| FV-02b | Further element types: CTRIA3, CQUAD8, CTRIA6, CBAR, CBEAM, CROD, CELAS, RBE3, solids (outer faces) | L |
| FV-03 | Colour by element type, by property (PID), or one colour; legend for the colours | M |
| FV-04 | Deformed shape for a static subcase (`NODAL/DISPLACEMENT`) and mode shape for a mode (`NODAL/EIGENVECTOR`), with a scale factor (automatic: largest deformation = 10 % of the model size; or a fixed factor) and an optional undeformed outline | M |
| FV-05 | **The view is set interactively**: a 3D view in the GUI where the user rotates, pans and zooms. *Use this view* stores the camera in the block's parameters | M |
| FV-06 | Standard views (isometric, ±X, ±Y, ±Z) and *Fit*, as buttons and as parameter values | M |
| FV-07 | The image is rendered **headless** from the stored camera on every run (CLI, GUI, CI), the same on Windows and Linux | M |
| FV-08 | Image text: a title (default e.g. "Mode 3 – 25.71 Hz" or "Subcase 2 – deformed, scale 48"), a coordinate triad, and the scale factor | M |
| FV-09 | Only some properties or element types shown (e.g. hide the fixture) | S |
| FV-10 | Mode chosen by number, or as "largest effective mass in T1/T2/T3/R1/R2/R3" (from the effective mass table, spec 02/§D) | S |
| FV-11 | Image size in pixels and a figure width in cm for the report; white background | M |
| FV-12 | Displacement contour (magnitude or a component) with a colour bar | L (next) |
| FV-13 | Stress contour (e.g. von Mises on shells) with a colour bar | L |
| FV-14 | Several images from one block (e.g. the first N modes), animation, picking nodes/elements in the view | L |

## 3. Design

### 3.1 Packages (separable, spec 00 architecture rules)

```
src/apb/femview/          # no imports from apb.engine or apb.gui: can become its own package
    mesh.py               # Mesh: node ids + xyz (basic system), elements by type, PID; pure numpy
    nastran_h5.py         # read Mesh + displacement/eigenvector fields from an MSC .h5 (h5py)
    camera.py             # Camera (position, focal point, view up, parallel scale, projection), standard views
    render.py             # Mesh (+ deformation) + Camera + options -> PNG bytes (PyVista, off-screen)
    scene_export.py       # Mesh -> glTF for the interactive view in the browser (numpy only, §3.8)
    render_job.py         # child process entry point: job file -> PNG (§3.8)
src/apb/blocks/fem/view.py   # the block (uses apb.femview only)
src/apb/gui/femview_editor.py # the view dialog
```

`apb.femview` follows the rules for separable tool packages (spec 00 §6.1): it imports nothing from the engine, the blocks or the GUI. That way the *mesh viewer* from the list of
helper tools can later be built on it as a standalone tool.

### 3.2 Reading the model (FV-01, FV-02)

From `NASTRAN/INPUT`: `NODE/GRID` (ID, CP, X, CD, PS) and the element tables `CQUAD4`,
`CBUSH`, `RBE2` (`GM`/`RB`) and `CONM2` (first version). Other element types found in the
file are listed in the block log and skipped, so the block never fails on them (FV-02b adds
them later).

Boundary conditions (FV-02a): `INPUT/CONSTRAINT` (`SPC`, `SPC1`; the SPC set used by the
subcase where the file says so, otherwise all sets) and the `PS` field of the grids. Each
constrained grid gets a small symbol (a cone/triangle glyph) with its DOFs as text,
switchable (`constraints`: on/off).

Coordinate systems (first version): **basic only**. Grids with `CP = 0` and `CD = 0` are
used as they are (all example files). A grid in another system stops the block with a
clear message ("grid 1001 uses coordinate system 5; the FE view supports the basic system
only for now"). Rectangular, cylindrical and spherical systems come later.

Results: `RESULT/NODAL/DISPLACEMENT` (subcase via `DOMAIN_ID` → `SUBCASE`) and
`RESULT/NODAL/EIGENVECTOR` (mode, frequency from `SUMMARY/EIGENVALUE`). Translations
`T1–T3` are in the `CD` system, which is basic in the first version.

### 3.3 Block (FV-01 … FV-11)

`fem.view`, title *FE view*, category **Figures**.

| Port | Type | |
|------|------|-|
| `file` (in, optional) | Text | The `.h5` path (e.g. from the Nastran analysis block); overrides the `file` parameter. Named as on the other HDF5 blocks (round 8) |
| `figure` (out) | Figure | The image (a PNG with `savefig`, like a stored figure, spec 08 §3.3) |

| Parameter | Values | Default |
|-----------|--------|---------|
| `file` | `.h5` file | empty |
| `show` | `model`, `deformed` (subcase), `mode` | `model` |
| `subcase` / `mode` | number; `mode` is text: a number or `max T1` … `max R3` (FV-10, from `MODAL/MODAL_MASS_FRACTION`) | first |
| `scale` | empty (automatic) or a number | automatic (10 % of the model size, rounded to 2 digits) |
| `undeformed_outline` | bool | true for deformed/mode |
| `color_by` | `type`, `property`, `uniform` | `property` |
| `hide_pids`, `hide_kinds` | properties (PIDs), element types | none |
| `edges` | bool | true |
| `constraints` | bool (FV-02a) | true |
| `projection` | `orthographic`, `perspective` | `orthographic` |
| `camera` | `{position, focal_point, view_up, parallel_scale, view_angle}` or a standard view name (`iso`, `+x`, …) | `iso` |
| `title` | text with `{mode}`, `{frequency}`, `{subcase}`, `{scale}` | per `show` (FV-08): none for the model, `Subcase {subcase} - deformed`, `Mode {mode} - {frequency} Hz`; the scale is always written in the lower right corner |
| `width_px`, `height_px` | int | 1600 × 1000 |
| `width_cm` | number (size in the report) | 16 |

Camera values are stored in the model's basic coordinates. When the model changes, the
same view still works. *Fit* (zoom to the whole model) is applied when the camera is a
standard view name, and is not applied when the user set an explicit camera.

### 3.4 Rendering (FV-07)

PyVista (`pyvista.Plotter(off_screen=True)`) builds one `UnstructuredGrid` (faces and
lines). It applies the camera, renders, and returns the PNG via
`screenshot(transparent_background=False)`. Both projections are available (2026-11-26):
orthographic (default: true proportions) and perspective; the dialog switches the 3D view
with it (`ui.scene` orthographic/perspective camera). The legend, title,
triad and scale text are added as VTK 2D actors, so the image needs no extra composition
step.

**Prototype result (round 7 step 9, 2026-11-26;** `tools/prototypes/femview_render.py`,
workflow *FE view prototype*, run 45885881015):

| Machine | Plain `vtk` wheel | Software rendering (`vtk-osmesa`) | xvfb |
|---------|-------------------|-----------------------------------|------|
| Developer PC, Linux, GPU | works: model 1.2 s, mode 0.13 s | – | – |
| CI Ubuntu (no GPU, no display) | **crash** (segfault, exit 139) | works: 1.6 s / 0.4 s | works: 3.3 s / 0.5 s |
| CI Windows (no GPU) | **crash** (segfault, exit 139) | works: 2.7 s / 1.4 s | – |
| User's Windows work PC | works: model 0.53 s, mode 0.13 s, glTF 0.03 s (228 kB) | – | – |

Model: `modal.h5`, 3008 grids, 3000 CQUAD4, 44 CBUSH, 40 RBE2, 40 SPC1 grids; reading
0.02–0.06 s; image 1600 × 1000. The images are the same on all machines that render.

Consequences for round 8:

1. **Render in a child process.** Where OpenGL is missing (VM, remote desktop, server) VTK
   does not raise an error, it crashes the process. Rendering inside the GUI server would
   take the whole tool down. The block runs the renderer in a separate process (the engine
   already runs Nastran that way, spec 09). A crash becomes a block error with a clear text:
   "The FE view could not be drawn: no usable OpenGL on this computer (exit 139). See
   README: software rendering."
2. **Which VTK build** (open question 5): the standard `vtk` wheel from PyPI (uses the
   graphics card; fast; crashes where there is none) or `vtk-osmesa` (software rendering;
   works everywhere, also in CI; slower for large models; comes from VTK's own package
   index `wheels.vtk.org`, not from PyPI, so the install command needs an extra
   `--extra-index-url`). The two cannot be installed together.
3. **CI** tests the block with `vtk-osmesa` on both platforms.
4. **The decisive test was the user's Windows PC** (round 7 step 10, 2026-11-28): the plain
   wheel renders there without errors, the images show the model, and the prototype
   environment (`pip install pyvista h5py`) takes **813 MB**.

### 3.5 Setting the view (FV-05, FV-06)

The block's panel has *Set view…*, which opens a dialog (like the report editor):

- **Left: interactive 3D view** with NiceGUI `ui.scene` (three.js, already part of
  NiceGUI). The mesh is sent as one glTF file written by `scene_export.py` (faces + edges,
  the colours as in the image), which keeps the browser fast for models of 100 000+
  elements. Rotate = left drag, pan = right drag / Shift + drag, zoom = wheel or pinch
  (same mouse use as the canvas, spec 06). The buttons are the standard views (iso, ±X, ±Y,
  ±Z) and *Fit*.
- **Right: the rendered image.** *Use this view* reads the camera from the browser
  (`scene.get_camera()`), stores it in `camera`, and renders the image with PyVista. What
  you see on the right is exactly what goes into the report. three.js and VTK draw a little
  differently (lighting, line widths), so the right side is the reference.
- The deformed shape / mode chosen in the panel is shown in the 3D view too, so the view
  can be set on the deformed model.

### 3.6 Performance targets

For 100 000 shell elements: reading ≤ 5 s, headless rendering ≤ 10 s, opening the view
dialog ≤ 5 s. The block caches the mesh per file (path + modification time) for the
session, so a second FE view block on the same file does not read it again.

**Measured (round 8 step 10, 2026-11-28,** `tools/femview_perf.py`, developer PC with GPU):
generated plate with 100 489 CQUAD4 (18.6 MB `.h5`), mode shape.

| Step | Target | Measured |
|------|--------|----------|
| Reading (mesh, results list, mode shape) | ≤ 5 s | 0.03 s |
| Image in the child process (incl. starting Python and VTK) | ≤ 10 s | 0.9–1.0 s |
| glTF for the 3D view | – | 0.19 s, 5.3 MB |
| *Set view…* until the model shows in the browser | ≤ 5 s | 1.1 s (image on the right after 2.4 s) |

No fixes needed. Observation: with 100 000 elements the edges cover the faces and the
model looks dark, in the 3D view and in the image; *Edges* off (Advanced) helps. Switching
edges off automatically for dense meshes is a possible later improvement. Software
rendering (`vtk-osmesa`) is slower; the CI times are in §3.4.

### 3.7 Dependency

`pyvista` (with `vtk`) was first decided as a normal dependency (2026-11-26); after the
prototype it became the **optional extra `[fem]`** (2026-11-28, open question 6).
The engine and the other blocks do not import it, so start-up
time does not grow.

**Correction (prototype, 2026-11-26):** the size is not about 100 MB (that is roughly the
download) but **about 560 MB installed** for VTK alone (1.1 GB for the whole environment
with PyVista and its dependencies in CI, versus a few hundred MB for the tool today). This
led to the optional extra (open question 6).

### 3.8 Rendering in a child process (round 8)

VTK is only ever loaded in a **child process**, never in the GUI or engine process
(§3.4, consequence 1). Reading the `.h5` (h5py) and writing the glTF for the browser
(numpy) do not need VTK, so they run in the tool's own process.

**glTF without VTK.** The prototype exported glTF through PyVista (`export_gltf`), which
needs VTK and a render window, so it could crash the GUI on a PC without OpenGL.
`scene_export.py` writes the glTF itself: one JSON file with an embedded binary buffer
(positions, triangle indices for the faces, line indices for edges, CBUSH and RBE2, one
material per colour). glTF 2.0 is a small, documented format; no new dependency.

**Call.** The block writes a job file and starts

```
<python of the tool> -I -m apb.femview.render_job <job.json>
```

with `sys.executable`, in the block's work folder, with a time limit (default 120 s).

| File | Content |
|------|---------|
| `job.json` (in) | `h5` path, `show`, subcase/mode, scale, colour/hide/edges/constraints options, projection, camera, title with its placeholders (filled in by the child, which alone knows the automatic scale), image size, output paths |
| `view.png` (out) | the image |
| `result.json` (out) | used scale factor, frequency, camera after *Fit*, skipped element types, warnings |

The child reads the `.h5` itself (the mesh cache, §3.6, is for the GUI and the dialog; the
child is short-lived). The job contains only plain values (spec 00 §6.1 rule 3).

**Exit and errors** → block result:

| Child result | Block |
|--------------|-------|
| exit 0, `view.png` exists | figure output; `result.json` warnings go to the block log |
| exit 2 (input error, e.g. grid in another coordinate system, mode not in the file) | block error with the child's message (last line of stderr) |
| exit 4 (PyVista / VTK not installed) | block error: "The FE view needs the optional part `[fem]`. Install it with: `python -m pip install "analysis-pipeline-builder[fem]"`" |
| crash: any other code (negative on Linux, e.g. -11; 139 from a shell; `0xC0000005` or 3 after `abort()` on Windows); exit 1 with a Python traceback is reported as "The FE view failed: …" instead | block error: "The FE view could not be drawn: no usable OpenGL on this computer (exit …). See README: *FE view without a graphics card*." |
| time limit | block error, the process is ended (as Nastran, spec 09 §3.4) |

stderr of the child is copied into the block log in every case.

**Return value.** The figure output is a `StoredFigure` made from `view.png` (spec 08 §3.3),
with its width in cm (`width_cm`), so the report places it at the right size like any
other figure. No matplotlib figure is created.

**Live preview and *Use this view*** go through the same child process. The dialog shows a
"Drawing…" note while it runs (≈ 1–2 s, most of it starting Python and loading VTK).

### 3.9 Without the optional part `[fem]` (round 8)

- The tool starts and works as before; the *FE view* block is always in the block library.
- Before starting the child, the block checks `importlib.util.find_spec("pyvista")` and,
  if missing, stops with the exit-4 message above (no child started).
- The panel shows the same text as a hint at the top, and *Set view…* still opens: the 3D
  view works (no VTK needed), only the rendered image on the right shows the hint.

### 3.10 Testing (round 8)

- Tests that render are marked `@pytest.mark.fem` and **skipped when PyVista is missing**
  (one skip reason, visible in the `-ra` summary). Reading, camera, glTF and job-file
  tests need no VTK and always run.
- **CI**, main workflow, Linux and Windows: the **Python 3.12** runs get `[fem]`, then
  `vtk` is replaced by `vtk-osmesa` (from `https://wheels.vtk.org`) so rendering works
  without a GPU. The **Python 3.13** runs install **without** `[fem]` (`vtk-osmesa` has no
  3.13 wheels, found 2026-11-28): the test suite passes with the FE rendering tests
  skipped, and the FE view block gives the exit-4 message.
- No image comparison (the images differ slightly between GPU and software rendering):
  tests check that the PNG exists, has the requested size, is not one colour, and that
  options change it (deformed ≠ undeformed, constraints on ≠ off).
- A crash is tested with a job option that only tests use (`"_test_crash": true`, the
  child calls `faulthandler._sigsegv()`, a real access violation like VTK's; `ctypes` reads
  of address 0 are caught by Python on Windows), so the error text is
  checked on both platforms. (Not `os.abort()`: on Windows it exits with code 3, which is
  why the missing-`[fem]` code is 4, not 3 as first proposed.)
- The boundary check of spec 00 §6.1 rule 7 covers `apb.femview`.

### 3.11 Installing (README text, round 8)

> **FE view (optional).** The *FE view* block draws images of the FE model. It needs
> PyVista/VTK, about 800 MB, so it is not installed by default:
>
> ```
> python -m pip install ".[fem]"            # from the downloaded folder
> python -m pip install "analysis-pipeline-builder[fem] @ git+https://github.com/thuswm/potato-pipeline"
> ```
>
> **FE view without a graphics card.** On a virtual machine, remote server or PC without
> working OpenGL the drawing can fail ("no usable OpenGL"). Replace VTK with its software
> rendering build (slower, works everywhere):
>
> ```
> python -m pip uninstall -y vtk
> python -m pip install --extra-index-url https://wheels.vtk.org vtk-osmesa
> ```

### 3.12 Installing and the missing `[fem]` (round 9, reviewed 2026-12-01)

From the user's test of 0.4.0 (2026-12-01): the install of `[fem]` is hard to find in the
README, and the tool must say how to add it. Found while reading the notes: the message of
§3.9 says `pip install "analysis-pipeline-builder[fem]"`, which **fails**, since the
package is not on PyPI.

**1. The message** (block error, exit 4, panel hint):

> The FE view needs the optional part [fem] (PyVista/VTK, about 800 MB), which is not
> installed. Install it with this command, then restart the tool:
>
> `"C:\work\potato\.venv\Scripts\python.exe" -m pip install "pyvista>=0.49.3"`

- The path is `sys.executable` of the running tool, so the command works from any folder
  and with or without an activated environment, and installs into the right environment.
- It installs `pyvista` directly (all that `[fem]` adds) instead of `".[fem]"`, which only
  works inside the downloaded folder. The version bound is read from the package's own
  metadata (`importlib.metadata.requires`, the `extra == "fem"` entry), so it follows
  `pyproject.toml`; if the metadata is unreadable, plain `pyvista`.
- Quoted on Windows and on Linux (paths with spaces).

**2. A notice when a pipeline is opened.** If the opened pipeline (or the example) has an
FE view block and PyVista is missing, a dialog says so **once per session** (the first
pipeline with an FE view opened after starting the tool; decided 2026-12-01): the message above,
the command in a box with a **Copy** button, and *Close*. Nothing else changes; the
pipeline opens and the other blocks run.

**3. In the block library** the *FE view* entry gets a small "[fem]" mark when PyVista is
missing, and its tooltip ends with "Not installed on this computer: select the block to
see how to add it."

**4. README, installation section** (replaces the text of §3.11):

- Step 3 gets the choice: `python -m pip install .` (without FE view) or
  `python -m pip install ".[fem]"` (with FE view, about 800 MB more). It is in the numbered
  steps, not only in its own section.
- Windows shows both ways side by side: **with activating** (as today) and **without**:

  ```bat
  python -m venv .venv
  .venv\Scripts\python -m pip install ".[fem]"
  .venv\Scripts\apb gui examples\test_case.apb.json
  ```

- A first line: "On Windows, `install.bat` does all of this" (point 5).
- The section *FE view (optional)* stays for adding it later (the command of point 1, with
  `python` of the activated environment) and for the note on software rendering.

**5. `install.bat`** (repository root, Windows, cmd):

```
install.bat            the tool, without FE view
install.bat --fem      the tool with FE view ([fem])
install.bat --yes      no question (used by CI); combines with --fem
```

**Where it installs.** Always in the folder the script is in (`%~dp0`), never in the
current folder of the terminal: double-clicking it in Explorer or calling it from any
folder gives the same result. It writes only `.venv` in that folder.

**Safeguards** (decided 2026-12-01):

- **It checks that it is in a Potato Pipeline folder:** if `pyproject.toml` (with
  `name = "analysis-pipeline-builder"`) is not next to the script, e.g. the `.bat` was
  copied somewhere on its own, it stops with a message and changes nothing.
- **It shows what it will do and asks first:**

  ```
  Potato Pipeline will be installed in:
    C:\work\potato\.venv   (new)          or   (exists, will be updated)
  Python: C:\Python312\python.exe (3.12.8)
  FE view [fem]: yes
  Continue? [Y/N]
  ```

  Anything but Y ends it without changes. `--yes` skips the question.

Steps:

1. Finds Python 3.12 or later (done before the question, which names it): `python`, else
   `py -3`; it checks the version (`sys.version_info >= (3, 12)`), so the Microsoft Store
   placeholder `python` and old versions are skipped. None found: a message with the
   python.org link, exit 1.
2. Creates `.venv` next to the script if it does not exist (an existing one is reused, so
   running it again after downloading a new version updates the install).
3. `.venv\Scripts\python -m pip install --upgrade pip`, then `pip install "<folder>"` or
   `pip install "<folder>[fem]"`, with the script's folder as a full path (not `.`). A failed step stops with its message and exit code.
4. Ends with `apb --version` and how to start: `apb-gui.bat` or
   `.venv\Scripts\apb gui examples\test_case.apb.json`, then waits for a key (also after
   an error), so the window does not close when the script was double-clicked; `--yes`
   skips the wait.

**`apb-gui.bat`**: starts `apb gui %*` from the `.venv` next to the script (also `%~dp0`),
so a pipeline file can be given or dropped on it; if `.venv` is missing it says to run `install.bat` first. The window stays
open with `pause` only when the tool ended with an error, so the message can be read.

No Linux script: the three Linux commands in the README are enough (decided 2026-12-01).

**Tests.** Unit: the message holds `sys.executable` and the bound from the metadata.
Browser: with PyVista hidden by a test switch (`APB_TEST_NO_FEM=1`, read only by
`apb.femview.runner.have_fem()`), opening the test case shows the notice and *Copy* is there; the library
entry has the mark. CI, Windows job: `install.bat --yes` called from another folder
(checks that it installs next to itself), then `.venv\Scripts\apb --version`; a copy of
`install.bat` alone in an empty folder stops without creating anything.

### 3.13 Stresses and displacements as colours, with potato-mess (round 10, proposal)

Status: **reviewed 2026-12-24**, built in round 10. Covers FV-12 and FV-13 for CQUAD4.

**Who draws what.** potato-mess (the user's FE pre/post-processor) already draws these images.
The pipeline does not build a second stress renderer. potato-mess is not public yet, so it is an
**optional addition**, and the FE view works as today without it:

| Image | Drawn by |
|-------|----------|
| No contour (model, deformed, mode shape) | `apb.femview`, as today: existing pipelines give the same images |
| With a contour | potato-mess, through `potato_mess.api` only |

`apb.femview` stays, also when potato-mess is public: the pipeline must be usable without any
other project (user, 2026-12-24; spec 00).

**New parameters** of `fem.view` (all optional, old files open unchanged):

| Parameter | Values | Default |
|-----------|--------|---------|
| `contour` (*Result colours*) | none; displacement: magnitude, X, Y, Z; stress: von Mises, X, Y, XY | none |
| `side` (stress components and von Mises) | `z1`, `z2`; for von Mises also `max` (larger of the two) | `max` (for a component, which has a sign, it means Z1) |
| `averaged` (*Average at the grids*, Advanced) | off: one value per element, at its centre, as Nastran prints it; on: averaged at the grids | off |
| `legend_min`, `legend_max` | number; empty = from the results | empty |
| `legend_bands` (Advanced) | number of colours; empty = smooth | empty |

- `averaged` is the switch for later: a further choice (corner values) can be added without
  changing old pipelines.
- Stress components are in the element's own system; the panel says so. Principal stresses are not in
  potato-mess yet and come later.
- With `show = model` a contour is drawn on the undeformed shape. With a mode shape only
  displacement is offered, unless the file has stresses for the modes.
- *Colour by* is not used while a contour is chosen; the panel hides it.
- The unit in the legend comes from the pipeline's unit system (the values are not converted).
  Displacements of a mode shape have no unit: their size is arbitrary.
- Values outside a fixed legend get their own colour (magenta above, light blue below);
  elements without a value are grey.

**Results that are not in the file.** The block stops with a message that names what is missing,
e.g. "modal.h5 has no shell stresses for mode 1. Request STRESS in the Nastran deck."

**Without potato-mess:** *Result colours* is shown but disabled, with the line "Needs potato-mess,
which is not installed (not publicly available yet)". A pipeline that uses a contour gives a
block error with the same text; it never draws the image without the colours instead.
`have_mess()` checks that it is installed and new enough for the legend settings.

**Installing** (while potato-mess is private): from its folder, with the full path of the tool's
Python as in §3.12: `"...\python.exe" -m pip install "<potato-mess folder>[render]"`. It is
not added to `pyproject.toml`, since `[fem]` must stay installable by everyone.

**Drawing** runs in a child process with a time limit, as today (§3.8);
`apb.femview.render_job` calls `potato_mess.api.render_result(safe=False)` there. Importing
potato-mess loads VTK, so it is never imported in the tool's own process, and errors become block
errors as for the other images.
The camera values are the same in both tools (checked 2026-12-24).

***Set view...*:** the 3D view on the left shows the shape without result colours; the image on
the right, which is what the report gets, has them.

**Testing.** Tests marked `mess` are skipped when potato-mess is missing, so also in CI while it
is private: they run on the developer PC before each release, and the plan's release step
says so. Always tested: the parameters, the translation to a potato-mess view, the messages without
it, and that a pipeline without a contour never needs it. Tests on real Nastran stresses read
`stress_strain_full.h5` and `stress_strain_local.h5` from the folder named by the environment
variable `APB_STRESS_DATA` and are skipped without it: that data is not part of this project.
potato-mess checks the values themselves against the `.op2` in its own tests.

## 4. Out of scope (first version)

Contours (FV-12, FV-13), several images per block, animation, picking, cutting planes,
results from `.f06` or `.op2`, other solvers (Abaqus), element coordinate system arrows,
loads as symbols, coordinate systems other than basic, element types other than CQUAD4,
CBUSH, RBE2, CONM2 (FV-02b).

## 5. Open questions

Answered 2026-11-26: both projections (orthographic default); basic coordinate system to
start; element types CQUAD4, CBUSH, RBE2, CONM2 plus boundary conditions.

Answered 2026-11-28, after the prototype test on the user's Windows PC:

5. **VTK build:** the standard `vtk` wheel from PyPI (it renders on the Windows work PC).
   Rendering runs in a child process; a crash becomes a block error pointing to the README
   note on software rendering (`vtk-osmesa`). CI uses `vtk-osmesa`.
6. **Optional extra `[fem]`** (`pip install "analysis-pipeline-builder[fem]"`), since the
   environment grows by about 800 MB. Without it, the FE view block shows an error with the
   command that adds it; the other blocks are not affected.

Answered 2026-11-28 (round 8 step 1):

7. **Time limit:** fixed 120 s per image; a block parameter only if large models need it.
8. **No automatic switch** to `vtk-osmesa` after a crash; the README command is enough.

Notes for round 8 from the prototype: glTF uses "Y up", Nastran "Z up" (the prototype's
PyVista export turned the model; **round 8:** the tool writes the glTF itself in model
coordinates and NiceGUI's `ui.scene` is Z up, so nothing is turned); export the property colours per element (not
interpolated per vertex); `scene.get_camera()` returns position, up and the orthographic
bounds but no target point, so the focal point is computed from the view direction and the
model centre. **Round 8:** `get_camera()` also lacks the zoom of the orthographic camera;
the dialog reads position, up, zoom and the orbit target (= focal point) from the browser
directly (`getElement(id).camera`, `.controls.target`). The 3D view has the image's aspect
ratio, so `parallel_scale = size / (2 · zoom)` gives the same picture.
