"""What the canvas shows of a pipeline with groups (spec 15 §3.3).

The pipeline stays flat (blocks and connections as they are); a group is only a view. This
module works out, for the main canvas or for the inside of one group:

* the **ports of a group block** from the connectors that cross its border (§3.3.2): one
  input port per *outside source port* feeding blocks inside, one output port per *inside
  source port* feeding blocks outside (plus the ``exposed`` ones);
* the **nodes and connectors** the canvas draws, and for every port drawn the real port it
  stands for (:class:`Endpoint`), so canvas events can be turned back into real connectors.

Pure functions on an :class:`~apb.gui.editor.EditorState`; no GUI code.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

from apb.engine.model import Connection, Group, PortRef
from apb.engine.types import types_compatible

if TYPE_CHECKING:
    from apb.gui.editor import EditorState

#: Separator between a block and its port in labels, e.g. "Fasteners > loads".
SEP = " \N{SINGLE RIGHT-POINTING ANGLE QUOTATION MARK} "

#: Canvas node id prefixes of the stubs inside an open group.
STUB_IN = "stub-in-"
STUB_OUT = "stub-out-"

EndpointKind = Literal["block", "group_in", "group_out", "stub_in", "stub_out"]


@dataclass(frozen=True)
class Endpoint:
    """The real port behind a port drawn on the canvas.

    Attributes:
        kind: ``block`` (a block's own port), ``group_in`` / ``group_out`` (a port of a
            group block), ``stub_in`` / ``stub_out`` (a stub inside an open group).
        port: For ``block``: the port itself. Otherwise the real **source** port the drawn
            port stands for (outside source for ``group_in`` / ``stub_in``, inside source for
            ``group_out`` / ``stub_out``).
        group: The group of a group port or stub.
    """

    kind: EndpointKind
    port: PortRef
    group: str | None = None


@dataclass
class GroupPort:
    """A port of a group block (spec 15 §3.3.2).

    Attributes:
        name: Port name on the canvas (``in:<block>.<port>`` / ``out:<block>.<port>``).
        label: The inside end, e.g. ``Fasteners > loads (+2)`` (with :data:`SEP`).
        type: Port type (of the source port).
        source: The real source port.
        inner: The inside ends: the targets (input port) or the source (output port).
        outer: The outside ends: targets of an output port (empty for an input port).
        y: Height used to order the ports like the blocks inside.
    """

    name: str
    label: str
    type: str
    source: PortRef
    inner: list[PortRef] = field(default_factory=list)
    outer: list[PortRef] = field(default_factory=list)
    y: float = 0.0


def _key(ref: PortRef) -> tuple[str, str]:
    return ref.block, ref.port


def port_label(state: EditorState, ref: PortRef) -> str:
    """``Block label > port label`` (with :data:`SEP`) of a real port (input or output)."""
    try:
        block = state.pipeline.block(ref.block)
    except KeyError:
        return f"{ref.block}{SEP}{ref.port}"
    inputs, outputs = state.ports(block)
    port = next((p for p in (*outputs, *inputs) if p.name == ref.port), None)
    cls = state.block_class(block)
    name = block.label or (cls.title if cls else block.type_id)
    return f"{name}{SEP}{port.display_name if port else ref.port}"


def _port_type(state: EditorState, ref: PortRef) -> str:
    try:
        block = state.pipeline.block(ref.block)
    except KeyError:
        return "Any"
    inputs, outputs = state.ports(block)
    port = next((p for p in (*outputs, *inputs) if p.name == ref.port), None)
    return str(port.type) if port else "Any"


def _with_more(labels: list[str]) -> str:
    return labels[0] + (f" (+{len(labels) - 1})" if len(labels) > 1 else "")


def group_ports(state: EditorState, group: Group) -> tuple[list[GroupPort], list[GroupPort]]:
    """Return the (input, output) ports of a group block, ordered like the blocks inside.

    Args:
        state: The editor.
        group: The group.
    """
    inside = set(group.blocks)
    y_of = {b.id: b.position[1] for b in state.pipeline.blocks}
    ins: dict[tuple[str, str], GroupPort] = {}
    outs: dict[tuple[str, str], GroupPort] = {}
    for c in state.pipeline.connections:
        src_in, dst_in = c.source.block in inside, c.target.block in inside
        if dst_in and not src_in:
            k = _key(c.source)
            port = ins.get(k)
            if port is None:
                port = ins[k] = GroupPort(
                    f"in:{k[0]}.{k[1]}", "", _port_type(state, c.source), c.source, y=1e18
                )
            port.inner.append(c.target)
            port.y = min(port.y, y_of.get(c.target.block, 0.0))
        elif src_in and not dst_in:
            k = _key(c.source)
            port = outs.get(k)
            if port is None:
                port = outs[k] = GroupPort(
                    f"out:{k[0]}.{k[1]}",
                    "",
                    _port_type(state, c.source),
                    c.source,
                    [c.source],
                    y=y_of.get(c.source.block, 0.0),
                )
            port.outer.append(c.target)
    for ref in group.exposed:
        k = _key(ref)
        if k in outs or ref.block not in inside:
            continue
        block = state.pipeline.block(ref.block)
        if not any(p.name == ref.port for p in state.ports(block)[1]):
            continue  # the port no longer exists (e.g. a Python block's ports changed)
        outs[k] = GroupPort(
            f"out:{k[0]}.{k[1]}", "", _port_type(state, ref), ref, [ref], y=block.position[1]
        )
    for port in ins.values():
        port.label = _with_more([port_label(state, r) for r in port.inner])
    for port in outs.values():
        port.label = port_label(state, port.source)
    order = sorted(ins.values(), key=lambda p: (p.y, p.name))
    return order, sorted(outs.values(), key=lambda p: (p.y, p.name))


#: Smallest vertical distance between two stubs.
STUB_GAP = 40.0


def _stub_heights(wanted: list[float]) -> list[float]:
    """Heights of stubs next to their blocks (``wanted``, ascending), at least STUB_GAP apart."""
    out: list[float] = []
    for y in wanted:
        out.append(max(y, out[-1] + STUB_GAP) if out else y)
    return out


def _port_spec(name: str, label: str, type_: str) -> dict[str, Any]:
    return {"name": name, "label": label, "type": type_, "multiple": True, "optional": True}


def group_node_spec(state: EditorState, group: Group) -> dict[str, Any]:
    """Describe a group block for the canvas (spec 15 §3.3.2)."""
    ins, outs = group_ports(state, group)
    n = len(group.blocks)
    return {
        "id": group.id,
        "kind": "group",
        "label": group.name,
        "type_title": f"Group · {n} block{'s' if n != 1 else ''}",
        "category": "group",
        "inputs": [_port_spec(p.name, p.label, p.type) for p in ins],
        "outputs": [_port_spec(p.name, p.label, p.type) for p in outs],
        "x": group.position[0],
        "y": group.position[1],
    }


@dataclass
class View:
    """What the canvas shows (main canvas or inside one group).

    Attributes:
        spec: JSON for the canvas: ``nodes``, ``connections``, ``connector_style``, ``view``.
        endpoints: For every drawn ``(node id, port name)``: the real port behind it.
        state: The editor, for blocks added after the view was drawn.
    """

    spec: dict[str, Any]
    endpoints: dict[tuple[str, str], Endpoint]
    state: EditorState | None = None

    def endpoint(self, node: str, port: str) -> Endpoint | None:
        """Return the real port behind a drawn port, if known.

        A block added (or whose ports changed) after the view was drawn is its own port.
        """
        found = self.endpoints.get((node, port))
        if (
            found is None
            and self.state is not None
            and any(b.id == node for b in self.state.pipeline.blocks)
        ):
            return Endpoint("block", PortRef(block=node, port=port))
        return found


def _conn(sb: str, sp: str, tb: str, tp: str, bend: float | None = None) -> dict[str, Any]:
    return {
        "source_block": sb,
        "source_port": sp,
        "target_block": tb,
        "target_port": tp,
        "bend": bend,
    }


def build_view(state: EditorState, group_id: str | None) -> View:
    """Work out the canvas content for the main canvas (``None``) or inside a group.

    Args:
        state: The editor.
        group_id: The open group, or ``None`` for the main canvas.

    Raises:
        KeyError: If there is no such group.
    """
    pipeline = state.pipeline
    member = {b: g for g in pipeline.groups for b in g.blocks}
    endpoints: dict[tuple[str, str], Endpoint] = {}
    nodes: list[dict[str, Any]] = []
    conns: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str, str]] = set()

    def add_conn(sb: str, sp: str, tb: str, tp: str, bend: float | None = None) -> None:
        if (sb, sp, tb, tp) not in seen:
            seen.add((sb, sp, tb, tp))
            conns.append(_conn(sb, sp, tb, tp, bend))

    def own_ports(block_id: str) -> None:
        block = pipeline.block(block_id)
        inputs, outputs = state.ports(block)
        for p in (*inputs, *outputs):
            endpoints[(block_id, p.name)] = Endpoint("block", PortRef(block=block_id, port=p.name))

    if group_id is None:
        for block in pipeline.blocks:
            if block.id not in member:
                nodes.append(state.node_spec(block))
                own_ports(block.id)
        for group in pipeline.groups:
            nodes.append(group_node_spec(state, group))
            ins, outs = group_ports(state, group)
            for p in ins:
                endpoints[(group.id, p.name)] = Endpoint("group_in", p.source, group.id)
            for p in outs:
                endpoints[(group.id, p.name)] = Endpoint("group_out", p.source, group.id)
        for c in pipeline.connections:
            gs, gt = member.get(c.source.block), member.get(c.target.block)
            if gs is not None and gs is gt:
                continue  # inside one group
            sb, sp = (
                (gs.id, f"out:{c.source.block}.{c.source.port}")
                if gs
                else (c.source.block, c.source.port)
            )
            tb, tp = (
                (gt.id, f"in:{c.source.block}.{c.source.port}")
                if gt
                else (c.target.block, c.target.port)
            )
            add_conn(sb, sp, tb, tp, c.bend if gs is None and gt is None else None)
    else:
        group = state.group(group_id)
        inside = set(group.blocks)
        blocks = [b for b in pipeline.blocks if b.id in inside]
        for block in blocks:
            nodes.append(state.node_spec(block))
            own_ports(block.id)
        ins, outs = group_ports(state, group)
        x0 = min((b.position[0] for b in blocks), default=0.0)
        x1 = max((b.position[0] for b in blocks), default=0.0)
        in_y = _stub_heights([p.y for p in ins])
        out_y = _stub_heights([p.y for p in outs])
        in_ids: dict[tuple[str, str], str] = {}
        for i, p in enumerate(ins):
            node_id = f"{STUB_IN}{i}"
            in_ids[_key(p.source)] = node_id
            endpoints[(node_id, "out")] = Endpoint("stub_in", p.source, group.id)
            nodes.append(
                {
                    "id": node_id,
                    "kind": "stub",
                    "label": f"from {port_label(state, p.source)}",
                    "type_title": "outside the group",
                    "category": "stub",
                    "inputs": [],
                    "outputs": [_port_spec("out", "", p.type)],
                    "x": x0 - 280,
                    "y": in_y[i],
                }
            )
        out_ids: dict[tuple[str, str], str] = {}
        for i, p in enumerate(outs):
            node_id = f"{STUB_OUT}{i}"
            out_ids[_key(p.source)] = node_id
            endpoints[(node_id, "in")] = Endpoint("stub_out", p.source, group.id)
            targets = [port_label(state, r) for r in p.outer]
            nodes.append(
                {
                    "id": node_id,
                    "kind": "stub",
                    "label": f"to {_with_more(targets)}" if targets else "not used outside yet",
                    "type_title": "outside the group",
                    "category": "stub",
                    "inputs": [_port_spec("in", "", p.type)],
                    "outputs": [],
                    "x": x1 + 300,
                    "y": out_y[i],
                }
            )
            add_conn(p.source.block, p.source.port, node_id, "in")
        for c in pipeline.connections:
            s_in, t_in = c.source.block in inside, c.target.block in inside
            if s_in and t_in:
                add_conn(c.source.block, c.source.port, c.target.block, c.target.port, c.bend)
            elif t_in:
                add_conn(in_ids[_key(c.source)], "out", c.target.block, c.target.port)
    spec = {
        "nodes": nodes,
        "connections": conns,
        "connector_style": pipeline.settings.connector_style,
        "view": group_id,
    }
    return View(spec, endpoints, state)


def no_input_reason(state: EditorState, group: Group, source: PortRef) -> str:
    """Say why no input inside a group can take an output (spec 15 §3.3.5).

    Args:
        state: The editor.
        group: The group the connector was dropped on.
        source: The output port the connector comes from.

    Returns:
        The message: the matching inputs are all connected, or none has a matching type.
    """
    outputs = state.ports(state.pipeline.block(source.block))[1]
    port_type = next(p.type for p in outputs if p.name == source.port)
    matching = any(
        types_compatible(port_type, port.type)
        for block_id in group.blocks
        for port in state.ports(state.pipeline.block(block_id))[0]
    )
    if matching:
        return f"All matching inputs in '{group.name}' are already connected."
    return f"No block in '{group.name}' has an input for this output (type {port_type})."


def real_connections(state: EditorState, view: View, drawn: dict[str, Any]) -> list[Connection]:
    """Return the real connectors a drawn connector stands for (for removing it).

    A line into a group input port stands for every connector from that source to blocks
    inside; a line into an output stub for every connector from that source to blocks
    outside.

    Args:
        state: The editor.
        view: The view the connector was drawn in.
        drawn: ``source_block``, ``source_port``, ``target_block``, ``target_port`` as drawn.
    """
    src = view.endpoint(str(drawn["source_block"]), str(drawn["source_port"]))
    dst = view.endpoint(str(drawn["target_block"]), str(drawn["target_port"]))
    if src is None or dst is None:
        return []
    source = src.port
    if dst.kind == "block":
        return [
            c
            for c in state.pipeline.connections
            if _key(c.source) == _key(source) and _key(c.target) == _key(dst.port)
        ]
    group = state.group(dst.group) if dst.group else None
    inside = set(group.blocks) if group else set()
    if dst.kind == "group_in":
        return [
            c
            for c in state.pipeline.connections
            if _key(c.source) == _key(source) and c.target.block in inside
        ]
    if dst.kind == "stub_out":
        return [
            c
            for c in state.pipeline.connections
            if _key(c.source) == _key(source) and c.target.block not in inside
        ]
    return []
