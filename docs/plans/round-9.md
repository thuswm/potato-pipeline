# PLAN — round 9 (2026-12-01)

Status: **approved 2026-12-01**, **done 2026-12-24** (released 0.5.0) (split into rounds accepted; bundles left out; one level of
groups). Completed plans are archived in `docs/plans/`.

Release at the end of the round: **0.5.0** (spec 12).

Scope: the user's notes from testing 0.4.0 with `[fem]` (`my_notes.md`, 2026-12-01). The
notes hold more than one round of work, so this round takes **installation, the block
library and structure on the canvas** (multi-select, right-angled connectors, groups). The
FE view items, the licence queue, the Word import, the data processing tool and the user
block library are proposed for the next rounds (see *Moved out*).

Each step starts with its spec change (first proposal, user reviews), then code and tests.

## A. Installation and the `[fem]` part

- [x] 1. **Spec: installation and missing `[fem]`** (spec 14 §3.12, reviewed 2026-12-01:
      notice once per session, `install.bat` safeguards, no Linux script). Found while
      reading the notes: the block's message today says
      `python -m pip install "analysis-pipeline-builder[fem]"`, which **does not work** (the
      package is not on PyPI). Proposal:
      - the message gives a command that works from anywhere, with the full path of the
        Python running the tool: `"<…>\.venv\Scripts\python.exe" -m pip install "pyvista>=0.49.3"`
        (that is all `[fem]` adds), and says to restart the tool afterwards;
      - opening a pipeline that has FE view blocks while `[fem]` is missing shows a notice
        with this command and a *Copy* button; the FE view panel and the library tooltip
        show it too;
      - README installation: `[fem]` becomes part of the numbered steps (with/without), and
        Windows shows both ways, with and without activating the environment (`.venv\Scripts\python -m pip install .`,
        `.venv\Scripts\apb gui …`).
- [x] 2. **Code and README** for step 1. Tests: message text with the interpreter path,
      notice on opening (browser test, `[fem]` hidden by a test switch).
- [x] 3. **`install.bat`** in the repository root: finds Python 3.12+ (`python`, else
      `py -3`), creates `.venv`, installs the tool, `install.bat --fem` also installs `[fem]`;
      ends by printing how to start the tool. Plus `apb-gui.bat` to start the GUI without
      activating. CI: the Windows job runs `install.bat` (without `--fem`) and
      `apb --version`.

## B. Block library

- [x] 4. **Spec 06 + code: the library as blocks.** Each entry is drawn as a small block
      with the rounded corners and the category colour it has on the canvas; *Expand all* /
      *Collapse all* buttons next to the search field (search still opens the categories
      with matches). Browser test: buttons, drag from a block-shaped entry still adds it.

## C. Structure on the canvas

- [x] 5. **Spec 15 — canvas structure** (reviewed 2026-12-01, all four proposals accepted):
      - **Multi-select** (moved from round 8): Ctrl+click, Shift+drag box, move and delete
        together, "N blocks selected" in the panel.
      - **Right-angled connectors:** a pipeline setting *Connectors: curved / right-angled*;
        right-angled lines run horizontal–vertical–horizontal, and the vertical part can be
        dragged sideways; its position is stored with the connection (layout only, the
        engine ignores it).
      - **Groups** (answer to "how without losing what goes where?"): the pipeline stays
        **flat** — blocks and connections in the file are unchanged, a group is only a
        list of block ids, a name and a position. So the engine, the cache and the run are
        untouched, and *Ungroup* gives back exactly what was there. On the canvas a group
        is one block; **every connection that crosses the group's border becomes a port**
        on it, labelled with the inner block and port (e.g. *Fasteners › loads*), so the
        connectors outside still show what goes where. Double-click opens the group: the
        canvas shows only its blocks, with the outside ends as small labelled stubs, and a
        path bar (*Pipeline › Wing box*) to go back. **One level only** (decided
        2026-12-01): a group cannot contain a group.
      - Bundles: left out (decided 2026-12-01); revisit after groups are tried.
      - Open question for the user: whether a group can be saved to the library (that is
        the user block library, see *Moved out*).
- [x] 6. **Multi-select.** Browser tests.
- [x] 7. **Right-angled connectors** (drawflow's path function replaced; drag of the
      vertical part). Browser tests; old pipelines open with curved lines.
- [x] 8. **Groups:** model (`groups` in the pipeline file, schema version bump with
      reading of older files), *Group* from the selection, group block with border ports,
      open / path bar / back, rename, *Ungroup*; run states shown on the group block (worst
      state of its blocks). Engine tests (a grouped pipeline runs exactly as the flat one),
      browser tests.

## D. Example, docs, release

- [x] 9. **Example and README:** the test case gets one or two groups (e.g. *Fastener
      check*, *FE figures*) and right-angled connectors; README sections for the library,
      multi-select and groups.
- [x] 10. **Release 0.5.0:** (CI run 46747240608 green; Windows test done 2026-12-24, see
      *Result* below) CI on `test/round-9`, Windows test by the user (checklist
      written here before the test: `install.bat` with and without `--fem`, the missing
      `[fem]` notice, library, multi-select, connectors, groups), changelog, version, tag,
      push to `main`, GitHub release, test branch deleted (by the user).

### Windows test of round 9 (user, on branch `test/round-9`)

Download the branch (*Code > Download ZIP* of `test/round-9`) and unpack it **twice**, into
two new folders, e.g. `C:\work\potato-a` and `C:\work\potato-b`.

**A. `install.bat` with `--fem`** (in `potato-a`):

1. Open cmd in **another** folder (e.g. `C:\`), run `C:\work\potato-a\install.bat --fem`.
   It shows `C:\work\potato-a\.venv (new)`, the Python it found and "FE view [fem]: yes",
   and asks *Continue? [Y/N]*. Answer **N**: "Cancelled. Nothing was changed", no `.venv`.
2. Run it again, answer **Y**: it installs, shows `apb --version` (0.5.0.dev0) and how to
   start. `C:\.venv` must not exist.
3. Copy `install.bat` alone into an empty folder and double-click it: "not in a Potato
   Pipeline folder … Nothing was changed", the window waits for a key.
4. Double-click `apb-gui.bat` in `potato-a`: the tool opens. Also drag
   `examples\test_case.apb.json` onto `apb-gui.bat`: the test case opens.

**B. The test case (in the tool from A):**

5. The canvas shows right-angled connectors and two group blocks, *Fastener check* and
   *FE figures*, with labelled ports ("Global margins › margins" …). *Run*: everything,
   the group blocks included, turns green.
6. Double-click *FE figures*: its four FE views, stubs "from Modal analysis › HDF5
   results" / "to Test case report › Items", the path bar *Pipeline › FE figures*. Select
   *Main mode T1*: the panel and preview work as before. Esc: back, zoom as before.
7. Drag the vertical part of a connector sideways (the pointer becomes ↔ over it); *File >
   Save*, reopen: it stays.

**C. Block library, selecting, groups** (*File > New*, or `examples\fastener_loads.apb.json`):

8. Library entries look like small blocks in their category colours; *Collapse all* /
   *Expand all* (icons next to "Block library"); drag *Read CSV* onto the canvas: it lands
   where dropped.
9. Ctrl+click three blocks (or Shift+drag a box around them): "3 blocks selected"; drag one:
   all three move. *Group*, name it: one group block. Double-click, Esc, *Ungroup*: the three
   blocks are back with their connectors.
10. Drop a connector from an output onto a group block: a menu lists the free inputs inside.
11. Select two blocks and press Delete: it asks first.

**D. Without `[fem]`** (in `potato-b`):

12. Run `install.bat` (no `--fem`), answer Y. Start with `apb-gui.bat` and open the test
    case: a dialog "FE view not installed" with the command, which starts with the full path
    of `potato-b\.venv\Scripts\python.exe`; *Copy* works. Open the test case again (*File >
    Open recent*): no dialog this time. The library shows *FE view* with "[fem]".
13. Paste the copied command into a cmd window **in any folder**: it installs PyVista.
    Restart the tool: *Run* now also draws the FE views.

Report back what differs. Then delete both folders.

**Result (user, 2026-12-24):** all as intended except step 10: dropping a connector on a group
said "No free input inside the group can take this output." Checked: this is the behaviour of
spec 15 §3.3.5 (only free inputs of a fitting type are offered). In the test case every input
in both groups is already connected, except *Global margins graph › reference* (a number).
The message does not say this; a clearer text is proposed for the next round.

## Moved out (proposal for the next rounds)

- **Round 10 (0.6.0) — FE view:**
  - **Read the `.bdf`** for the model view (own bulk data reader, no pyNastran: small,
    large and free field, `INCLUDE`s via the existing deck scanner, the same card set as the
    `.h5` reader). Model view only; deformed/mode/stress need the `.h5`.
  - **Stresses** (FV-13, and displacement contours FV-12): von Mises / components on
    CQUAD4 from the `.h5`, with a **controllable legend**: automatic or fixed min/max,
    number of colour bands, colour map, number format, title, position.
- **Round 11 (0.7.0) — solver licences and job queue:** a setting per computer *Nastran
  licences: N* (later Abaqus); the run starts independent solver blocks in parallel up to
  N and queues the rest, shown as *Queued* on the block. Needs the engine to run
  independent branches in parallel (today it runs one block at a time) — spec 01/09 first.
  An Abaqus block is a separate step after this.
- **Word document as report start:** read a `.docx` (headings and text) into the report
  editor's sections, then add sections and figures as today. Spec 05 first; round to be
  chosen.
- **Data processing tool** (user's notes 2026-11-28) and **user block library** (could
  start from a saved group) → after the above, spec first.
- **Connector bundles** (left out 2026-12-01): revisit after groups are tried.
- **FE view, later:** further element types (FV-02b), other coordinate systems, several
  images per block (FV-14).
- **Comparing runs**, **round 5 part B** (spec 02 §3.10) → backlog.
