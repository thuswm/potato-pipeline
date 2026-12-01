// Node canvas: a thin Vue wrapper around Drawflow (spec 06 §3.2).
//
// The canvas is only a view. User actions are reported to Python as events; Python is the
// source of truth and calls the methods below to change the view (or to undo a change it
// rejects). Changes made by Python are "quiet": they do not echo back as events.
import "drawflow";

function portIndex(cls) {
  return parseInt(String(cls).split("_")[1], 10) - 1;
}

//: Data type of a block dragged from the library (spec 06 GUI-41).
const BLOCK_MIME = "application/x-apb-block";

// Library entries carry their block type in `data-apb-type`; one listener per page puts it
// on the drag.
if (!window.__apbLibraryDrag) {
  window.__apbLibraryDrag = true;
  document.addEventListener("dragstart", (e) => {
    const entry = e.target instanceof Element ? e.target.closest("[data-apb-type]") : null;
    if (!entry) return;
    e.dataTransfer.setData(BLOCK_MIME, entry.dataset.apbType);
    e.dataTransfer.effectAllowed = "copy";
  });
}

// ---- right-angled connectors (spec 15 §3.2) ------------------------------------------------

const STUB = 20; // straight part at each port of a backward connector
const RADIUS = 6; // rounded corners

function numbers(d) {
  return (String(d).match(/-?\d+(\.\d+)?(e-?\d+)?/g) || []).map(Number);
}

/** Points of a right-angled connector from (sx, sy) to (ex, ey). */
function rightAnglePoints(sx, sy, ex, ey, bend) {
  if (ex - sx >= 2 * STUB) {
    const x = sx + bend * (ex - sx);
    return [[sx, sy], [x, sy], [x, ey], [ex, ey]];
  }
  // Backward (or too close): around, half way between the ports, or below both.
  const y = Math.abs(ey - sy) > 80 ? (sy + ey) / 2 : Math.max(sy, ey) + 60;
  return [[sx, sy], [sx + STUB, sy], [sx + STUB, y], [ex - STUB, y], [ex - STUB, ey], [ex, ey]];
}

/** SVG path through the points, with rounded corners. */
function roundedPath(points) {
  // Drop points that make no corner (repeated, or on a straight line), e.g. a level connector.
  points = points.filter((pt, i, all) => {
    if (i === 0 || i === all.length - 1) return true;
    const [px, py] = all[i - 1], [nx, ny] = all[i + 1];
    return !((px === pt[0] && pt[0] === nx) || (py === pt[1] && pt[1] === ny));
  });
  let d = `M ${points[0][0]} ${points[0][1]}`;
  for (let i = 1; i < points.length - 1; i++) {
    const [px, py] = points[i - 1], [cx, cy] = points[i], [nx, ny] = points[i + 1];
    const r = Math.min(RADIUS, Math.hypot(cx - px, cy - py) / 2, Math.hypot(nx - cx, ny - cy) / 2);
    const ax = cx - Math.sign(cx - px) * r, ay = cy - Math.sign(cy - py) * r;
    const bx = cx + Math.sign(nx - cx) * r, by = cy + Math.sign(ny - cy) * r;
    d += ` L ${ax} ${ay} Q ${cx} ${cy} ${bx} ${by}`;
  }
  const last = points[points.length - 1];
  return `${d} L ${last[0]} ${last[1]}`;
}

function esc(text) {
  const div = document.createElement("div");
  div.textContent = text == null ? "" : String(text);
  return div.innerHTML;
}

export default {
  template: `<div class="apb-canvas" tabindex="0"></div>`,
  props: { graph: Object },

  mounted() {
    const editor = new window.Drawflow(this.$el);
    editor.reroute = false;
    editor.curvature = 0.35;
    editor.zoom_min = 0.3;
    editor.zoom_max = 2.0;
    // Wheel: scroll pans, Ctrl + wheel / pinch zooms around the pointer (spec 06 GUI-37).
    // Drawflow's own handler (zoom on Ctrl + wheel only) is switched off before start().
    editor.zoom_enter = () => {};
    // Connector paths: Drawflow's curve, or right-angled (spec 15 §3.2). Drawflow calls this
    // for every connector, also while one is being drawn; the bend of a connector is applied
    // afterwards (see updateConnectionNodes below).
    this.connectorStyle = (this.graph && this.graph.connector_style) || "curved";
    const curve = editor.createCurvature.bind(editor);
    editor.createCurvature = (sx, sy, ex, ey, curvature, type) =>
      this.connectorStyle === "right_angled"
        ? roundedPath(rightAnglePoints(sx, sy, ex, ey, 0.5))
        : curve(sx, sy, ex, ey, curvature, type);
    const update = editor.updateConnectionNodes.bind(editor);
    editor.updateConnectionNodes = (id) => {
      update(id);
      this.applyBends(id);
    };
    editor.start();
    this.$el.addEventListener("wheel", (e) => this.onWheel(e), { passive: false });
    this.$el.addEventListener("dragover", (e) => {
      if (!e.dataTransfer.types.includes(BLOCK_MIME)) return;
      e.preventDefault(); // allows the drop
      e.dataTransfer.dropEffect = "copy";
    });
    this.$el.addEventListener("drop", (e) => {
      const typeId = e.dataTransfer.getData(BLOCK_MIME);
      if (!typeId) return;
      e.preventDefault();
      const p = this.toCanvas(e.clientX, e.clientY);
      this.$emit("block_dropped", { type_id: typeId, x: p.x, y: p.y });
    });
    this.editor = editor;
    this.byBlock = {}; // block id -> {nid, spec}
    this.byNode = {}; // Drawflow node id (string) -> spec
    this.silent = 0;
    this.selection = new Set(); // selected block ids (spec 15 §3.1); one block: Drawflow's too
    // Multi-select runs before Drawflow's own handlers (capture phase on the same element).
    this.$el.addEventListener("mousedown", (e) => this.onMouseDown(e), true);
    this.$el.addEventListener("mousemove", (e) => this.onHoverConnector(e));
    // Groups (spec 15 §3.3): double-click opens one; no right-click delete on groups and
    // stubs; a connector dropped on a group block's body asks for the port inside.
    this.$el.addEventListener("dblclick", (e) => {
      const id = this.blockOf(e.target);
      if (id && this.kindOf(id) === "group") this.$emit("group_open", { id });
    });
    this.$el.addEventListener("contextmenu", (e) => {
      const id = this.blockOf(e.target);
      if (id && this.kindOf(id) !== "block") {
        e.stopPropagation();
        e.preventDefault();
      }
    }, true);
    this.$el.addEventListener("mouseup", (e) => {
      const ed = this.editor;
      if (!ed.connection || !ed.ele_selected) return;
      const id = this.blockOf(e.target);
      if (!id || this.kindOf(id) !== "group") return;
      if (e.target instanceof Element && e.target.closest(".input")) return;
      const from = ed.ele_selected.closest(".drawflow-node");
      const spec = from ? this.byNode[from.id.replace("node-", "")] : null;
      const cls = [...ed.ele_selected.classList].find((c) => c.startsWith("output_"));
      if (!spec || !cls) return;
      this.$emit("dropped_on_group", {
        group: id, source_block: spec.id, source_port: spec.outputs[portIndex(cls)].name,
      });
    }, true);
    this.$el.addEventListener("keydown", (e) => this.onKeyDown(e), true);
    if (this.graph) this.load_graph(this.graph);

    editor.on("nodeMoved", (nid) => {
      const spec = this.byNode[String(nid)];
      if (!spec) return;
      const node = editor.getNodeFromId(nid);
      this.$emit("block_moved", { id: spec.id, x: node.pos_x, y: node.pos_y });
    });
    editor.on("nodeSelected", (nid) => {
      const spec = this.byNode[String(nid)];
      this.markSelection(spec ? [spec.id] : []);
      this.$emit("block_selected", { id: spec ? spec.id : null });
    });
    editor.on("nodeUnselected", () => {
      this.markSelection([]);
      this.$emit("block_selected", { id: null });
    });
    editor.on("nodeRemoved", (nid) => {
      const spec = this.byNode[String(nid)];
      delete this.byNode[String(nid)];
      if (spec) delete this.byBlock[spec.id];
      if (spec) this.selection.delete(spec.id);
      if (!this.silent && spec) this.$emit("block_removed", { id: spec.id });
    });
    editor.on("connectionCreated", (c) => {
      if (!this.silent) this.$emit("connection_created", this.describe(c));
    });
    editor.on("connectionRemoved", (c) => {
      if (!this.silent) this.$emit("connection_removed", this.describe(c));
    });
    this.$emit("ready");
  },

  methods: {
    // ---- multi-select (spec 15 §3.1) ----------------------------------------------------

    nodeEl(blockId) {
      const entry = this.byBlock[blockId];
      return entry ? document.getElementById(`node-${entry.nid}`) : null;
    },

    kindOf(blockId) {
      const entry = this.byBlock[blockId];
      return entry ? entry.spec.kind || "block" : null;
    },

    selectable(blockId) {
      return this.kindOf(blockId) !== "stub";
    },

    blockOf(target) {
      const el = target instanceof Element ? target.closest(".drawflow-node") : null;
      const spec = el ? this.byNode[el.id.replace("node-", "")] : null;
      return spec ? spec.id : null;
    },

    markSelection(ids) {
      // Show `ids` as selected. Several: our own mark, Drawflow's single selection is
      // cleared (so its Delete key and panel do not act on one block only).
      this.selection = new Set(ids);
      const multi = this.selection.size > 1;
      Object.keys(this.byBlock).forEach((id) => {
        this.nodeEl(id)?.classList.toggle("apb-multi", multi && this.selection.has(id));
      });
      const ed = this.editor;
      if (multi && ed.node_selected) {
        ed.node_selected.classList.remove("selected");
        ed.node_selected = null;
      }
    },

    emitSelection() {
      this.$emit("selection_changed", { ids: [...this.selection] });
    },

    setSelectionFromUser(ids) {
      const ed = this.editor;
      if (ed.node_selected && !(ids.length === 1 && this.blockOf(ed.node_selected) === ids[0])) {
        ed.node_selected.classList.remove("selected");
        ed.node_selected = null;
      }
      if (ids.length === 1) {
        const el = this.nodeEl(ids[0]);
        if (el) {
          el.classList.add("selected");
          ed.node_selected = el;
        }
      }
      this.markSelection(ids);
      this.emitSelection();
    },

    // ---- connector bends (spec 15 §3.2) -----------------------------------------------------

    connectionSvg(c) {
      const src = this.byBlock[c.source_block];
      const dst = this.byBlock[c.target_block];
      if (!src || !dst) return null;
      const out = src.spec.outputs.findIndex((p) => p.name === c.source_port);
      const inp = dst.spec.inputs.findIndex((p) => p.name === c.target_port);
      return this.$el.querySelector(
        `svg.connection.node_in_node-${dst.nid}.node_out_node-${src.nid}.output_${out + 1}.input_${inp + 1}`,
      );
    },

    applyBends(id) {
      // Redraw the right-angled connectors of node `id` (e.g. "node-5") with their own bend.
      if (this.connectorStyle !== "right_angled") return;
      const nid = String(id).replace("node-", "");
      this.$el
        .querySelectorAll(`svg.connection.node_in_node-${nid}, svg.connection.node_out_node-${nid}`)
        .forEach((svg) => this.drawBend(svg));
    },

    drawBend(svg) {
      const path = svg.querySelector(".main-path");
      if (!path || svg.dataset.bend === undefined) return;
      const n = numbers(path.getAttribute("d"));
      if (n.length < 4) return;
      const [sx, sy] = n, [ex, ey] = n.slice(-2);
      path.setAttribute("d", roundedPath(rightAnglePoints(sx, sy, ex, ey, Number(svg.dataset.bend))));
    },

    bendHandle(e) {
      // The connector whose vertical part is under the pointer, if it can be dragged.
      if (this.connectorStyle !== "right_angled") return null;
      const svg = e.target instanceof Element ? e.target.closest("svg.connection") : null;
      const path = svg && svg.querySelector(".main-path");
      if (!path) return null;
      const n = numbers(path.getAttribute("d"));
      const [sx, sy] = n, [ex, ey] = n.slice(-2);
      if (ex - sx < 2 * STUB) return null; // backward connectors are automatic
      const bend = svg.dataset.bend === undefined ? 0.5 : Number(svg.dataset.bend);
      const p = this.toCanvas(e.clientX, e.clientY);
      const x = sx + bend * (ex - sx);
      if (Math.abs(p.x - x) > 6 / this.editor.zoom + 2) return null;
      return { svg, path, sx, sy, ex, ey };
    },

    onHoverConnector(e) {
      const handle = e.buttons === 0 ? this.bendHandle(e) : null;
      this.$el.querySelectorAll("svg.connection .main-path.apb-bendable")
        .forEach((el) => { if (!handle || el !== handle.path) el.classList.remove("apb-bendable"); });
      if (handle) handle.path.classList.add("apb-bendable");
    },

    dragBend(e, h) {
      const move = (ev) => {
        const p = this.toCanvas(ev.clientX, ev.clientY);
        const bend = Math.min(0.95, Math.max(0.05, (p.x - h.sx) / (h.ex - h.sx)));
        h.svg.dataset.bend = String(bend);
        this.drawBend(h.svg);
      };
      const up = () => {
        document.removeEventListener("mousemove", move);
        document.removeEventListener("mouseup", up);
        if (h.svg.dataset.bend === undefined) return;
        const info = this.describe({
          output_id: [...h.svg.classList].find((c) => c.startsWith("node_out_node-")).slice(14),
          input_id: [...h.svg.classList].find((c) => c.startsWith("node_in_node-")).slice(13),
          output_class: [...h.svg.classList].find((c) => c.startsWith("output_")),
          input_class: [...h.svg.classList].find((c) => c.startsWith("input_")),
        });
        this.$emit("connection_bent", { ...info, bend: Number(h.svg.dataset.bend) });
      };
      document.addEventListener("mousemove", move);
      document.addEventListener("mouseup", up);
    },

    onMouseDown(e) {
      if (e.button !== 0) return;
      const handle = !e.ctrlKey && !e.shiftKey ? this.bendHandle(e) : null;
      if (handle) {
        e.stopPropagation(); // drag the vertical part instead of selecting the connector
        e.preventDefault();
        this.dragBend(e, handle);
        return;
      }
      const blockId = this.blockOf(e.target);
      const onPort = e.target instanceof Element && e.target.closest(".input, .output");
      if (blockId && (e.ctrlKey || e.metaKey) && !onPort && this.selectable(blockId)) {
        // Ctrl+click: add the block to the selection or take it out (CS-01).
        e.stopPropagation();
        e.preventDefault();
        const ids = new Set(this.selection);
        if (ids.has(blockId)) ids.delete(blockId);
        else ids.add(blockId);
        this.setSelectionFromUser([...ids]);
        return;
      }
      if (blockId && !onPort && this.selection.size > 1 && this.selection.has(blockId)) {
        e.stopPropagation(); // move all selected blocks (CS-04)
        e.preventDefault();
        this.dragSelection(e, blockId);
        return;
      }
      if (!blockId && e.shiftKey && !(e.target instanceof Element && e.target.closest(".connection"))) {
        e.stopPropagation(); // box select instead of panning (CS-02)
        e.preventDefault();
        this.boxSelect(e);
        return;
      }
      if (this.selection.size > 1 && !onPort) this.markSelection([]); // Drawflow takes over
    },

    dragSelection(e, clickedId) {
      const ed = this.editor;
      const nodes = [...this.selection].map((id) => {
        const entry = this.byBlock[id];
        const data = entry && ed.drawflow.drawflow[ed.module].data[entry.nid];
        return entry && data ? { id, nid: entry.nid, el: this.nodeEl(id), data, x0: data.pos_x, y0: data.pos_y } : null;
      }).filter(Boolean);
      const start = { x: e.clientX, y: e.clientY };
      let moved = false;
      const move = (ev) => {
        const dx = (ev.clientX - start.x) / ed.zoom;
        const dy = (ev.clientY - start.y) / ed.zoom;
        if (Math.abs(dx) + Math.abs(dy) > 2) moved = true;
        nodes.forEach((n) => {
          n.data.pos_x = n.x0 + dx;
          n.data.pos_y = n.y0 + dy;
          n.el.style.left = `${n.data.pos_x}px`;
          n.el.style.top = `${n.data.pos_y}px`;
          ed.updateConnectionNodes(`node-${n.nid}`);
        });
      };
      const up = () => {
        document.removeEventListener("mousemove", move);
        document.removeEventListener("mouseup", up);
        if (moved) {
          this.$emit("blocks_moved", {
            moves: nodes.map((n) => ({ id: n.id, x: n.data.pos_x, y: n.data.pos_y })),
          });
        } else {
          this.setSelectionFromUser([clickedId]); // a plain click selects only this block
        }
      };
      document.addEventListener("mousemove", move);
      document.addEventListener("mouseup", up);
    },

    boxSelect(e) {
      const rect = this.$el.getBoundingClientRect();
      const box = document.createElement("div");
      box.className = "apb-select-box";
      this.$el.appendChild(box);
      const start = { x: e.clientX, y: e.clientY };
      const draw = (ev) => {
        const x0 = Math.min(start.x, ev.clientX), y0 = Math.min(start.y, ev.clientY);
        box.style.left = `${x0 - rect.left}px`;
        box.style.top = `${y0 - rect.top}px`;
        box.style.width = `${Math.abs(ev.clientX - start.x)}px`;
        box.style.height = `${Math.abs(ev.clientY - start.y)}px`;
      };
      const up = (ev) => {
        document.removeEventListener("mousemove", draw);
        document.removeEventListener("mouseup", up);
        box.remove();
        const x0 = Math.min(start.x, ev.clientX), x1 = Math.max(start.x, ev.clientX);
        const y0 = Math.min(start.y, ev.clientY), y1 = Math.max(start.y, ev.clientY);
        const hit = Object.keys(this.byBlock).filter((id) => this.selectable(id)).filter((id) => {
          const r = this.nodeEl(id)?.getBoundingClientRect();
          return r && r.right >= x0 && r.left <= x1 && r.bottom >= y0 && r.top <= y1;
        });
        const ids = new Set([...this.selection, ...hit]);
        this.setSelectionFromUser([...ids]);
      };
      draw(e);
      document.addEventListener("mousemove", draw);
      document.addEventListener("mouseup", up);
    },

    onKeyDown(e) {
      const typing = e.target instanceof Element && e.target.closest("input, textarea, [contenteditable]");
      if (typing) return;
      const single = this.editor.node_selected ? this.blockOf(this.editor.node_selected) : null;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "a") {
        e.preventDefault(); // CS-03
        this.setSelectionFromUser(Object.keys(this.byBlock).filter((id) => this.selectable(id)));
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "g") {
        e.preventDefault(); // Group the selection (spec 15 §3.3.3)
        const ids = this.selection.size ? [...this.selection] : single ? [single] : [];
        this.$emit("group_requested", { ids });
      } else if (e.key === "Escape" && this.selection.size > 0) {
        this.setSelectionFromUser([]);
      } else if ((e.key === "Escape" || e.key === "Backspace") && this.view && !e.metaKey) {
        e.preventDefault(); // back to the main canvas (spec 15 §3.3.4)
        this.$emit("group_leave", {});
      } else if ((e.key === "Delete" || (e.key === "Backspace" && e.metaKey)) && single
                 && this.kindOf(single) !== "block") {
        e.stopPropagation(); // a group asks what to delete; a stub is not deleted
        e.preventDefault();
        this.$emit("delete_requested", { ids: [single] });
      } else if ((e.key === "Delete" || (e.key === "Backspace" && e.metaKey)) && this.selection.size > 1) {
        e.stopPropagation(); // Python asks first and removes them (CS-05)
        e.preventDefault();
        this.$emit("delete_requested", { ids: [...this.selection] });
      }
    },

    describe(c) {
      const src = this.byNode[String(c.output_id)];
      const dst = this.byNode[String(c.input_id)];
      return {
        source_block: src ? src.id : null,
        source_port: src ? src.outputs[portIndex(c.output_class)].name : null,
        target_block: dst ? dst.id : null,
        target_port: dst ? dst.inputs[portIndex(c.input_class)].name : null,
      };
    },

    nodeHtml(spec) {
      if (spec.kind === "stub") {
        // A stub inside an open group: the outside end of a group port (spec 15 §3.3.4).
        return `<div class="apb-stub-label" title="${esc(spec.label)}">${esc(spec.label)}</div>`;
      }
      const rows = (ports, cls) =>
        ports.map((p) => `<div class="${cls}" title="${esc(p.type)}">${esc(p.label)}</div>`).join("");
      const sub = `<div class="apb-sub">${esc(spec.type_title)}</div>`;
      return (
        `<div class="apb-head"><div class="apb-label">${esc(spec.label)}</div>${sub}</div>` +
        `<div class="apb-ports"><div class="apb-ins">${rows(spec.inputs, "apb-in")}</div>` +
        `<div class="apb-outs">${rows(spec.outputs, "apb-out")}</div></div>`
      );
    },

    decorate(nid, spec) {
      const el = document.getElementById(`node-${nid}`);
      if (!el) return;
      const mark = (ports, side) =>
        ports.forEach((p, i) => {
          const dot = el.querySelector(`.${side}s .${side}_${i + 1}`);
          if (!dot) return;
          dot.classList.add(`apb-port-${p.type}`);
          const extra = (p.multiple ? ", several connectors" : "") + (p.optional ? ", optional" : "");
          dot.title = `${p.label}: ${p.type}${extra}`;
        });
      mark(spec.inputs, "input");
      mark(spec.outputs, "output");
    },

    quiet(fn) {
      this.silent += 1;
      try {
        fn();
      } finally {
        this.silent -= 1;
      }
    },

    addQuiet(spec) {
      const nid = this.editor.addNode(
        spec.id, spec.inputs.length, spec.outputs.length, spec.x, spec.y,
        `apb-node apb-cat-${spec.category} apb-kind-${spec.kind || "block"}`, {}, this.nodeHtml(spec),
      );
      this.byBlock[spec.id] = { nid: String(nid), spec };
      this.byNode[String(nid)] = spec;
      this.decorate(nid, spec);
    },

    connectQuiet(c) {
      const src = this.byBlock[c.source_block];
      const dst = this.byBlock[c.target_block];
      if (!src || !dst) return;
      const out = src.spec.outputs.findIndex((p) => p.name === c.source_port);
      const inp = dst.spec.inputs.findIndex((p) => p.name === c.target_port);
      if (out < 0 || inp < 0) return;
      this.editor.addConnection(src.nid, dst.nid, `output_${out + 1}`, `input_${inp + 1}`);
      if (c.bend != null) {
        const svg = this.connectionSvg(c);
        if (svg) svg.dataset.bend = String(c.bend);
      }
    },

    // ---- methods called from Python ------------------------------------------------------

    set_connector_style(style) {
      this.connectorStyle = style;
      this.refresh_connections();
    },

    load_graph(graph, view = null) {
      // `view`: null = fit the pipeline into the window, "keep" = keep zoom and panning,
      // {x, y, zoom} = restore a saved view (the main canvas after leaving a group).
      this.connectorStyle = graph.connector_style || "curved";
      this.view = graph.view || null; // the open group, if any
      this.selection = new Set();
      this.quiet(() => {
        this.editor.clear();
        this.byBlock = {};
        this.byNode = {};
        graph.nodes.forEach((n) => this.addQuiet(n));
        graph.connections.forEach((c) => this.connectQuiet(c));
      });
      // Connection paths are computed from the rendered port positions: redraw them once
      // the browser has laid out the page, then fit the pipeline into the window.
      requestAnimationFrame(() => setTimeout(() => {
        this.refresh_connections();
        if (view === "keep") return;
        if (view && typeof view === "object") this.set_view(view);
        else this.fit_view();
      }, 60));
    },

    get_view() {
      const ed = this.editor;
      return { x: ed.canvas_x, y: ed.canvas_y, zoom: ed.zoom };
    },

    set_view(view) {
      const ed = this.editor;
      ed.canvas_x = view.x;
      ed.canvas_y = view.y;
      ed.zoom = view.zoom;
      ed.zoom_last_value = view.zoom;
      this.applyTransform();
    },

    refresh_connections() {
      Object.values(this.byBlock).forEach((e) => this.editor.updateConnectionNodes(`node-${e.nid}`));
    },

    onWheel(e) {
      e.preventDefault();
      const ed = this.editor;
      const unit = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? this.$el.clientHeight : 1;
      let dx = e.deltaX * unit;
      let dy = e.deltaY * unit;
      if (e.ctrlKey) {
        // Pinch (sent as Ctrl + wheel) or Ctrl + mouse wheel: zoom, keeping the point
        // under the pointer fixed. screen = c + (p - c) * zoom + translate.
        const capped = Math.max(-40, Math.min(40, dy));
        const zoom = Math.max(ed.zoom_min, Math.min(ed.zoom_max, ed.zoom * Math.exp(-capped * 0.005)));
        if (zoom === ed.zoom) return;
        const rect = this.$el.getBoundingClientRect();
        const sx = e.clientX - rect.left - rect.width / 2;
        const sy = e.clientY - rect.top - rect.height / 2;
        ed.canvas_x = sx - (sx - ed.canvas_x) * (zoom / ed.zoom);
        ed.canvas_y = sy - (sy - ed.canvas_y) * (zoom / ed.zoom);
        ed.zoom = zoom;
        ed.zoom_last_value = zoom;
        ed.dispatch("zoom", zoom);
      } else {
        if (e.shiftKey && dx === 0) [dx, dy] = [dy, 0]; // Shift + mouse wheel: sideways
        ed.canvas_x -= dx;
        ed.canvas_y -= dy;
      }
      this.applyTransform();
    },

    applyTransform() {
      const ed = this.editor;
      ed.precanvas.style.transform = `translate(${ed.canvas_x}px, ${ed.canvas_y}px) scale(${ed.zoom})`;
    },

    fit_view() {
      const nodes = Object.values(this.byBlock)
        .map((e) => document.getElementById(`node-${e.nid}`))
        .filter((el) => el);
      const ed = this.editor;
      if (!nodes.length) {
        this.reset_view();
        return;
      }
      let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
      nodes.forEach((el) => {
        x0 = Math.min(x0, el.offsetLeft);
        y0 = Math.min(y0, el.offsetTop);
        x1 = Math.max(x1, el.offsetLeft + el.offsetWidth);
        y1 = Math.max(y1, el.offsetTop + el.offsetHeight);
      });
      // Drawflow scales around the canvas centre c: screen = c + (p - c) * zoom + translate.
      const rect = this.$el.getBoundingClientRect();
      const margin = 40;
      const zoom = Math.max(ed.zoom_min, Math.min(1,
        (rect.width - 2 * margin) / (x1 - x0), (rect.height - 2 * margin) / (y1 - y0)));
      const cx = rect.width / 2, cy = rect.height / 2;
      const left = (rect.width - (x1 - x0) * zoom) / 2; // centred horizontally
      ed.zoom = zoom;
      ed.zoom_last_value = zoom;
      ed.canvas_x = left - cx - (x0 - cx) * zoom;
      ed.canvas_y = margin - cy - (y0 - cy) * zoom;
      this.applyTransform();
    },

    add_node(spec) {
      this.quiet(() => this.addQuiet(spec));
    },

    remove_node(blockId) {
      const entry = this.byBlock[blockId];
      if (entry) this.quiet(() => this.editor.removeNodeId(`node-${entry.nid}`));
    },

    update_node(spec) {
      const entry = this.byBlock[spec.id];
      if (!entry) return;
      entry.spec = spec;
      this.byNode[entry.nid] = spec;
      const content = document.querySelector(`#node-${entry.nid} .drawflow_content_node`);
      if (content) content.innerHTML = this.nodeHtml(spec);
      this.editor.drawflow.drawflow[this.editor.module].data[entry.nid].html = this.nodeHtml(spec);
    },

    replace_node(spec, connections) {
      // Ports changed (e.g. Python block): rebuild the node at its position, reconnect.
      const entry = this.byBlock[spec.id];
      this.quiet(() => {
        if (entry) {
          const node = this.editor.getNodeFromId(entry.nid);
          spec = { ...spec, x: node.pos_x, y: node.pos_y };
          this.editor.removeNodeId(`node-${entry.nid}`);
        }
        this.addQuiet(spec);
        connections.forEach((c) => this.connectQuiet(c));
      });
      requestAnimationFrame(() => this.refresh_connections());
    },

    connect(c) {
      this.quiet(() => this.connectQuiet(c));
    },

    disconnect(c) {
      const src = this.byBlock[c.source_block];
      const dst = this.byBlock[c.target_block];
      if (!src || !dst) return;
      const out = src.spec.outputs.findIndex((p) => p.name === c.source_port);
      const inp = dst.spec.inputs.findIndex((p) => p.name === c.target_port);
      this.quiet(() =>
        this.editor.removeSingleConnection(src.nid, dst.nid, `output_${out + 1}`, `input_${inp + 1}`),
      );
    },

    set_selection(ids) {
      // Select these blocks (from the panel), without an event back.
      const ed = this.editor;
      if (ed.node_selected) {
        ed.node_selected.classList.remove("selected");
        ed.node_selected = null;
      }
      if (ids.length === 1) {
        const el = this.nodeEl(ids[0]);
        if (el) {
          el.classList.add("selected");
          ed.node_selected = el;
        }
      }
      this.markSelection(ids);
    },

    select_node(blockId) {
      document.querySelectorAll(".apb-canvas .drawflow-node.apb-highlight")
        .forEach((el) => el.classList.remove("apb-highlight"));
      const entry = this.byBlock[blockId];
      if (entry) document.getElementById(`node-${entry.nid}`)?.classList.add("apb-highlight");
    },

    set_states(states) {
      Object.entries(states).forEach(([blockId, state]) => {
        const entry = this.byBlock[blockId];
        const el = entry && document.getElementById(`node-${entry.nid}`);
        if (!el) return;
        [...el.classList].filter((c) => c.startsWith("apb-state-")).forEach((c) => el.classList.remove(c));
        el.classList.add(`apb-state-${state}`);
      });
    },

    set_warnings(blockIds) {
      // A small mark on blocks whose log contains a warning (e.g. an analysis with warnings).
      const warn = new Set(blockIds);
      Object.entries(this.byBlock).forEach(([blockId, entry]) => {
        const el = document.getElementById(`node-${entry.nid}`);
        if (el) el.classList.toggle("apb-warn", warn.has(blockId));
      });
    },

    toCanvas(clientX, clientY) {
      // Canvas coordinates of a screen point: the inverse of
      // screen = c + (p - c) * zoom + translate (c: middle of the canvas element).
      const ed = this.editor;
      const rect = this.$el.getBoundingClientRect();
      const cx = rect.width / 2, cy = rect.height / 2;
      const sx = clientX - rect.left, sy = clientY - rect.top;
      return { x: cx + (sx - cx - ed.canvas_x) / ed.zoom, y: cy + (sy - cy - ed.canvas_y) / ed.zoom };
    },

    view_center() {
      // Canvas coordinates of the middle of the visible area (to place new blocks).
      // Inverse of screen = c + (p - c) * zoom + translate, for the screen point s = c.
      const ed = this.editor;
      const rect = this.$el.getBoundingClientRect();
      const cx = rect.width / 2, cy = rect.height / 2;
      return { x: cx - ed.canvas_x / ed.zoom - 105, y: cy - ed.canvas_y / ed.zoom - 40 };
    },

    reset_view() {
      const ed = this.editor;
      ed.canvas_x = 0;
      ed.canvas_y = 0;
      ed.zoom = 1;
      ed.zoom_last_value = 1;
      this.applyTransform();
    },

    zoom(direction) {
      if (direction > 0) this.editor.zoom_in();
      else this.editor.zoom_out();
    },
  },
};
