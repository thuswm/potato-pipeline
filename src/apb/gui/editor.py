"""Editor state of the GUI: the pipeline being edited and all edit rules (spec 06).

Pure Python without NiceGUI imports, so the rules are unit-testable. The canvas only shows
this state: every change the user makes on the canvas is sent here and accepted or
rejected (GUI-04), and the canvas is corrected if rejected.
"""

from __future__ import annotations

import graphlib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from apb.blocks.report.editing import ItemInfo, valid_item_name
from apb.engine.block import AnyBlockType
from apb.engine.graph import collect_variables, prepare
from apb.engine.model import (
    BlockInstance,
    Connection,
    Group,
    PipelineModel,
    PortRef,
    load_pipeline,
    save_pipeline,
)
from apb.engine.registry import BlockRegistry
from apb.engine.types import Port, PortType, types_compatible
from apb.engine.variables import referenced_names, rename_reference
from apb.gui.groups import View, build_view

PIPELINE_SUFFIX = ".apb.json"


def category_key(category: str) -> str:
    """Colour key of a library category: its first part, lower case (``Input/Nastran`` → ``input``).

    The canvas header and the library entry use the CSS class ``apb-cat-<key>`` (spec 06
    GUI-39).
    """
    return category.split("/")[0].strip().lower()


class _Unset:
    """Marker: remove a stored parameter (use the default)."""

    def __repr__(self) -> str:
        return "UNSET"


UNSET: Any = _Unset()


class EditError(ValueError):
    """An edit that is not allowed; the message is shown to the user."""


@dataclass(frozen=True)
class ConnectionKey:
    """Identifies a connection by its ports."""

    source_block: str
    source_port: str
    target_block: str
    target_port: str

    @classmethod
    def of(cls, conn: Connection) -> ConnectionKey:
        """Return the key of a connection."""
        return cls(conn.source.block, conn.source.port, conn.target.block, conn.target.port)


class EditorState:
    """The pipeline being edited, its file and its unsaved-changes flag."""

    def __init__(self, registry: BlockRegistry) -> None:
        """Create an editor with an empty pipeline.

        Args:
            registry: Available block types.
        """
        self.registry = registry
        self.pipeline = PipelineModel()
        self.pipeline.settings.connector_style = "right_angled"  # a new pipeline (spec 15 §5)
        self.path: Path | None = None
        self.dirty = False
        self._listeners: list[Callable[[], None]] = []

    # ---- change notification ------------------------------------------------------------

    def on_change(self, callback: Callable[[], None]) -> None:
        """Register a callback run after every change (title, dirty marker ...)."""
        self._listeners.append(callback)

    def _changed(self) -> None:
        self.dirty = True
        self._notify()

    def _notify(self) -> None:
        for callback in self._listeners:
            callback()

    @property
    def display_name(self) -> str:
        """File name for the title bar, with ``*`` if there are unsaved changes."""
        name = self.path.name if self.path else "untitled.apb.json"
        return f"{name} *" if self.dirty else name

    # ---- files ------------------------------------------------------------------------

    def new(self) -> None:
        """Start a new, empty pipeline."""
        self.pipeline = PipelineModel()
        self.pipeline.settings.connector_style = "right_angled"  # spec 15 §5, question 1
        self.path = None
        self.dirty = False
        self._notify()

    def open(self, path: Path) -> None:
        """Load a pipeline file.

        Raises:
            EditError: If the file cannot be read or is not a valid pipeline.
        """
        try:
            pipeline = load_pipeline(path)
        except OSError as exc:
            raise EditError(f"Cannot open {path}: {exc.strerror or exc}") from exc
        except ValidationError as exc:
            first = exc.errors()[0]
            where = ".".join(str(p) for p in first["loc"])
            raise EditError(
                f"{path.name} is not a valid pipeline file ({where}: {first['msg']})"
            ) from exc
        pipeline.groups = [g for g in pipeline.groups if g.blocks]  # empty groups are dropped
        self.pipeline = pipeline
        self.path = path.resolve()
        self.dirty = False
        self._notify()

    def save(self, path: Path | None = None) -> Path:
        """Save the pipeline (to ``path``, or to its current file).

        Returns:
            The file written.

        Raises:
            EditError: If no file name is known or writing fails.
        """
        target = path or self.path
        if target is None:
            raise EditError("No file name: use Save as")
        if not target.name.endswith(PIPELINE_SUFFIX):
            target = target.with_name(target.name.removesuffix(".json") + PIPELINE_SUFFIX)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            save_pipeline(self.pipeline, target)
        except OSError as exc:
            raise EditError(f"Cannot save {target}: {exc.strerror or exc}") from exc
        self.path = target.resolve()
        self.dirty = False
        self._notify()
        return self.path

    # ---- blocks -----------------------------------------------------------------------

    def block_class(self, block: BlockInstance) -> AnyBlockType | None:
        """Return the class of a block instance (``None`` if the type is not installed)."""
        return self.registry.get(block.type_id) if block.type_id in self.registry else None

    def ports(self, block: BlockInstance) -> tuple[tuple[Port, ...], tuple[Port, ...]]:
        """Return the (input, output) ports of a block instance.

        Blocks whose ports depend on parameters (Python block) use the current parameters
        if they are valid.
        """
        cls = self.block_class(block)
        if cls is None:
            return (), ()
        try:
            params = cls.Params.model_validate(block.params)
        except ValidationError:
            params = None
        return cls.input_ports(params), cls.output_ports(params)

    def _new_block_id(self) -> str:
        used = {b.id for b in self.pipeline.blocks}
        n = len(used) + 1
        while f"b{n}" in used:
            n += 1
        return f"b{n}"

    def add_block(self, type_id: str, x: float, y: float) -> BlockInstance:
        """Add a block of the given type at a canvas position.

        Raises:
            EditError: If the type is unknown.
        """
        if type_id not in self.registry:
            raise EditError(f"Unknown block type {type_id!r}")
        cls = self.registry.get(type_id)
        block = BlockInstance(
            id=self._new_block_id(),
            type_id=type_id,
            type_version=cls.version,
            label=cls.title,
            position=(x, y),
        )
        self.pipeline.blocks.append(block)
        self._changed()
        return block

    def remove_block(self, block_id: str) -> None:
        """Remove a block and all its connections (and from its group; an empty group goes)."""
        self.pipeline.blocks = [b for b in self.pipeline.blocks if b.id != block_id]
        self.pipeline.connections = [
            c for c in self.pipeline.connections if block_id not in (c.source.block, c.target.block)
        ]
        for group in self.pipeline.groups:
            if block_id in group.blocks:
                group.blocks.remove(block_id)
                group.exposed = [r for r in group.exposed if r.block != block_id]
        self.pipeline.groups = [g for g in self.pipeline.groups if g.blocks]
        self._changed()

    # ---- groups (spec 15 §3.3) ---------------------------------------------------------------

    def group(self, group_id: str) -> Group:
        """Return a group by id.

        Raises:
            KeyError: If there is no such group.
        """
        for group in self.pipeline.groups:
            if group.id == group_id:
                return group
        raise KeyError(f"No group with id {group_id!r}")

    def group_of(self, block_id: str) -> Group | None:
        """Return the group a block is in, if any."""
        return next((g for g in self.pipeline.groups if block_id in g.blocks), None)

    def make_group(self, block_ids: list[str], name: str = "") -> Group:
        """Group blocks; the group block goes to the top-left corner of the blocks.

        Args:
            block_ids: Blocks of the main canvas (none may be in a group: one level, CS-26).
            name: Name of the group (default: ``Group 1``, ``Group 2`` …).

        Raises:
            EditError: If no block is given, a block is unknown or already in a group.
        """
        ids = list(dict.fromkeys(block_ids))
        if not ids:
            raise EditError("Select the blocks to group")
        known = {b.id: b for b in self.pipeline.blocks}
        for block_id in ids:
            if any(g.id == block_id for g in self.pipeline.groups):
                raise EditError("A group cannot contain a group")
            if block_id not in known:
                raise EditError(f"No block with id {block_id!r}")
            if self.group_of(block_id) is not None:
                raise EditError("A group cannot contain a group")
        if not name.strip():
            taken = {g.name for g in self.pipeline.groups}
            name = next(f"Group {n}" for n in range(1, len(taken) + 2) if f"Group {n}" not in taken)
        x = min(known[i].position[0] for i in ids)
        y = min(known[i].position[1] for i in ids)
        group = Group(
            id=self._new_group_id(),
            name=name.strip(),
            position=(round(x, 1), round(y, 1)),
            blocks=ids,
        )
        self.pipeline.groups.append(group)
        self._changed()
        return group

    def _new_group_id(self) -> str:
        taken = {g.id for g in self.pipeline.groups} | {b.id for b in self.pipeline.blocks}
        n = 1
        while f"g{n}" in taken:
            n += 1
        return f"g{n}"

    def ungroup(self, group_id: str) -> list[str]:
        """Remove a group; its blocks come back on the main canvas where the group was.

        The layout inside is kept: the top-left corner of the blocks goes to the group
        block's position. Blocks and connectors are not changed otherwise (CS-20).

        Returns:
            The ids of the blocks that were in the group.
        """
        group = self.group(group_id)
        blocks = [b for b in self.pipeline.blocks if b.id in group.blocks]
        if blocks:
            dx = group.position[0] - min(b.position[0] for b in blocks)
            dy = group.position[1] - min(b.position[1] for b in blocks)
            for b in blocks:
                b.position = (round(b.position[0] + dx, 1), round(b.position[1] + dy, 1))
        self.pipeline.groups.remove(group)
        self._changed()
        return [b.id for b in blocks]

    def delete_group(self, group_id: str) -> None:
        """Delete a group and its blocks (with their connectors)."""
        for block_id in list(self.group(group_id).blocks):
            self.remove_block(block_id)
        self.pipeline.groups = [g for g in self.pipeline.groups if g.id != group_id]
        self._changed()

    def rename_group(self, group_id: str, name: str) -> None:
        """Rename a group (empty names are ignored)."""
        group = self.group(group_id)
        if name.strip() and name.strip() != group.name:
            group.name = name.strip()
            self._changed()

    def move_group(self, group_id: str, x: float, y: float) -> None:
        """Store a group block's new position on the main canvas."""
        group = self.group(group_id)
        if group.position != (x, y):
            group.position = (round(x, 1), round(y, 1))
            self._changed()

    def add_to_group(self, block_id: str, group_id: str) -> None:
        """Put a (new) block into a group, e.g. one added while the group is open."""
        group = self.group(group_id)
        if self.group_of(block_id) is None:
            group.blocks.append(block_id)
            self._changed()

    def set_exposed(self, group_id: str, ref: PortRef, exposed: bool) -> None:
        """Make an inside output a port of the group block, or stop (*Use outside…*)."""
        group = self.group(group_id)
        has = any(r.block == ref.block and r.port == ref.port for r in group.exposed)
        if exposed and not has:
            if ref.block not in group.blocks:
                raise EditError("The block is not in this group")
            group.exposed.append(PortRef(block=ref.block, port=ref.port))
            self._changed()
        elif not exposed and has:
            group.exposed = [
                r for r in group.exposed if not (r.block == ref.block and r.port == ref.port)
            ]
            self._changed()

    def view(self, group_id: str | None) -> View:
        """What the canvas shows: the main canvas (``None``) or inside a group."""
        return build_view(self, group_id)

    def move_block(self, block_id: str, x: float, y: float) -> None:
        """Store a block's new canvas position."""
        block = self.pipeline.block(block_id)
        if block.position != (x, y):
            block.position = (round(x, 1), round(y, 1))
            self._changed()

    def set_param(self, block_id: str, name: str, value: Any) -> list[Connection]:
        """Set (or, with :data:`UNSET`, remove) one stored parameter of a block.

        If the change alters the block's ports (Python block), connections to ports that
        no longer exist or no longer have a compatible type are removed.

        Returns:
            The connections that were removed.
        """
        block = self.pipeline.block(block_id)
        before = self.ports(block)
        if value is UNSET:
            if name not in block.params:
                return []
            del block.params[name]
        else:
            if block.params.get(name, UNSET) == value:
                return []
            block.params[name] = value
        removed = self._prune_connections(block_id) if self.ports(block) != before else []
        self._changed()
        return removed

    def _prune_connections(self, block_id: str) -> list[Connection]:
        """Drop connections of a block whose ports vanished or became incompatible."""
        removed: list[Connection] = []
        kept: list[Connection] = []
        for conn in self.pipeline.connections:
            if block_id in (conn.source.block, conn.target.block) and not self._still_valid(conn):
                removed.append(conn)
            else:
                kept.append(conn)
        self.pipeline.connections = kept
        return removed

    def _still_valid(self, conn: Connection) -> bool:
        src = self.pipeline.block(conn.source.block)
        dst = self.pipeline.block(conn.target.block)
        out = next((p for p in self.ports(src)[1] if p.name == conn.source.port), None)
        inp = next((p for p in self.ports(dst)[0] if p.name == conn.target.port), None)
        return out is not None and inp is not None and types_compatible(out.type, inp.type)

    def connections_of(self, block_id: str) -> list[dict[str, str]]:
        """Return the connections of a block in canvas format."""
        return [
            self._conn_spec(c)
            for c in self.pipeline.connections
            if block_id in (c.source.block, c.target.block)
        ]

    @staticmethod
    def _conn_spec(c: Connection) -> dict[str, Any]:
        return {
            "source_block": c.source.block,
            "source_port": c.source.port,
            "target_block": c.target.block,
            "target_port": c.target.port,
            "bend": c.bend,
        }

    def set_bend(self, key: ConnectionKey, bend: float | None) -> None:
        """Set where the vertical part of a right-angled connector runs (spec 15 §3.2).

        Args:
            key: The connector.
            bend: Fraction of the way from the output to the input, kept within 0.05 … 0.95;
                ``None``: half way.

        Raises:
            EditError: If there is no such connector.
        """
        conn = next((c for c in self.pipeline.connections if ConnectionKey.of(c) == key), None)
        if conn is None:
            raise EditError("Unknown connector")
        value = None if bend is None else round(min(0.95, max(0.05, float(bend))), 4)
        if conn.bend != value:
            conn.bend = value
            self._changed()

    def set_variables(self, variables: dict[str, Any]) -> None:
        """Replace the pipeline variables."""
        if variables != self.pipeline.variables:
            self.pipeline.variables = dict(variables)
            self._changed()

    def set_settings(self, **changes: Any) -> None:
        """Change pipeline settings or metadata fields (``default_unit_system``, ``title`` ...)."""
        changed = False
        for key, value in changes.items():
            target: Any = (
                self.pipeline.settings
                if key in type(self.pipeline.settings).model_fields
                else self.pipeline.metadata
            )
            if getattr(target, key) != value:
                setattr(target, key, value)
                changed = True
        if changed:
            self._changed()

    @property
    def base_dir(self) -> Path:
        """Folder that relative paths refer to: the pipeline's folder, else the current one."""
        return self.path.parent if self.path else Path.cwd()

    def relative_path(self, path: Path) -> str:
        """Express a file path relative to the pipeline folder if possible (ENG-13)."""
        try:
            return path.resolve().relative_to(self.base_dir.resolve()).as_posix()
        except ValueError:
            return path.resolve().as_posix()

    def rename_block(self, block_id: str, label: str) -> None:
        """Change a block's label."""
        block = self.pipeline.block(block_id)
        if block.label != label:
            block.label = label
            self._changed()

    # ---- connections ------------------------------------------------------------------

    def can_connect(self, key: ConnectionKey) -> bool:
        """Return whether :meth:`connect` would accept the connection (nothing is changed)."""
        try:
            self._check_connection(key)
        except (EditError, KeyError):
            return False
        return True

    def connect(self, key: ConnectionKey) -> Connection:
        """Add a connection after checking it (GUI-04).

        Raises:
            EditError: With the reason, if the connection is not allowed.
        """
        src, dst, out_port, in_port = self._check_connection(key)
        conn = Connection(
            source=PortRef(block=src.id, port=out_port.name),
            target=PortRef(block=dst.id, port=in_port.name),
        )
        self.pipeline.connections.append(conn)
        self._changed()
        return conn

    def _check_connection(
        self, key: ConnectionKey
    ) -> tuple[BlockInstance, BlockInstance, Port, Port]:
        """Check a new connection; return its blocks and ports.

        Raises:
            EditError: With the reason, if the connection is not allowed.
            KeyError: If a block does not exist.
        """
        src = self.pipeline.block(key.source_block)
        dst = self.pipeline.block(key.target_block)
        if src.id == dst.id:
            raise EditError("A block cannot be connected to itself")
        out_port = next((p for p in self.ports(src)[1] if p.name == key.source_port), None)
        in_port = next((p for p in self.ports(dst)[0] if p.name == key.target_port), None)
        if out_port is None or in_port is None:
            raise EditError("Unknown port")
        if not types_compatible(out_port.type, in_port.type):
            raise EditError(
                f"Cannot connect a {out_port.type} output to a {in_port.type} input "
                f"('{in_port.display_name}' of '{dst.label or dst.type_id}')"
            )
        existing = [
            c
            for c in self.pipeline.connections
            if c.target.block == dst.id and c.target.port == in_port.name
        ]
        if any(ConnectionKey.of(c) == key for c in existing):
            raise EditError("These ports are already connected")
        if existing and not in_port.multiple:
            raise EditError(
                f"Input '{in_port.display_name}' is already connected; "
                "remove the existing connector first"
            )
        if self._creates_cycle(src.id, dst.id):
            raise EditError("This connector would create a loop")
        return src, dst, out_port, in_port

    def disconnect(self, key: ConnectionKey) -> None:
        """Remove a connection (no error if it does not exist)."""
        before = len(self.pipeline.connections)
        self.pipeline.connections = [
            c for c in self.pipeline.connections if ConnectionKey.of(c) != key
        ]
        if len(self.pipeline.connections) != before:
            self._changed()

    # ---- items of a block with a multiple input (report) ---------------------------------

    def item_infos(self, block_id: str, port: str = "items") -> list[ItemInfo]:
        """Describe the values connected to a ``multiple`` input, with their names.

        Args:
            block_id: The block, e.g. a Word report.
            port: Its ``multiple`` input port.

        Returns:
            One entry per connector, in connector order, with the name the engine gives the
            value, its type and its source (no run values; see :class:`ItemInfo`).
        """
        graph = prepare(self.pipeline, self.registry)
        names = graph.input_names(block_id).get(port, [])
        conns = [c for c in graph.incoming(block_id) if c.target.port == port]
        infos: list[ItemInfo] = []
        for name, conn in zip(names, conns, strict=True):
            src = self.pipeline.block(conn.source.block)
            outputs = self.ports(src)[1]
            out = next((p for p in outputs if p.name == conn.source.port), None)
            cls = self.block_class(src)
            label = src.label or (cls.title if cls else src.type_id)
            infos.append(
                ItemInfo(
                    name=name,
                    type=out.type if out else PortType.ANY,
                    source=f"{label} ({conn.source.port})" if len(outputs) > 1 else label,
                    connection=(
                        conn.source.block,
                        conn.source.port,
                        conn.target.block,
                        conn.target.port,
                    ),
                    explicit=bool(conn.name),
                )
            )
        return infos

    def rename_connector(self, key: ConnectionKey, name: str) -> dict[str, str]:
        """Set the explicit name of a connector into a ``multiple`` input (REP-15).

        Args:
            key: The connector.
            name: New name (letters, digits and ``_``, starting with a letter); empty
                removes the explicit name, so the derived name is used again.

        Returns:
            Old name -> new name of every item whose name changed. This is more than the
            renamed item when names were derived: with ``margins`` and ``margins_2``,
            naming the first one makes the second one ``margins``.

        Raises:
            EditError: If the name is invalid, or if another item already has it (the
                value would silently get a ``_2`` suffix instead).
        """
        conn = next((c for c in self.pipeline.connections if ConnectionKey.of(c) == key), None)
        if conn is None:
            raise EditError("This connector does not exist")
        name = name.strip()
        if name and not valid_item_name(name):
            raise EditError("Names consist of letters, digits and _ and start with a letter")

        def names() -> dict[tuple[str, str, str, str], str]:
            return {
                i.connection: i.name
                for i in self.item_infos(key.target_block, key.target_port)
                if i.connection
            }

        mine = (key.source_block, key.source_port, key.target_block, key.target_port)
        before = names()
        old = conn.name
        conn.name = name
        after = names()
        if name and after[mine] != name:
            conn.name = old
            raise EditError(f"The name {name!r} is already used by another item")
        if old != name:
            self._changed()
        return {before[c]: after[c] for c in before if before[c] != after[c]}

    # ---- constants (spec 03 §3.5) ----------------------------------------------------------

    def variables(self) -> dict[str, Any]:
        """Return the values of ``${name}``: pipeline variables and constants (CON-07)."""
        return collect_variables(self.pipeline, self.registry)[0]

    def names_outside(self, block_id: str) -> set[str]:
        """Names a constant of this block may not take: variables and other constants."""
        names = set(self.pipeline.variables)
        for block in self.pipeline.blocks:
            cls = self.block_class(block)
            if block.id == block_id or cls is None or not cls.provides_variables:
                continue
            for row in block.params.get("constants") or []:
                if isinstance(row, dict) and isinstance(row.get("name"), str):
                    names.add(row["name"])
        return names

    def _label(self, block: BlockInstance) -> str:
        cls = self.block_class(block)
        return block.label or (cls.title if cls else block.type_id)

    def constant_users(self, block_id: str, name: str) -> list[str]:
        """Describe where a constant is used: connectors from its port and ``${name}`` (CON-10).

        Args:
            block_id: The Constants block.
            name: The constant.

        Returns:
            E.g. ``["Frequency requirement (limit)", "Design loads (${SF})"]``, sorted.
        """
        users: set[str] = set()
        for conn in self.pipeline.connections:
            if conn.source.block == block_id and conn.source.port == name:
                target = self.pipeline.block(conn.target.block)
                users.add(f"{self._label(target)} ({conn.target.port})")
        for block in self.pipeline.blocks:
            if block.id != block_id and name in referenced_names(block.params):
                users.add(f"{self._label(block)} (${{{name}}})")
        return sorted(users)

    def rename_constant(self, block_id: str, old: str, new: str) -> list[str]:
        """Rename a constant and everything that refers to it (spec 03 §3.5.3).

        The row is renamed, connectors from its port move to the new port, ``${old}`` is
        replaced in the parameters of every block, and report texts that refer to the
        value through a connector without explicit name follow the new item name.

        Args:
            block_id: The Constants block.
            old: Current name.
            new: New name (checked by the block's name rule and for uniqueness).

        Returns:
            One line per change, for the log.

        Raises:
            EditError: If the name is invalid or already used.
        """
        from apb.blocks.report.editing import rename_items
        from apb.blocks.table.constants import name_problem

        block = self.pipeline.block(block_id)
        rows = [dict(r) for r in block.params.get("constants") or []]
        if old == new:
            return []
        problem = name_problem(new)
        if problem:
            raise EditError(problem)
        if any(r.get("name") == new for r in rows) or new in self.variables():
            raise EditError(f"The name {new!r} is already used")
        if not any(r.get("name") == old for r in rows):
            raise EditError(f"There is no constant {old!r}")

        # Report items fed from this port: their names before the rename.
        targets = {
            (c.target.block, c.target.port)
            for c in self.pipeline.connections
            if c.source.block == block_id
            and c.source.port == old
            and self._is_multiple(c.target.block, c.target.port)
        }
        before = {t: self._item_names(*t) for t in targets}

        changes: list[str] = []
        block.params["constants"] = [
            {**r, "name": new} if r.get("name") == old else r for r in rows
        ]
        for conn in self.pipeline.connections:
            if conn.source.block == block_id and conn.source.port == old:
                conn.source = PortRef(block=block_id, port=new)
                target = self.pipeline.block(conn.target.block)
                changes.append(f"connector to {self._label(target)} ({conn.target.port})")
        for other in self.pipeline.blocks:
            if other.id != block_id and old in referenced_names(other.params):
                other.params = rename_reference(other.params, old, new)
                changes.append(f"${{{old}}} in {self._label(other)}")
        for (target_id, port), names in before.items():
            after = self._item_names(target_id, port)
            renames = {b: a for b, a in zip(names, after, strict=False) if b != a}
            target = self.pipeline.block(target_id)
            if renames and isinstance(target.params.get("sections"), list):
                target.params["sections"] = rename_items(target.params["sections"], renames)
                changes.append(f"item names in the sections of {self._label(target)}")
        self._changed()
        return changes

    def _is_multiple(self, block_id: str, port: str) -> bool:
        """Return ``True`` if an input takes several connectors (named items)."""
        inputs, _ = self.ports(self.pipeline.block(block_id))
        return any(p.name == port and p.multiple for p in inputs)

    def _item_names(self, block_id: str, port: str) -> list[str]:
        """Item names at a ``multiple`` input, in connector order (a rename keeps the order)."""
        return [i.name for i in self.item_infos(block_id, port)]

    def _creates_cycle(self, source: str, target: str) -> bool:
        sorter: graphlib.TopologicalSorter[str] = graphlib.TopologicalSorter()
        for c in self.pipeline.connections:
            sorter.add(c.target.block, c.source.block)
        sorter.add(target, source)
        try:
            sorter.prepare()
        except graphlib.CycleError:
            return True
        return False

    # ---- data for the canvas ----------------------------------------------------------

    def node_spec(self, block: BlockInstance) -> dict[str, Any]:
        """Describe a block for the canvas (JSON-serialisable)."""
        cls = self.block_class(block)
        inputs, outputs = self.ports(block)

        def port(p: Port) -> dict[str, Any]:
            return {
                "name": p.name,
                "label": p.display_name,
                "type": str(p.type),
                "multiple": p.multiple,
                "optional": p.optional,
            }

        return {
            "id": block.id,
            "label": block.label or (cls.title if cls else block.type_id),
            "type_title": cls.title if cls else f"Unknown: {block.type_id}",
            "category": category_key(cls.category) if cls else "unknown",
            "inputs": [port(p) for p in inputs],
            "outputs": [port(p) for p in outputs],
            "x": block.position[0],
            "y": block.position[1],
        }

    def graph_spec(self) -> dict[str, Any]:
        """Describe the whole pipeline for the canvas."""
        return {
            "nodes": [self.node_spec(b) for b in self.pipeline.blocks],
            "connections": [self._conn_spec(c) for c in self.pipeline.connections],
            "connector_style": self.pipeline.settings.connector_style,
        }
