# PLAN — round 8 (2026-11-28)

Status: **approved 2026-11-28**, **done 2026-12-01** (released 0.4.0). Completed plans are archived in `docs/plans/`.

Release at the end of the round: **0.4.0** (spec 12).

Scope: build the **FE view block** from spec 14 and the round 7 prototype. Decided
2026-11-28: standard `vtk` wheel, rendering in a child process, PyVista as the optional
extra `[fem]`, CI with `vtk-osmesa`. The data processing tool stays in round 9 (user,
2026-11-28).

Each step starts with its spec change (first proposal, user reviews), then code and tests.
Example data: `modal.h5` (CQUAD4, CBUSH, RBE2, SPC, eigenvectors), `global_loads.h5`
(CBUSH, CONM2, RBE2, displacements).

## A. Groundwork

- [x] 1. **Spec 14 completed** (reviewed 2026-11-28; time limit fixed 120 s, no automatic
      switch to `vtk-osmesa`): how the child process is called (a job
      file in, a PNG and a short result file out, exit code → block error text), what the
      block says when `[fem]` is not installed, the test approach (FE tests are skipped
      when PyVista is missing; CI installs `vtk-osmesa`), and the install text for the
      README. User reviews.
- [x] 2. **Optional extra `[fem]`** in `pyproject.toml` (`pyvista`; `vtk` comes with it),
      and in the development environment. **CI:** the main workflow installs `vtk-osmesa`
      on Linux and Windows and runs the FE tests; one extra job without `[fem]` checks that
      the tool starts and the FE view block reports the missing extra clearly. The
      prototype workflow is removed.

## B. Package `apb.femview` (separable, spec 00 §6.1)

- [x] 3. **Mesh reader** (`mesh.py`, `nastran_h5.py`): grids, CQUAD4, CBUSH, RBE2, CONM2,
      property IDs; constraints from SPC/SPC1 and the GRID `PS` field; displacements per
      subcase and eigenvectors per mode with their frequency. Other element types are
      listed and skipped; a grid outside the basic system stops with the message from
      spec 14 §3.2. Tests on the three example files.
- [x] 4. **Camera** (`camera.py`): the camera values, standard views (iso, ±X, ±Y, ±Z),
      *Fit*, orthographic and perspective. Pure numpy, unit tests.
- [x] 5. **Rendering** (`render.py`): faces with edges, CBUSH lines, RBE2 spiders, CONM2
      points; colour by type, property or one colour, with a legend; constraint symbols
      with their DOFs; deformed shape / mode shape with automatic or fixed scale and the
      undeformed outline; hidden properties or element types; title, triad and scale text;
      image size in pixels, white background. Tests: image produced at the right size and
      not blank, the deformed image differs from the undeformed one; no image comparison.
- [x] 6. **Child process** (`python -m apb.femview.render_job job.json`): the block's only
      way to render. A crash (e.g. exit 139, no OpenGL) or a missing PyVista becomes a
      block error with the text from spec 14. Tests include a simulated crash.

## C. Block and GUI

- [x] 7. **Block `fem.view`** (*FE view*, category *Figures*): `h5` input port or `file`
      parameter, `figure` output; the parameters of spec 14 §3.3, incl. mode by number or
      *largest effective mass in T1 … R3* (FV-10); title with `{mode}`, `{frequency}`,
      `{subcase}`, `{scale}`; width in cm for the report; mesh cached per file and
      modification time. Tests for each `show` value and the report figure.
- [x] 8. **Panel:** only the fields of the chosen `show`; subcase and mode drop-downs filled
      from the file (mode with its frequency); colour, hide, edges, constraints,
      projection; standard view buttons; live preview of the image after a change (as the
      Graph block). Browser tests.
- [x] 9. **View dialog** (*Set view…*): glTF export (`scene_export.py`; Z up turned to the
      browser's Y up, colours per element), 3D view in `ui.scene` with rotate / pan / zoom
      as on the canvas, standard views, *Fit*, projection switch, deformed shape shown;
      *Use this view* stores the camera and shows the rendered image next to the 3D view.
      Browser tests: the dialog opens, *Use this view* changes `camera` and the image.
- [x] 10. **Performance check** against spec 14 §3.6 with a generated 100 000-element
      shell model (read, render, glTF, dialog opening). Measured times in spec 14; fixes
      only where a target is missed.

## D. Example, docs, release

- [x] 11. **Example:** the test case report gets FE view images: the model with its
      boundary conditions and the mode with the largest effective mass (from `modal.h5`),
      and the deformed shape of a global loads subcase. README: the FE view block, the
      `[fem]` install command, and the note on software rendering (`vtk-osmesa`) for PCs
      without usable OpenGL. The prototype script `tools/prototypes/femview_render.py` is
      removed.
- [x] 12. **Release 0.4.0:** (CI run 46146752460 green; Windows test passed 2026-12-01) CI on `test/round-8`, Windows test by the user (checklist
      written here before the test: install with `[fem]`, the test case images, *Set
      view…*, install without `[fem]`), changelog, version, tag, push to `main`, GitHub
      release, test branch deleted (by the user).

### Windows test of round 8 (user, on branch `test/round-8`)

Get the branch (*Code > Download ZIP* of `test/round-8`, or `git checkout test/round-8`) into
a **new** folder, so the environment starts clean.

**A. With `[fem]`** (Python 3.12 or 3.13):

```bat
python -m venv .venv
.venv\Scripts\python -m pip install ".[fem]"
.venv\Scripts\apb gui examples\test_case.apb.json
```

1. *Run*: all blocks turn green. `examples\output\test_case_report.docx` has the FE model
   (section 1), two mode shapes "largest effective mass in X / Y" (section 2) and the global
   deformed shape (section 3), each 16 cm wide and sharp.
2. Select *Main mode T1*: *Show* buttons (Model / Deformed shape / Mode shape), *Mode*
   drop-down lists the 10 modes with frequencies and "Largest effective mass in T1 … R3".
   Choose mode 3 → after about a second the preview shows "Mode 3 - 30.97 Hz".
3. Click the view buttons (+X, -Z, Iso …): the preview follows.
4. *Set view…*: the model in 3D on the left; rotate (left drag), pan (right drag), zoom
   (wheel); *Fit*; *Perspective*. *Use this view* → the image on the right shows the same
   view. *Close* → the panel says "set with Set view…"; *Run* → the report image has it.
5. *Colour by* → *Element type*; *Hide properties* → 1 and 2; *Constraints* off: the preview
   follows each change.
6. Add an *FE view* from *Figures* to an empty spot, type `fem\global_loads.h5` as file,
   *Deformed shape*: the line model with masses (dots) and the deformation.

**B. Without `[fem]`** (a second new environment, e.g. `.venv2`):

```bat
python -m venv .venv2
.venv2\Scripts\python -m pip install .
.venv2\Scripts\apb gui examples\test_case.apb.json
```

7. The tool starts. *Run*: everything except the four FE views and the report turns
   green; the FE views say "The FE view needs the optional part [fem]. Install it with: …".
   The FE view panel shows the same note at the top.

Report back what differs, and the size of `.venv` and `.venv2` (folder properties). Then
delete both.

## Moved out

- **Data processing tool** → round 9, spec first. Input from the user's notes
  (2026-11-28): table data with pandas DataFrames at its core; a GUI where the user sets up
  the processing steps; data and processing kept strictly separate; the processing is a
  Python script; first functions: row filters and new columns from formulas on other
  columns; first output: the code of a Python block, later also a standalone script.
  The per-tool package proposal (spec 00 §6.1) is made with it.
- **Canvas multi-select** → round 9 (Ctrl+click, Shift+drag box select, move/delete
  together, "N blocks selected").
- **User block library** → round 9, spec first.
- **FE view, later:** contours (FV-12, FV-13), further element types (FV-02b), other
  coordinate systems, several images per block (FV-14).
- **Comparing runs** (user's future ideas): keep input data and the chain of earlier runs
  (maybe the results) to compare them → not planned yet.
- **Round 5 part B** (load case names from the file, several subcases in one run; spec 02
  §3.10) → backlog.
