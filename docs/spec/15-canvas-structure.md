# 15 — Canvas Structure: Multi-Select, Right-Angled Connectors, Groups

Status: **reviewed 2026-12-01** (round 9): all four proposals of §5 accepted.

## 1. Purpose

From the user's test of 0.4.0 (2026-12-01): "The pipeline graph can quickly become messy. I
need ways to structure the lines (connectors that bend in 90 degrees …) and to group blocks
(clicking inside the group block will show the underlying connections. How is this done
without losing what goes where?)."

This spec adds three things to the canvas (spec 06):

1. **Multi-select** — select several blocks, move or delete them together (GUI-15, moved
   here from round 8). Needed to make a group.
2. **Right-angled connectors** — lines made of horizontal and vertical parts.
3. **Groups** — several blocks shown as one block; open it to see and edit its inside.

Decided before this spec (2026-12-01): **one level of groups** (a group cannot contain a
group); **bundles of connectors are left out** for now (revisit after groups are tried).

## 2. Requirements

| ID | Requirement | Prio |
|----|-------------|------|
| CS-01 | Ctrl+click adds a block to the selection or removes it | M |
| CS-02 | Shift+drag on the empty canvas draws a box; the blocks it touches are selected (plain drag still pans) | M |
| CS-03 | Ctrl+A selects all blocks of the view; Esc or a click on the empty canvas clears the selection | S |
| CS-04 | Dragging one selected block moves all selected blocks; the positions are saved | M |
| CS-05 | Delete removes all selected blocks and their connectors, after a confirmation when more than one block is selected (there is no undo) | M |
| CS-06 | With several blocks selected the panel says "N blocks selected", lists them and offers *Group* and *Delete* | M |
| CS-10 | Pipeline setting *Connectors*: *curved* (as today) or *right-angled* | M |
| CS-11 | A right-angled connector runs horizontal – vertical – horizontal; when the target is left of the source it goes around (5 parts) | M |
| CS-12 | The vertical part of a forward connector can be dragged sideways; its position is saved with the connector | S |
| CS-20 | *Group* makes the selected blocks one group block with a name; *Ungroup* gives back exactly the blocks and connectors that were there | M |
| CS-21 | Every connector that crosses the group's border is a port of the group block, labelled with the block and port inside, so the connectors outside still show what goes where | M |
| CS-22 | Double-click (or *Open* in the panel) opens a group: the canvas shows its blocks, the connectors between them, and the outside ends as labelled stubs; a path bar *Pipeline › Name* leads back | M |
| CS-23 | Inside an open group, blocks are edited, added, connected, run and previewed as on the main canvas | M |
| CS-24 | New connectors across the border can be made (§3.3.5) | M |
| CS-25 | The group block shows the run state of its blocks (the worst one) and a warning mark if one of them has warnings | M |
| CS-26 | One level: a group cannot contain a group | M |
| CS-27 | Groups change nothing for the engine: a grouped pipeline runs exactly as the same pipeline without groups, also from the command line | M |

## 3. Design

### 3.1 Multi-select (CS-01 … CS-06)

- The canvas (`canvas.js`) keeps its own set of selected blocks next to Drawflow's single
  selection; selected blocks get the blue border of a selected block today.
- **Ctrl+click** toggles a block; a plain click selects only that block (as today).
  **Shift+drag** on the empty canvas draws a dashed rectangle; on release every block that
  touches it is added. Plain drag on the empty canvas still pans (GUI-37).
- **Moving:** while one selected block is dragged, the others move by the same amount; one
  `blocks_moved` event with all new positions is sent at the end.
- **Delete key** with several blocks selected asks "Delete 4 blocks and their connectors?"
  (*Delete* / *Cancel*). One block: no question, as today.
- **Panel:** "4 blocks selected", the block labels (click one to select only it), buttons
  *Group* (§3.3) and *Delete*. Run to here, parameters and preview need a single block.
- The selection is a view state only; it is not saved.

### 3.2 Right-angled connectors (CS-10 … CS-12)

- **Setting:** *Pipeline › Variables and settings… › Connectors*: *Curved* / *Right-angled*,
  saved in the pipeline (`settings.connector_style`, `curved` | `right_angled`). Existing
  pipelines open with *curved*; **new pipelines are right-angled** (decided 2026-12-01).
- **Shape (forward, target right of source):** from the output port to the right, a
  vertical part at `x = x_out + bend · (x_in − x_out)`, then right into the input port.
  `bend` is 0 … 1, default 0.5 (half way). Corners are rounded with a 6 px radius, which
  makes lines that share a vertical part easy to follow.
- **Backward (target left of or below/above and too close to the source):** out to the
  right by 20 px, vertical to half way between the two blocks (or below the lower block if
  they overlap in height), horizontal to the left, vertical to the input's height, 20 px
  into the input. Automatic; not draggable in this round.
- **Dragging the vertical part (CS-12):** pointer over the vertical part of a connector
  shows a ↔ cursor and a thicker line (any connector, it need not be selected first;
  changed while building, 2026-12-01); dragging it changes `bend` (kept within 0.05 … 0.95), saved
  with the connector (`Connection.bend`, `null` = 0.5). When blocks move, the vertical part
  stays at the same fraction of the distance, so it never ends up outside the two blocks.
- Drawflow draws connector paths with one function (`createCurvature`); this is replaced
  by our own when the style is right-angled. Layout only: the engine ignores `bend`.

### 3.3 Groups (CS-20 … CS-27)

#### 3.3.1 The idea: the pipeline stays flat

The answer to "how without losing what goes where": **a group is only a view.** In the
file, blocks and connectors stay exactly as they are; a group is a name, a position and a
list of block ids:

```json
"groups": [
  {"id": "g1a2b3c4d", "name": "Fastener check", "position": [620, 240],
   "blocks": ["b51f0c2aa", "b7d1e9e03", "b0c44a1f8"]}
]
```

So the engine, the cache, the stored outputs, *Run to here* and `apb run` are not affected
(CS-27), and *Ungroup* only deletes this entry: every block and connector is still there.
A block belongs to at most one group. Groups never contain groups (CS-26).

#### 3.3.2 The group block on the canvas

- Drawn like a block: header with the group's name and below it "Group · 3 blocks", a
  slate header colour (`--apb-cat-group: #e2e8f0`) and a second border offset by 3 px (a
  "stack of cards"), so it is never mistaken for a single block.
- **Ports (CS-21)** are worked out from the connectors, not stored:
  - an **input port** for every *outside source port* that feeds blocks inside;
  - an **output port** for every *inside source port* that feeds blocks outside.
  One port per source port means that a table used by three blocks inside enters the group
  as one line, not three.
- **Port labels** name the inside end: *Fasteners › loads* for an input (if the outside
  source feeds several blocks inside: *Fasteners › loads (+2)*, the tooltip lists all);
  *Margins › margins* for an output. The outside end is visible anyway, as the line goes
  to it. Ports are ordered by the height of the inside block, so they roughly follow the
  layout inside. The port colour is the port type, as for any block.
- **State (CS-25):** the border shows the worst state of its blocks (error > running >
  stale > not run > done; skipped only if all are skipped); the warning badge if any block
  has warnings.
- Selecting the group block shows its panel: name (editable), the blocks inside (click to
  open the group with that block selected), the ports, buttons *Open*, *Ungroup*,
  *Delete*. The preview area shows nothing.

#### 3.3.3 Making and removing groups

- **Group:** select two or more blocks (§3.1), *Group* in the panel or Ctrl+G. The name is
  asked, default "Group 1", "Group 2" …. The group block is placed at the top-left corner of
  the selected blocks. Refused with a message if a selected item is a group block (CS-26).
- **Ungroup:** the blocks come back on the main canvas around the group block's position
  (their layout inside is kept; the top-left corner of the blocks goes where the group
  block was). Connectors are unchanged.
- **Delete** of a group block asks: *Delete the group and its 3 blocks* / *Ungroup only* /
  *Cancel*.
- A group whose last block is deleted disappears.

#### 3.3.4 Inside a group (CS-22, CS-23)

- **Open:** double-click on the group block, or *Open* in its panel. The canvas then shows
  only the blocks of the group, at their own positions (the inside has its own layout,
  independent of where the group block is), and the connectors between them.
- **Stubs:** each group port appears inside as a small labelled stub at the left (inputs)
  or right (outputs) edge of the blocks: *from Modal results › Table*, *to Test case report
  › items*. The stubs are drawn by the canvas, not stored; they connect to the blocks inside
  as the real connectors do.
- **Path bar** above the canvas: *Pipeline › Fastener check*; click *Pipeline*, press Esc
  (with nothing selected) or Backspace to go back. Zoom and pan of the main canvas are kept
  while a group is open.
- Inside a group everything works as on the main canvas: parameters, *Run* (always the
  whole pipeline), *Run to here*, preview, log (clicking an error inside a closed group
  opens the group and selects the block), add blocks (they become part of the group),
  delete, connect, multi-select, right-angled connectors. *Group* is not offered inside.

#### 3.3.5 New connectors across the border (CS-24)

- **Into a group:** from inside, drag from an input stub's dot to more inner input ports
  (the same outside source then feeds them too). For a source that does not enter the group
  yet: drag a line from that outside output port and drop it **on the group block**; a
  menu lists the input ports inside that can take it (same type, free), as *Fasteners ›
  loads*. Choosing one makes the connector; the group gets the port. If there is none, a
  message says why (round 10): "All matching inputs in 'FE figures' are already connected."
  or "No block in 'FE figures' has an input for this output (type Table)."
- **Out of a group:** from outside, drag from a group output port as from any output port
  (the source is the inner port). For an inner output that is not used outside yet: inside
  the group, the panel of a block has *Use outside the group…* per output port, which makes
  it a port of the group block (stored as `exposed` in the group, so it stays even before
  it is connected). Decided 2026-12-01.

#### 3.3.6 File format

`schema_version` becomes **2** (spec 12 §3.4):

- `groups` (list, default empty) as in §3.3.1, plus `exposed: [{"block", "port"}]`
  (§3.3.5);
- `Connection.bend` (number or `null`);
- `settings.connector_style`.

Files with schema 1 are read as they are (no groups, curved connectors) and written as
schema 2. A file of schema 2 opened in 0.4.0 gives the clear message "made with a newer
Potato Pipeline (file schema 2 …); please update", not a validation error. Checked on load:
group block ids exist, a block is in at most one group, a group is not empty (an empty
group is dropped with a note in the log).

### 3.4 Implementation notes

- `canvas.js` stays the only file that knows Drawflow (spec 06 §3.2). Drawflow has one
  selection, curved paths only and no groups; the selection set, the path function and the
  group/stub nodes are our additions. The "inside" view reuses Drawflow's *modules* (one
  module per open view), so leaving a group restores the main canvas without redrawing it.
- `EditorState` (Python) owns groups as it owns blocks: `group(ids, name)`,
  `ungroup(group_id)`, `group_ports(group_id)` (worked out from the connectors),
  `view_spec(group_id | None)` (what the canvas shows: blocks, connectors, group blocks,
  stubs).
- The engine (`apb.engine`) only gets the new fields in `PipelineModel` and ignores them.

### 3.4.1 Notes from building (2026-12-01)

- A **single block** can be grouped with Ctrl+G (the *Group* button is in the panel of two
  or more selected blocks).
- Removing a line that stands for several connectors (into a group input port, or into an
  output stub inside a group) removes all of them **without asking**: the line shows them
  as one.
- In the group view, a connector to an output stub cannot be drawn by hand (use *Use
  outside the group*); a connector to a group input port is refused with the hint to drop it
  on the group block.
- The canvas keeps a map from every drawn port to the real port (`apb.gui.groups.View`);
  a block added after the view was drawn is looked up in the pipeline.

### 3.5 Testing

- Engine: a pipeline with groups runs to the same results as without (CS-27); schema 1
  files load; a schema 2 file is refused by a tool that knows schema 1 (message); group
  validation (unknown id, block in two groups, empty group).
- `EditorState`: group ports for the cases one source → several inside blocks, inside
  source → several outside blocks, a connector inside only (no port), exposed ports;
  ungroup restores exactly; delete group with/without blocks.
- Browser: Ctrl+click, Shift+box, move together, delete with confirmation; right-angled
  setting, drag of the vertical part saved; group / open / path bar / back / ungroup;
  drop of an outside line on a group block offers the right ports; the error of a block
  inside a closed group selects it after opening the group.

## 4. Out of scope (this round)

Bundles of connectors (left out 2026-12-01), groups inside groups, copy/paste of blocks
(GUI-15 rest), undo/redo (GUI-13), saving a group to the block library (that is the user
block library, a later round), automatic layout, dragging a block into or out of an open
group (use *Ungroup* and *Group*), draggable parts of backward connectors.

## 5. Open questions

Answered 2026-12-01 (all as proposed):

1. New pipelines get **right-angled** connectors; existing pipelines keep *curved* until
   changed.
2. A new output of a group is made with **Use outside the group…** in the block panel
   (`exposed`); not every inner output is a port.
3. **One port per outside source port** (label "(+2)" when it feeds several blocks inside).
4. Multi-delete **asks when more than one block** is selected.
