# PLAN — round 10 (2026-12-24)

Status: **approved 2026-12-24**, part C with potato-mess included (copyright name thuswm,
centre stresses for now, `.bdf` reader left out). Completed plans are archived in `docs/plans/`.

Release at the end of the round: **0.6.0** (spec 12).

Scope: **stresses in the FE view**, the Apache 2.0 licence, and a clearer message when a
connector is dropped on a group.

**Division of work (user, 2026-12-24):** the pipeline can work on its own, with simple FE
images and a simple report. The heavy FE work belongs in **potato-mess**, the heavy document
work in **potato-dachs**.

Each step starts with its spec change (first proposal, user reviews), then code and tests.

## A. Licence

- [x] 1. **Apache License 2.0:**
      - `LICENSE` (the full, unchanged licence text) and `NOTICE` (project name, copyright
        line, and the bundled Drawflow, MIT, whose own `LICENSE` stays next to it);
      - `pyproject.toml`: `license = "Apache-2.0"` and `license-files`, so that the installed
        package contains the licence texts, Drawflow's included (checked on a built wheel);
      - README section *License*; changelog.
      - No licence header in each source file: the licence recommends it but does not require
        it.
      - Checked 2026-12-24: the dependencies are installed separately, not bundled, and
        their licences (MIT, BSD, Apache, PSF, MPL 2.0) can be used by an Apache 2.0 project.
        All commits are by one author.
      - Versions up to 0.5.0 were published without a licence; it applies from this commit on.

## B. Connector dropped on a group

- [x] 2. **Spec 15 §3.3.5 + code: say why nothing is offered.** Two cases: "All matching
      inputs in 'FE figures' are already connected" and "No block in 'FE figures' takes a
      Table". Browser test for both.

## C. Stresses in the FE view, drawn by potato-mess

potato-mess stays private until it is more mature (user, 2026-12-24). So it is an **optional
addition** that brings the stress images; `apb.femview` stays, and everything it does today
works without potato-mess, also for other users and in CI.

**Separate projects (user, 2026-12-24):** every project can be used without the others, and users
can add their own alternatives. No dependency may break this (spec 00).

- [x] 3. **Reference data from real Nastran** (changed 2026-12-24). The user's own runs
      `stress_strain_full` (all 3000 CQUAD4) and `stress_strain_local` (elements 401-1400) are
      used: SOL 101, one subcase, 50 m/s2 in X and 10 m/s2 in Z, stresses and strains at centre
      and corners, as `.h5`, `.op2` and `.f06`.
      - [x] The data stays **outside this project**, in the separate fake data repository
        (`../0003_fake_data/fem/nastran`).
      - [x] Data checked: the centre stresses in `.h5` and `.op2` are identical, von Mises
        calculated from them agrees with Nastran's, the reactions balance the loads. Largest
        von Mises: 19.2 MPa at a centre, 19.9 MPa at a corner (element 805).
      - [x] Computer name and author names blanked in the fake data files.
      - [x] `examples/fem/static.bdf` removed: it does not need to be run any more.
      - [x] Tests that need the data read it from the folder in `APB_STRESS_DATA` and are
        skipped when it is not set (CI, other users): no fixed folder in the code.
- [x] 4. **potato-mess 0.12.0, in its own repository and plan** (draft written there): legend
      settings, the corner stress table (`QUAD_CN`), a check of its stresses against the `.op2`
      (the `.f06` has no printed stresses). All done 2026-12-24, also for elements without
      stresses (`stress_strain_local`); released the same day.
- [x] 5. **Spec 14 §3.13** (reviewed 2026-12-24).
- [x] 6. **Block:** the new parameters, the call to `potato_mess.api`, the messages without it.
- [x] 7. **Panel and *Set view...*:** the new fields, only when they apply. Browser tests.

## D. Example, docs, release

- [x] 8. **README:** a section on stress images, with the steps to make one from the user's own
      `.h5`. No example pipeline: the data of step 3 is not part of this project.
- [ ] 9. **Release 0.6.0:** CI on `test/round-10`, Windows test by the user (checklist written
      here before the test), changelog, version, tag, push to `main`, GitHub release, test
      branch deleted (by the user).

### Windows test of round 10 (user, on branch `test/round-10`)

Unpack the branch into a new folder, e.g. `C:\work\potato-c`, and run `install.bat --fem`.

**A. Without potato-mess**

1. Open `examples\test_case.apb.json` and *Run*: everything turns green, the report has the same
   FE images as in 0.5.0.
2. Drop a connector from *Modal analysis* (HDF5 results) on the group *FE figures*: "All matching
   inputs in 'FE figures' are already connected." From *Modal results* (Table): "No block in 'FE
   figures' has an input for this output (type Table)." From *Project constants › SF* on *Fastener
   check*: the menu with *Global margins graph*.
3. Open the group *FE figures* and select *Main mode T1*: *Result colours* is grey, with the
   line on potato-mess below it.

**B. With potato-mess** (a copy of its 0.12.0 folder on the PC)

4. Run the command shown under *Result colours* with the potato-mess folder filled in; restart the
   tool.
5. *Main mode T1*, *Result colours* → *Displacement*: the preview shows colours and a legend
   without a unit.
6. *File > New*, set the pipeline's unit system to `SI` (new pipelines start with `SI_mm`, and
   the legend would say MPa for values in Pa), add an *FE view* with `stress_strain_full.h5` (fake data repository), *Deformed
   shape*, *Stress von Mises*: the largest value agrees with step 3 of the plan. Then *Legend to* below the largest value: the elements above
   it turn magenta. *Advanced › Legend colours* 8: eight bands. *Average at the grids*: a smooth
   picture.
7. *Set view...*, turn the model, *Use this view*: the image on the right has the colours, in the
   new view.

Report back what differs.

## Moved out (proposal for the next rounds)

- **Purge identities from all repositories** (user, 2026-12-24: later, not now): computer
  names, personal names and e-mail addresses in the git history (old commits, branches, tags,
  commit authors), not only in the current files. Rewrites the history, so it needs a force
  push and new tags; existing clones keep the old data. Until then: blank the names in new files.

- **Round 11 (0.7.0) — other tools for the result colours** (user, 2026-12-24; spec first): an
  entry-point group, e.g.
  `apb.contour_renderers`, with a neutral description of the image. potato-mess becomes one
  renderer among others; today *Result colours* knows only potato-mess. `apb.femview` stays.
  Pipeline files do not change.
- **Round 11 (0.7.0) — solver licences and job queue:** a setting per computer *Nastran
  licences: N*; independent solver blocks run in parallel up to N, the rest is *Queued*.
  Spec 01/09 first. An Abaqus block is a separate step after this.
- **`.bdf` in the FE view** (user, 2026-12-24: wait): potato-mess reads `.bdf`, so
  this can use it.
- **Results to potato-dachs** (optional; a documented folder that any tool can read): a block
  that writes a source folder (`results/`, `figures/`,
  `data/`, `dachs-source.yaml`) as in its `docs/integration.md`. The Word report block stays
  simple.
- **Dashboard view** (user's notes 2026-12-24): several dashboards with plots, tables,
  numbers, text and figures from the pipeline. Kept for later.
- **Versions of an analysis / trade-off studies** (user's notes 2026-12-24): named snapshots of
  a run (pipeline, input file checksums, key results, description of the concept) and an
  overview comparing them. Includes the earlier *Comparing runs*.
- **Document editor for long writing sessions:** the user plans this as its own project.
- **Word document as report start**: potato-dachs has Word import; probably not needed here.
- **Data processing tool**, **user block
  library** (could start from a saved group), **undo on the canvas**, **better margin of safety
  calculations**.
- **FE view, later:** corner stresses, stresses of other elements, composites, further element types (FV-02b), other coordinate systems,
  several images per block (FV-14).
- **Connector bundles**, **round 5 part B** (spec 02 §3.10) → backlog.
